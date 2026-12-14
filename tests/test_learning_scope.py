"""Documentary learning and governance entries share the selected IP BOX perimeter."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipbox import storage
from ipbox.learning_insights import learning_insights


class LearningScopeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        patcher = patch.object(storage, 'DB_PATH', Path(self.temp.name) / 'learning.db')
        patcher.start()
        self.addCleanup(patcher.stop)
        storage.init_db()
        with storage.db() as con:
            for i, (fid, device) in enumerate((('IP', 'IPB'), ('FAV', 'IPB'), ('CREDIT', 'CIR'),
                                                ('INDEPENDENT', 'CIR'), ('OTHER', 'IPB')), 1):
                con.execute('INSERT INTO case_families(id,company_norm,company_display) VALUES(?,?,?)', (fid, fid, fid))
                con.execute('INSERT INTO source_records(source_name,source_row,family_id,device) VALUES(?,?,?,?)', ('Scope', i, fid, device))
            for cid, fid, year, procedure, outcome, validated, title, region in (
                ('CF2024', 'IP', '2024', 'controle_fiscal', 'defavorable', 1, 'Décision de rejet', 'R1'),
                ('RPC2022', 'IP', '2022', 'reclamation_contentieuse', 'defavorable', 1, 'Décision de rejet', 'R1'),
                ('RPC2024', 'IP', '2024', 'reclamation_contentieuse', 'defavorable', 1, 'Décision de rejet', 'R1'),
                ('FAVORABLE', 'FAV', '2024', 'controle_fiscal', 'favorable', 1, 'Décision IP BOX', 'R1'),
                ('CIR2024', 'CREDIT', '2024', 'controle_fiscal', 'defavorable', 1, 'Décision CIR', 'R1'),
                ('CIR_FAV', 'CREDIT', '2024', 'controle_fiscal', 'favorable', 1, 'Décision CIR', 'R1'),
                ('INDEP', 'INDEPENDENT', '2024', 'controle_fiscal', 'defavorable', 1, 'Décision IP BOX', 'R1'),
                ('UNVALIDATED', 'IP', '2024', 'controle_fiscal', 'defavorable', 0, 'Décision de rejet', 'R1'),
                ('CF20240', 'OTHER', '2025', 'controle_fiscal', 'defavorable', 1, 'Décision de rejet', 'R2'),
            ):
                con.execute('''INSERT INTO cases(id,family_id,company,fiscal_years,procedure_type,outcome,validated,
                            document_type,learning_region,source_quality,inspector,inspector_function)
                            VALUES(?,?,?,?,?,?,?,?,?,'decision_admin','Conseil documenté','Affaire suivie par')''',
                            (cid, fid, fid, year, procedure, outcome, validated, title, region))
                if outcome == 'defavorable':
                    con.execute("INSERT INTO motif_observations(case_id,category,submotive,importance,fact,human_status) VALUES(?,'CIR / R&D et Nexus','Dépenses écartées','Principal','Dépenses CIR écartées du Nexus','confirmed')", (cid,))
            for title, cases in (('matching', 'CF2024'), ('wrong_year', 'RPC2022'), ('wrong_procedure', 'RPC2024'),
                                 ('favorable', 'FAVORABLE'), ('credit_only', 'CIR2024'), ('independent', 'INDEP'),
                                 ('unvalidated', 'UNVALIDATED'), ('exact_ids', 'CF20240'), ('generic', ''),
                                 ('multi_source', 'RPC2022, CF2024')):
                con.execute("INSERT INTO knowledge_cards(scope_type,scope_value,title,observation,recommendation,source_case_ids,validated) VALUES('global','',?,'Constat validé','Conseil validé',?,1)", (title, cases))
                con.execute("INSERT INTO learning_candidates(scope_type,scope_value,theme,statement,action,support_case_ids,status) VALUES('global','',?,'Proposition à revoir','Action proposée',?,'submitted')", (title, cases))

    def governance_names(self, **filters):
        result = learning_insights(**filters)
        return ({c['title'] for c in result['manager_validated_cards']},
                {c['theme'] for c in result['learning_candidates']})

    def test_year_and_procedure_cards_and_candidates_need_matching_validated_case(self):
        expected = {'matching', 'favorable', 'independent', 'multi_source'}
        cards, candidates = self.governance_names(fiscal_year='2024', procedure='CF')
        self.assertEqual(cards, expected)
        self.assertEqual(candidates, expected)

    def test_year_and_procedure_filters_work_independently(self):
        cards, candidates = self.governance_names(fiscal_year='2024')
        self.assertIn('wrong_procedure', cards & candidates)
        self.assertNotIn('wrong_year', cards | candidates)
        cards, candidates = self.governance_names(procedure='RPC')
        self.assertEqual(cards, {'wrong_year', 'wrong_procedure', 'multi_source'})
        self.assertEqual(candidates, cards)

    def test_credit_only_family_is_excluded_but_independent_ipbox_proof_and_all_motives_remain(self):
        result = learning_insights(fiscal_year='2024', procedure='CF')
        evidence = [e for insight in result['insights'] for e in insight['evidence']]
        self.assertEqual({e['case_id'] for e in evidence}, {'CF2024', 'INDEP'})
        self.assertTrue(all('CIR' in e['fact'] and 'Nexus' in e['fact'] for e in evidence))
        self.assertEqual(result['summary']['favorable_documented_families_separate'], 1)

    def test_unfiltered_global_retains_generic_and_general_governance(self):
        cards, candidates = self.governance_names()
        self.assertTrue({'generic', 'matching', 'wrong_year', 'wrong_procedure', 'favorable'} <= cards)
        self.assertTrue({'generic', 'matching', 'wrong_year', 'wrong_procedure', 'favorable'} <= candidates)
        self.assertNotIn('credit_only', cards | candidates)

    def test_cross_filters_cannot_expose_card_with_only_other_region_support(self):
        cards, candidates = self.governance_names(region='R1')
        self.assertNotIn('exact_ids', cards | candidates)
        self.assertNotIn('generic', cards | candidates)
        self.assertIn('favorable', cards & candidates)

    def test_filtered_read_keeps_consultant_governance_and_document_rows_unchanged(self):
        before = {table: storage.rows(f'SELECT * FROM {table} ORDER BY id')
                  for table in ('knowledge_cards', 'learning_candidates', 'motif_observations', 'cases')}
        result = learning_insights(fiscal_year='2024', procedure='CF')
        self.assertTrue(all(c['status'] == 'submitted' for c in result['learning_candidates']))
        self.assertTrue(all(c['observation'] == 'Constat validé' for c in result['manager_validated_cards']))
        self.assertEqual(before, {table: storage.rows(f'SELECT * FROM {table} ORDER BY id') for table in before})

    def test_family_only_candidates_remain_general_and_cannot_claim_a_selected_year(self):
        with storage.db() as con:
            for theme, fid in (('active_family_only', 'IP'), ('credit_family_only', 'CREDIT')):
                con.execute("INSERT INTO learning_candidates(scope_type,scope_value,theme,statement,action,support_family_ids,status) VALUES('global','',?,'Proposition','À revoir',?,'candidate')", (theme, fid))
        _, general = self.governance_names()
        self.assertIn('active_family_only', general)
        self.assertNotIn('credit_family_only', general)
        _, scoped = self.governance_names(fiscal_year='2024')
        self.assertNotIn('active_family_only', scoped)

    def test_manual_geography_applies_to_favorable_documentary_support(self):
        with storage.db() as con:
            con.execute("UPDATE case_families SET manual_region='R3' WHERE id='FAV'")
        result = learning_insights(region='R3', fiscal_year='2024', procedure='CF')
        self.assertEqual({c['title'] for c in result['manager_validated_cards']}, {'favorable'})
        self.assertEqual(result['summary']['favorable_documented_families_separate'], 1)
        self.assertEqual(result['summary']['adverse_documented_families'], 0)

    def test_existing_card_revision_metadata_is_returned_when_schema_has_fields(self):
        with storage.db() as con:
            columns = {r['name'] for r in con.execute('PRAGMA table_info(knowledge_cards)')}
            for name in ('theme', 'submotive'):
                if name not in columns:
                    con.execute(f'ALTER TABLE knowledge_cards ADD COLUMN {name} TEXT DEFAULT ""')
            con.execute("UPDATE knowledge_cards SET theme='R&D éligible',submotive='Dépenses écartées' WHERE title='matching'")
        card = next(c for c in learning_insights()['manager_validated_cards'] if c['title'] == 'matching')
        self.assertEqual(card['theme'], 'R&D éligible')
        self.assertEqual(card['submotive'], 'Dépenses écartées')

    def test_card_family_links_deduplicate_cases_and_include_original_support_outside_year_filter(self):
        original = 'CF2024, FAVORABLE, RPC2022, CF20240'
        with storage.db() as con:
            con.execute('UPDATE knowledge_cards SET source_case_ids=? WHERE title=?', (original, 'matching'))
        cards = {c['title']: c for c in learning_insights(fiscal_year='2024', procedure='CF')['manager_validated_cards']}
        self.assertEqual(cards['multi_source']['source_case_ids'], 'RPC2022, CF2024')
        self.assertEqual(cards['multi_source']['source_family_ids'], 'IP', 'two source cases in the same dossier give one family link')
        self.assertEqual(cards['matching']['source_case_ids'], original)
        self.assertEqual(cards['matching']['source_family_ids'], 'FAV,IP,OTHER', 'the original source families remain attached across fiscal-year filters')


if __name__ == '__main__':
    unittest.main()
