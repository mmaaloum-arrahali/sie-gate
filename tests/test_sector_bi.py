"""BI sectors and rejection cells preserve one scope and observation identity."""
import importlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipbox import bi_engine, storage
from ipbox.activity import classify


class SectorAggregationTests(unittest.TestCase):
    def service(self):
        self.assertIsNotNone(importlib.util.find_spec('ipbox.sector_bi'),
                             'BI needs an aggregation over its selected dossier rows')
        return importlib.import_module('ipbox.sector_bi')

    def fixture(self):
        activity = classify('62.01Z', 'NAFRev2')
        revised = {**activity, 'version': 'NAF2025', 'sector': 'Revised division'}
        return [
            {'family_id': 'A', 'region': 'R1', 'activity': activity,
             'tracked': 100, 'active': 70, 'secured': 30, 'has_pdf': True,
             'motif_evidence': [{'id': 1, 'rejection_axis': 'Technique'},
                                {'id': 2, 'rejection_axis': 'Financier'},
                                {'id': 3, 'rejection_axis': 'Procédural'}]},
            {'family_id': 'B', 'region': 'R2', 'activity': activity,
             'tracked': 50, 'active': 50, 'secured': 0, 'has_pdf': False,
             'motif_evidence': [{'id': 4, 'rejection_axis': 'À qualifier'}]},
            {'family_id': 'C', 'region': 'R1', 'activity': revised,
             'tracked': 20, 'motif_evidence': []},
            {'family_id': 'D', 'region': 'R2', 'activity': None,
             'tracked': 999, 'motif_evidence': []},
        ]

    def test_sector_totals_use_unique_selected_families_and_versioned_divisions(self):
        service = self.service()
        families = self.fixture()
        result = service.build_sector_bi(families + [families[0]])
        self.assertEqual(result['summary'], {'families': 4, 'classified': 3,
                                             'unclassified': 1, 'sectors': 2})
        self.assertEqual(result['unclassified_family_ids'], ['D'])
        by_key = {row['key']: row for row in result['sectors']}
        self.assertEqual(set(by_key), {'NAFRev2:62', 'NAF2025:62'})
        original = by_key['NAFRev2:62']
        self.assertEqual(original['family_ids'], ['A', 'B'])
        self.assertEqual((original['families'], original['tracked'], original['active'],
                          original['secured'], original['documented_families']), (2, 150, 120, 30, 1))
        self.assertEqual((original['technical_motifs'], original['financial_motifs'],
                          original['procedural_motifs'], original['unassigned_motifs']), (1, 1, 1, 1))
        self.assertEqual(original['activities'][0]['family_ids'], ['A', 'B'])
        self.assertEqual(original['regions'], [{'region': 'R1', 'families': 1, 'family_ids': ['A']},
                                               {'region': 'R2', 'families': 1, 'family_ids': ['B']}])

    def test_rejection_matrix_counts_each_observation_once_and_keeps_family_overlap(self):
        service = self.service()
        families = self.fixture()
        families[0]['motif_evidence'].append(families[0]['motif_evidence'][0])
        result = service.build_rejection_region_matrix(families + [families[0]])
        self.assertEqual(result['summary'], {'technical': 1, 'financial': 1, 'procedural': 1,
                                             'unassigned': 1, 'total': 4, 'classified': 3, 'families': 2})
        by_region = {row['region']: row for row in result['rows']}
        self.assertEqual(by_region['R1']['technical_motif_ids'], [1])
        self.assertEqual(by_region['R1']['financial_motif_ids'], [2])
        self.assertEqual(by_region['R1']['procedural_motif_ids'], [3])
        self.assertEqual(by_region['R1']['technical_family_ids'], ['A'])
        self.assertEqual(by_region['R1']['financial_family_ids'], ['A'])
        self.assertEqual(by_region['R2']['unassigned_motif_ids'], [4])
        self.assertIn('ne s’additionnent pas', result['method'])

    def test_sector_rejection_matrix_keeps_unknown_activity_and_reconciles_with_region(self):
        service = self.service()
        self.assertTrue(callable(getattr(service, 'build_rejection_sector_matrix', None)),
                        'Objections need the same exclusive counts grouped by activity sector')
        families = self.fixture()
        families[3]['motif_evidence'] = [{'id': 5, 'rejection_axis': 'Technique'}]
        result = service.build_rejection_sector_matrix(families)
        self.assertEqual(result['summary'], {'technical': 2, 'financial': 1, 'procedural': 1,
                                             'unassigned': 1, 'total': 5, 'classified': 4, 'families': 3})
        by_key = {row['key']: row for row in result['rows']}
        self.assertEqual(by_key['NAFRev2:62']['technical_motif_ids'], [1])
        self.assertEqual(by_key['NAFRev2:62']['procedural_motif_ids'], [3])
        self.assertEqual(by_key['__unclassified__']['technical_motif_ids'], [5])
        self.assertEqual(by_key['__unclassified__']['technical_family_ids'], ['D'])
        self.assertTrue(by_key['__unclassified__']['label'])
        self.assertEqual(result['summary'], service.build_rejection_region_matrix(families)['summary'])


class SectorBIScopeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        database = patch.object(storage, 'DB_PATH', Path(temporary.name) / 'sector.db')
        database.start()
        self.addCleanup(database.stop)
        storage.init_db()
        with storage.db() as con:
            for fid, region, code in [('A', 'R1', '62.01Z'), ('B', 'R2', '58.29A'), ('U', 'R2', '')]:
                con.execute('''INSERT INTO case_families(id,company_norm,company_display,manual_region,
                               naf_code,naf_version) VALUES(?,?,?,?,?,'NAFRev2')''', (fid, fid, fid, region, code))
                con.execute('''INSERT INTO source_records(source_name,family_id,device,fiscal_years,
                               procedure_type,issue_outcome) VALUES('fixture',?,'IPB','2023','reclamation_contentieuse','defavorable')''', (fid,))
                con.execute('''INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,
                               is_gain_redressed,issue_outcome,procedure_type)
                               VALUES(?,'2023',100,100,'defavorable','reclamation_contentieuse')''', (fid,))
        self.document('A23', 'A')
        self.document('B23', 'B')
        self.motif(1, 'A23', 'R&D éligible')
        self.motif(2, 'A23', 'Ventilation des revenus')
        self.motif(3, 'A23', 'Formel / procédure', 'Délai', 'Dépôt hors délai')
        self.motif(4, 'A23', 'Justificatifs / traçabilité', 'Annexes', 'Annexes absentes')
        self.motif(5, 'B23', "Originalité / droit d’auteur")
        self.motif(6, 'A23', 'R&D éligible', status='draft')

    def document(self, cid, fid, year='2023', procedure='reclamation_contentieuse', validated=1,
                 outcome='defavorable', quality='decision_admin', attached=True):
        with storage.db() as con:
            con.execute('''INSERT INTO cases(id,family_id,company,fiscal_years,procedure_type,
                           validated,outcome,source_quality) VALUES(?,?,?,?,?,?,?,?)''',
                        (cid, fid, fid, year, procedure, validated, outcome, quality))
            if attached:
                con.execute('INSERT INTO documents(case_id,filename) VALUES(?,?)', (cid, cid + '.pdf'))

    def motif(self, mid, cid, category, submotive='Objet', fact='', status='confirmed'):
        with storage.db() as con:
            con.execute('''INSERT INTO motif_observations(id,case_id,category,submotive,fact,
                           human_status) VALUES(?,?,?,?,?,?)''', (mid, cid, category, submotive, fact, status))

    def test_sector_and_activity_filters_share_the_financial_regional_and_timeline_scope(self):
        self.assertIn('sector', __import__('inspect').signature(bi_engine.regional_bi).parameters,
                      'BI must expose the same sector filter as its dossier activity data')
        for filters in ({'sector': 'NAFRev2:62'}, {'activity': 'NAFRev2:62.01Z'},
                        {'q': 'programmation informatique'}):
            result = bi_engine.regional_bi(**filters)
            self.assertEqual([row['family_id'] for row in result['families']], ['A'])
            self.assertEqual(result['kpis']['tracked'], 100)
            self.assertEqual(result['kpis']['families'], 1)
            self.assertEqual([row['region'] for row in result['regions']], ['R1'])
            self.assertEqual(result['finance_by_year'][0]['families'], 1)
            self.assertEqual(result['milestone_timeline']['scope_count'], 1)
            self.assertEqual(result['sector_bi']['summary']['classified'], 1)
        options = bi_engine.regional_bi(sector='NAFRev2:62')['filter_options']
        self.assertEqual({row['value'] for row in options['sectors']}, {'NAFRev2:58', 'NAFRev2:62'})
        self.assertEqual({row['value'] for row in options['activities']}, {'NAFRev2:62.01Z'})
        empty = bi_engine.regional_bi(sector='NAF2025:62')
        self.assertEqual(empty['kpis']['families'], 0)
        base = bi_engine.regional_bi()
        self.assertEqual(base['sector_bi']['summary']['unclassified'], 1)
        self.assertIsNone(next(row for row in base['families'] if row['family_id'] == 'U')['activity'])

    def test_axis_filter_narrows_evidence_and_matrix_without_losing_raw_identity(self):
        result = bi_engine.regional_bi(axis='Technique')
        self.assertIn('rejection_region_matrix', result, 'BI must publish exclusive rejection observations')
        evidence = [item for row in result['families'] for item in row['motif_evidence']]
        self.assertEqual({item['id'] for item in evidence}, {1, 5})
        self.assertTrue(all(item['rejection_axis'] == 'Technique' for item in evidence))
        self.assertTrue(all(item['classification_basis'] for item in evidence))
        self.assertEqual(result['rejection_region_matrix']['summary']['total'], 2)
        self.assertEqual(result['rejection_region_matrix']['summary']['financial'], 0)
        unfiltered = bi_engine.regional_bi()
        self.assertEqual({item['id'] for row in unfiltered['families'] for item in row['motif_evidence']}, {1, 2, 3, 4, 5})
        self.assertEqual(unfiltered['rejection_region_matrix']['summary']['procedural'], 1)
        self.assertEqual(unfiltered['rejection_sector_matrix']['summary']['procedural'], 1)

    def test_rejections_require_reviewed_adverse_document_in_the_same_year_and_process(self):
        for cid, options in [('old', {'year': '2022'}), ('audit', {'procedure': 'CF'}),
                             ('pending', {'validated': 0}), ('success', {'outcome': 'favorable'}),
                             ('import', {'quality': 'imported_unreviewed'}), ('missing', {'attached': False})]:
            self.document(cid, 'A', **options)
        for mid, cid in enumerate(['old', 'audit', 'pending', 'success', 'import', 'missing'], 20):
            self.motif(mid, cid, 'R&D éligible')
        result = bi_engine.regional_bi(year='2023', procedure='reclamation_contentieuse')
        evidence = [item for row in result['families'] for item in row['motif_evidence']]
        self.assertEqual({item['id'] for item in evidence}, {1, 2, 3, 4, 5})

    def test_manual_axis_keeps_distinct_observations_with_the_same_source_category(self):
        self.motif(7, 'A23', 'Justificatifs / traçabilité', 'Annexes', 'Annexes absentes')
        with storage.db() as con:
            con.execute("UPDATE motif_observations SET rejection_axis='Financier' WHERE id=7")
        before = storage.rows('SELECT * FROM motif_observations ORDER BY id')
        result = bi_engine.regional_bi(axis='Financier')
        evidence = [item for row in result['families'] for item in row['motif_evidence']]
        self.assertEqual({item['id'] for item in evidence}, {2, 7})
        qualified = next(item for item in evidence if item['id'] == 7)
        self.assertEqual(qualified['category'], 'Justificatifs / traçabilité')
        self.assertEqual(qualified['classification_basis'], 'manual')
        self.assertEqual(qualified['rejection_axis_override'], 'Financier')
        self.assertEqual(result['rejection_region_matrix']['summary']['financial'], 2)
        self.assertEqual(storage.rows('SELECT * FROM motif_observations ORDER BY id'), before)

    def test_exact_evidence_document_does_not_present_other_case_documents_as_proof(self):
        with storage.db() as con:
            source = con.execute("SELECT id FROM documents WHERE case_id='A23'").fetchone()[0]
            context = con.execute("INSERT INTO documents(case_id,filename) VALUES('A23','context.pdf')").lastrowid
            evidence = con.execute("""INSERT INTO evidence_proposals(case_id,document_id,page_no,category,submotive,excerpt,status)
                VALUES('A23',?,4,'R&D éligible','Objet','Fait source','confirmed')""", (source,)).lastrowid
            con.execute("UPDATE motif_observations SET evidence_id=? WHERE id=1", (evidence,))
        result = bi_engine.regional_bi(sector='NAFRev2:62')
        item = next(e for family in result['families'] for e in family['motif_evidence'] if e['id'] == 1)
        self.assertEqual([doc['id'] for doc in item['documents']], [source])
        self.assertEqual(item['evidence_id'], evidence)
        self.assertEqual(item['document_link_basis'], 'evidence_proposal')
        self.assertTrue(all(doc['role'] == 'evidence' for doc in item['documents']))
        self.assertEqual([doc['id'] for doc in item['context_documents']], [context])
        self.assertTrue(all(doc['role'] == 'context' for doc in item['context_documents']))

    def test_source_filename_links_exact_document_and_unspecified_links_remain_context(self):
        with storage.db() as con:
            source = con.execute("SELECT id FROM documents WHERE case_id='A23'").fetchone()[0]
            context = con.execute("INSERT INTO documents(case_id,filename) VALUES('A23','context.pdf')").lastrowid
            con.execute("UPDATE motif_observations SET source_file='archive/A23.pdf' WHERE id=1")
        result = bi_engine.regional_bi(sector='NAFRev2:62')
        items = {e['id']: e for family in result['families'] for e in family['motif_evidence']}
        self.assertEqual([doc['id'] for doc in items[1]['documents']], [source])
        self.assertEqual(items[1]['document_link_basis'], 'source_file')
        self.assertEqual([doc['id'] for doc in items[1]['context_documents']], [context])
        self.assertEqual({doc['id'] for doc in items[2]['documents']}, {source, context})
        self.assertEqual(items[2]['document_link_basis'], 'case_context')
        self.assertTrue(all(doc['role'] == 'context' for doc in items[2]['documents']))

    def test_annual_qualification_backlog_cannot_include_another_fiscal_year(self):
        with storage.db() as con:
            con.execute("""INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,
                is_gain_redressed,issue_outcome,procedure_type)
                VALUES('A','2022',500,500,'defavorable','reclamation_contentieuse')""")
        result = bi_engine.regional_bi(year='2023', procedure='rpc', sector='NAFRev2:62')
        backlog = result['qualification']['adverse']['backlog']
        self.assertTrue(backlog)
        self.assertEqual({str(item['fiscal_year']) for item in backlog}, {'2023'})
        self.assertEqual(result['qualification']['total_unqualified'], 100)
        self.assertEqual(result['kpis']['redressed'], 100)

    def test_procedure_aliases_select_the_same_dossiers_without_an_annual_filter(self):
        for procedure in ('rpc', 'RPC', 'reclamation_contentieuse', 'réclamation contentieuse'):
            with self.subTest(procedure=procedure):
                result = bi_engine.regional_bi(procedure=procedure, sector='NAFRev2:62')
                self.assertEqual([family['family_id'] for family in result['families']], ['A'])
                self.assertEqual({e['id'] for family in result['families'] for e in family['motif_evidence']}, {1, 2, 3, 4})

    def test_qualification_totals_scope_before_the_ranked_queue_limit(self):
        with storage.db() as con:
            for index in range(31):
                fid = f'OTHER{index}'
                con.execute("""INSERT INTO case_families(id,company_norm,company_display,manual_region,naf_code,naf_version)
                    VALUES(?,?,?,'R1','58.29A','NAFRev2')""", (fid, fid, fid))
                con.execute("""INSERT INTO source_records(source_name,family_id,device,fiscal_years,procedure_type,issue_outcome)
                    VALUES('fixture',?,'IPB','2023','reclamation_contentieuse','defavorable')""", (fid,))
                con.execute("""INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed,is_gain_redressed,issue_outcome,procedure_type)
                    VALUES(?,'2023',1000,1000,'defavorable','reclamation_contentieuse')""", (fid,))
        sector = bi_engine.regional_bi(year='2023', sector='NAFRev2:62')
        self.assertEqual(sector['qualification']['total_unqualified'], 100)
        self.assertEqual({item['family_id'] for item in sector['qualification']['adverse']['backlog']}, {'A'})
        region = bi_engine.regional_bi(year='2023', region='R1')
        self.assertEqual(region['qualification']['total_unqualified'], 31100)
        self.assertEqual(region['qualification']['adverse']['unqualified_lines'], 32)
        self.assertEqual(region['qualification']['families_to_review'], 32)
        self.assertTrue(next(f for f in region['families'] if f['family_id'] == 'A')['needs_qualification'])


if __name__ == '__main__':
    unittest.main()
