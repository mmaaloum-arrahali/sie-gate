"""Navigation is a read-only projection; original documentary grounds survive."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipbox import storage, bi_engine, finance, sie_gate_core, analytics
from ipbox.learning_insights import learning_insights


class MotifNavigationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        override = patch.object(storage, 'DB_PATH', Path(temp.name) / 'navigation.db')
        override.start()
        self.addCleanup(override.stop)
        storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display,manual_region) VALUES('IP','IP','IP example','R1')")
            con.execute("INSERT INTO source_records(source_name,family_id,device,fiscal_years,procedure_type,issue_outcome) VALUES('fixture','IP','IPB','2023','controle_fiscal','defavorable')")
            con.execute("""INSERT INTO cases(id,family_id,company,fiscal_years,procedure_type,outcome,validated,document_type,learning_region,source_quality,source_file)
                VALUES('DOC','IP','IP example','2023','controle_fiscal','defavorable',1,'Décision IP BOX','R1','decision_admin','source.pdf')""")
            con.execute("INSERT INTO documents(id,case_id,filename) VALUES(81,'DOC','source.pdf')")
            self.examples = [
                (1, 'R&D éligible', 'Nature R&D', 'Aucun verrou technique ni démarche de recherche démontré.'),
                (2, 'Nexus / lien dépenses-actif', 'Lien direct', 'Le lien direct des dépenses de R&D avec le logiciel n’est pas établi.'),
                (3, 'Justificatifs / traçabilité', 'Personnel', 'Les fonctions et qualifications des personnels R&D ne sont pas précisées.'),
                (4, 'Justificatifs / traçabilité', 'Contrats', 'Les contrats ne permettent pas de rattacher les revenus de concession à la comptabilité.'),
                (5, 'Formel / procédure', 'Délai', 'La réclamation est irrecevable car déposée hors délai.'),
                (6, 'Justificatifs / traçabilité', 'Annexes', 'Les annexes ne sont pas transmises.'),
                (7, 'Justificatifs / traçabilité', 'Plusieurs objets', 'L’originalité du logiciel et la ventilation des revenus ne sont pas démontrées.'),
            ]
            for mid, category, submotive, fact in self.examples:
                con.execute("INSERT INTO motif_observations(id,case_id,category,submotive,fact,pages,importance,human_status) VALUES(?,'DOC',?,?,?,'4','Principal','confirmed')", (mid, category, submotive, fact))
            con.execute("INSERT INTO motif_observations(id,case_id,category,submotive,fact,human_status) VALUES(99,'DOC','R&D éligible','Brouillon','Non confirmé','draft')")

    def test_learning_groups_rd_and_nexus_once_without_losing_original_sources(self):
        result = learning_insights()
        grouped = [x for x in result['insights'] if x['theme'] == 'R&D et lien dépenses-actif']
        self.assertEqual(len(grouped), 1, 'The current learning screen must receive the shared R&D/Nexus group')
        self.assertEqual(grouped[0]['support_families'], 1)
        self.assertEqual({x['motive_id'] for x in grouped[0]['evidence']}, {1, 2})
        self.assertEqual({x['source_category'] for x in grouped[0]['evidence']}, {'R&D éligible', 'Nexus / lien dépenses-actif'})
        self.assertTrue(all(x['documents'][0]['id'] == 81 and x['pages'] == '4' for x in grouped[0]['evidence']))

    def test_documentary_gaps_follow_their_subject_and_unknown_stays_unqualified(self):
        result = learning_insights()
        by_id = {e['motive_id']: e for group in result['insights'] for e in group['evidence']}
        self.assertEqual(by_id[3].get('navigation_families'), ['Technique'])
        self.assertEqual(by_id[4].get('navigation_families'), ['Financier'])
        self.assertEqual(by_id[6].get('navigation_families'), ['À qualifier'])
        self.assertEqual(by_id[7].get('navigation_families'), ['Technique', 'Financier'])
        self.assertEqual(set(by_id), {1, 2, 3, 4, 5, 6, 7})
        self.assertIn('personnel', by_id[3]['display_label'].lower())

    def test_current_learning_provides_three_primary_families_plus_unqualified(self):
        result = learning_insights()
        navigation = result.get('navigation_families', [])
        self.assertEqual([x['family'] for x in navigation], ['Technique', 'Financier', 'Procédural', 'À qualifier'])
        self.assertTrue(all(x['support_families'] == 1 for x in navigation))
        self.assertTrue(all(x['groups'] for x in navigation))

    def test_raw_category_and_group_filters_both_retain_exact_evidence(self):
        raw = learning_insights(theme='R&D éligible')
        self.assertEqual({e['motive_id'] for x in raw['insights'] for e in x['evidence']}, {1})
        grouped = learning_insights(theme='R&D et lien dépenses-actif')
        self.assertEqual({e['motive_id'] for x in grouped['insights'] for e in x['evidence']}, {1, 2})

    def test_matrix_keeps_every_source_and_documentary_gaps_do_not_become_procedural(self):
        cells = sie_gate_core.learning_matrix(include_tracking=False)['cells']
        ids = {cell['axis']: {m['id'] for item in cell['documented'] for m in item['motifs']} for cell in cells}
        self.assertEqual(ids.get('Technique'), {1, 2, 3, 7})
        self.assertEqual(ids.get('Financier'), {4, 7})
        self.assertEqual(ids.get('Procédural'), {5})
        self.assertEqual(ids.get('À qualifier'), {6})
        self.assertTrue(all(cell['documented_count'] == 1 for cell in cells))

    def test_bi_groups_count_a_dossier_once_and_raw_filter_remains_usable(self):
        result = bi_engine.regional_bi()
        grouped = [x for x in result['top_motifs'] if x['label'] == 'R&D et lien dépenses-actif']
        self.assertEqual(grouped, [{'label': 'R&D et lien dépenses-actif', 'count': 1}])
        self.assertEqual([x['family'] for x in result.get('motif_navigation', [])], ['Technique', 'Financier', 'Procédural', 'À qualifier'])
        self.assertEqual({e['id'] for e in result['families'][0]['motif_evidence']}, {1, 2, 3, 4, 5, 6, 7})
        self.assertEqual(bi_engine.regional_bi(motif='R&D éligible')['kpis']['families'], 1)
        self.assertEqual(bi_engine.regional_bi(motif='R&D et lien dépenses-actif')['kpis']['families'], 1)
        self.assertEqual(bi_engine.regional_bi(axis='Financier')['kpis']['families'], 1)

    def test_generic_document_request_is_not_a_procedural_risk(self):
        self.assertEqual(bi_engine._axis('Justificatifs / traçabilité'), 'À qualifier')
        self.assertEqual(finance._motif_axis('Justificatifs / traçabilité'), 'À qualifier')

    def test_finance_endpoint_uses_shared_classification_without_a_procedural_default(self):
        from ipbox import server
        self.assertEqual(server._motif_axis('Justificatifs / traçabilité'), 'À qualifier')
        self.assertEqual(server._motif_axis('Justificatifs / traçabilité', fact='Les contrats ne justifient pas les revenus de concession.'), 'Financier / valorisation')

    def test_financial_attribution_needs_the_documentary_subject(self):
        line = {'family_id': 'IP', 'source_case_id': 'DOC'}
        generic = {'category': 'Justificatifs / traçabilité', 'submotive': 'Annexes',
                   'fact': 'Les annexes ne sont pas transmises.', 'importance': 'Principal'}
        result = finance._choose_motif(line, 'adverse', {}, {'DOC': [generic]})
        self.assertFalse(result['qualified'], 'An unexplained missing document cannot qualify a procedural financial risk')
        staffing = {**generic, 'submotive': 'Personnel R&D', 'fact': 'Les fonctions et qualifications du personnel de recherche sont absentes.'}
        result = finance._choose_motif(line, 'adverse', {}, {'DOC': [staffing]})
        self.assertTrue(result['qualified'])
        self.assertEqual(result['axis'], 'Technique / éligibilité')

    def test_dossier_rows_use_the_same_projection_without_replacing_edit_identity(self):
        result = analytics.family_user_detail('IP')
        by_id = {item['id']: item for item in result['raw_motifs']}
        self.assertEqual(by_id[3].get('navigation', {}).get('families'), ['Technique'])
        self.assertEqual(by_id[4].get('navigation', {}).get('families'), ['Financier'])
        self.assertEqual(by_id[6].get('navigation', {}).get('families'), ['À qualifier'])
        self.assertEqual(by_id[2]['category'], 'Nexus / lien dépenses-actif')
        self.assertEqual(by_id[2]['case_id'], 'DOC')
        self.assertEqual(by_id[2]['pages'], '4')
        self.assertEqual(result.get('motif_navigation', {}).get('Justificatifs / traçabilité', {}).get('families'), ['À qualifier'])

    def test_projection_leaves_original_rows_unchanged(self):
        before = storage.rows('SELECT * FROM motif_observations ORDER BY id')
        learning_insights()
        bi_engine._motifs_by_family()
        sie_gate_core.learning_matrix(include_tracking=False)
        self.assertEqual(storage.rows('SELECT * FROM motif_observations ORDER BY id'), before)


if __name__ == '__main__':
    unittest.main()
