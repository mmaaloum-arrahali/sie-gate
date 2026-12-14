"""Every confirmed rejection ground survives projection, independently of money attribution."""
import importlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipbox import analytics, bi_engine, finance, storage


class MultipleRejectionMotifsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        database = patch.object(storage, 'DB_PATH', Path(temporary.name) / 'motifs.db')
        database.start()
        self.addCleanup(database.stop)
        storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('A','alpha','Alpha')")
            con.execute("""INSERT INTO source_records(source_name,family_id,device,fiscal_years,procedure_type,issue_outcome)
                VALUES('fixture','A','IPB','2023','reclamation_contentieuse','defavorable')""")
            con.execute("""INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,is_gain_redressed,issue_outcome,procedure_type)
                VALUES('A','2023',100,100,'defavorable','reclamation_contentieuse')""")
        self.document('RPC23', '2023', 'RPC')
        self.motif(1, 'RPC23', 'R&D éligible', 'Travaux', 'Absence de travaux de recherche')
        self.motif(2, 'RPC23', "Originalité / droit d’auteur", 'Architecture', 'Architecture insuffisamment originale')
        self.motif(3, 'RPC23', 'Ventilation des revenus', 'Ventilation', 'Revenus non ventilés')
        self.motif(4, 'RPC23', 'Justificatifs / traçabilité', 'Plusieurs objets',
                   'L’originalité et la ventilation des revenus ne sont pas démontrées.')
        self.motif(5, 'RPC23', 'Formel / procédure', status='draft')

    def document(self, cid, year, procedure, validated=1, outcome='defavorable', quality='decision_admin', attached=True):
        procedure = {'RPC': 'reclamation_contentieuse', 'CF': 'controle_fiscal'}.get(procedure, procedure)
        with storage.db() as con:
            con.execute("""INSERT INTO cases(id,family_id,company,fiscal_years,procedure_type,validated,outcome,source_quality)
                VALUES(?,'A','Alpha',?,?,?,?,?)""", (cid, year, procedure, validated, outcome, quality))
            if attached:
                return con.execute('INSERT INTO documents(case_id,filename) VALUES(?,?)', (cid, cid+'.pdf')).lastrowid

    def motif(self, mid, cid, category, submotive='Objet', fact='', status='confirmed'):
        with storage.db() as con:
            con.execute("""INSERT INTO motif_observations(id,case_id,category,submotive,fact,human_status,source_file,pages)
                VALUES(?,?,?,?,?,?,?,?)""", (mid, cid, category, submotive, fact, status, cid+'.pdf', '2-3'))

    def service(self):
        self.assertIsNotNone(importlib.util.find_spec('ipbox.rejection_motifs'), 'Multiple rejection projection is missing')
        return importlib.import_module('ipbox.rejection_motifs')

    def test_multiple_confirmed_motifs_remain_distinct_and_sourceable(self):
        result = self.service().summarize_rejection_motifs(
            self.service().confirmed_rejection_observations(family_ids=['A']))
        self.assertEqual(len(result['observation_ids']), 4)
        self.assertEqual(len({category for category in
                              (row['category'] for row in result['observations'])}), 4)

    def test_summary_keeps_same_axis_grounds_and_mixed_fact_once_with_exact_sources(self):
        service = self.service()
        observations = service.confirmed_rejection_observations(family_ids=['A'])
        result = service.summarize_rejection_motifs(observations + observations[:1])
        self.assertEqual(result['observation_ids'], [1, 2, 3, 4])
        self.assertEqual((result['observation_count'], result['axis_count'], result['group_count']), (4, 2, 4))
        self.assertEqual(result['source_case_ids'], ['RPC23'])
        source = storage.row("SELECT id FROM documents WHERE case_id='RPC23'")['id']
        self.assertEqual(result['source_document_ids'], [source])
        self.assertEqual(result['source_count'], 1)
        by_axis = {row['axis']: row for row in result['axes']}
        self.assertEqual(by_axis['Technique']['observation_ids'], [1, 2])
        self.assertEqual(by_axis['Financier']['observation_ids'], [3])
        self.assertEqual(by_axis['À qualifier']['observation_ids'], [4])
        mixed = next(row for row in result['observations'] if row['id'] == 4)
        self.assertEqual(mixed['navigation']['families'], ['Technique', 'Financier'])
        self.assertEqual(mixed['fact'], 'L’originalité et la ventilation des revenus ne sont pas démontrées.')
        self.assertEqual(mixed['pages'], '2-3')
        self.assertEqual(mixed['case_id'], 'RPC23')

    def test_pending_rows_and_tracker_hints_never_become_confirmed_rejections(self):
        service = self.service()
        result = service.summarize_rejection_motifs([
            {'id': 10, 'category': 'R&D éligible', 'human_status': 'draft'},
            {'id': 11, 'category': 'Nexus', 'human_status': 'rejected'},
            {'category': 'Formel / procédure', 'source': 'tracker'},
        ])
        self.assertEqual(result['observation_ids'], [])
        self.assertEqual(result['observation_count'], 0)
        self.assertEqual(result['source_count'], 0)

    def test_annual_and_procedure_scope_excludes_other_or_unreviewed_documents(self):
        service = self.service()
        fixtures = [('old', '2022', 'RPC', {}), ('cf', '2023', 'CF', {}),
                    ('pending', '2023', 'RPC', {'validated': 0}),
                    ('success', '2023', 'RPC', {'outcome': 'favorable'}),
                    ('import', '2023', 'RPC', {'quality': 'imported_unreviewed'}),
                    ('missing', '2023', 'RPC', {'attached': False}),
                    ('prose', 'Décision de 2023 sur un exercice inconnu', 'RPC', {})]
        for mid, (cid, year, procedure, options) in enumerate(fixtures, 20):
            self.document(cid, year, procedure, **options)
            self.motif(mid, cid, 'R&D éligible')
        result = service.confirmed_rejection_observations('2023', 'reclamation_contentieuse', ['A'])
        self.assertEqual({row['id'] for row in result}, {1, 2, 3, 4})
        all_valid = service.confirmed_rejection_observations(family_ids=['A'])
        scoped = service.summarize_rejection_motifs(all_valid, year='2023', procedure='RPC')
        self.assertEqual(scoped['observation_ids'], [1, 2, 3, 4])
        self.assertEqual(service.confirmed_rejection_observations(family_ids=[]), [])

    def test_case_context_is_not_counted_as_an_exact_source_and_evidence_id_survives(self):
        service = self.service()
        with storage.db() as con:
            original = con.execute("SELECT id FROM documents WHERE case_id='RPC23'").fetchone()[0]
            context = con.execute("INSERT INTO documents(case_id,filename) VALUES('RPC23','context.pdf')").lastrowid
            eid = con.execute("""INSERT INTO evidence_proposals(case_id,document_id,page_no,category,excerpt,status)
                VALUES('RPC23',?,2,'R&D éligible','Fait','confirmed')""", (original,)).lastrowid
            con.execute("UPDATE motif_observations SET evidence_id=? WHERE id=1", (eid,))
            con.execute("UPDATE motif_observations SET source_file='' WHERE id=2")
        observations = service.confirmed_rejection_observations(family_ids=['A'])
        first = service.summarize_rejection_motifs([next(m for m in observations if m['id'] == 1)])
        self.assertEqual(first['observations'][0]['evidence_id'], eid)
        self.assertEqual(first['source_document_ids'], [original])
        self.assertEqual(first['context_document_ids'], [context])
        context_only = service.summarize_rejection_motifs([next(m for m in observations if m['id'] == 2)])
        self.assertEqual(context_only['source_count'], 0)
        self.assertEqual(context_only['context_document_ids'], [original, context])

    def test_comparable_document_ids_keep_the_context_role_when_the_exact_source_is_unknown(self):
        service = self.service()
        result = service.summarize_rejection_motifs([
            {'id': 10, 'category': 'R&D éligible', 'document_ids': [7], 'document_link_basis': 'case_context'}])
        self.assertEqual(result['observation_count'], 1)
        self.assertEqual(result['source_document_ids'], [])
        self.assertEqual(result['context_document_ids'], [7])

    def test_bi_and_family_detail_publish_all_observations_read_only(self):
        before = storage.rows('SELECT * FROM motif_observations ORDER BY id')
        row = bi_engine.regional_bi(year='2023', procedure='RPC')['families'][0]
        self.assertIn('rejection_motifs', row, 'BI dossier row reduces motifs to a single dominant label')
        self.assertEqual(row['rejection_motifs']['observation_ids'], [1, 2, 3, 4])
        self.assertEqual(row['rejection_motifs']['observation_count'], 4)
        self.assertEqual(bi_engine.regional_bi(axis='Technique')['families'][0]['rejection_motifs']['observation_ids'], [1, 2])
        family = analytics.family_user_detail('A')
        self.assertEqual(family['rejection_motifs']['observation_ids'], [1, 2, 3, 4])
        self.assertEqual(storage.rows('SELECT * FROM motif_observations ORDER BY id'), before)

    def test_financial_line_exposes_every_scoped_ground_without_allocating_money_per_motif(self):
        self.document('old', '2022', 'RPC')
        self.document('cf', '2023', 'CF')
        self.motif(20, 'old', 'Formel / procédure')
        self.motif(21, 'cf', 'Formel / procédure')
        for mid in range(30, 41):
            self.motif(mid, 'RPC23', 'R&D éligible', f'Travaux {mid}', f'Fait {mid}')
        result = finance.kpi_detail('adverse', family_ids=['A'], year='2023')
        line = result['lines'][0]
        self.assertIn('rejection_motifs', line, 'Finance only exposes a dominant attribution')
        self.assertEqual(line['rejection_motifs']['observation_ids'], [1, 2, 3, 4, *range(30, 41)])
        self.assertEqual(len(line['motifs']), 15, 'All documented observations must remain accessible beyond ten')
        self.assertEqual(result['total'], 100)
        self.assertEqual(sum(row['amount'] for row in result['by_motif']), 0)
        self.assertEqual(result['qualification']['unqualified_amount'], 100)


if __name__ == '__main__':
    unittest.main()
