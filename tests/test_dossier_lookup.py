"""Existing-dossier suggestions never create, merge or amend an entity."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

from ipbox import storage

try:
    from ipbox.dossier_lookup import check_existing_dossiers
except ImportError:
    check_existing_dossiers = None


class DossierLookupTests(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(':memory:')
        self.con.row_factory = sqlite3.Row
        self.addCleanup(self.con.close)
        self.con.executescript('''
            CREATE TABLE case_families(id TEXT PRIMARY KEY,company_norm TEXT,company_display TEXT,
                siren TEXT DEFAULT '',manual_region TEXT DEFAULT '',manual_sie TEXT DEFAULT '');
            CREATE TABLE entity_aliases(alias_norm TEXT,alias_display TEXT,family_id TEXT,relation TEXT);
            CREATE TABLE cases(family_id TEXT,fiscal_years TEXT,learning_region TEXT,sie TEXT,validated INTEGER);
            CREATE TABLE source_records(family_id TEXT,fiscal_years TEXT,learning_region TEXT,
                administration TEXT,is_current INTEGER DEFAULT 1,device TEXT DEFAULT '',raw_json TEXT DEFAULT '{}');
            CREATE TABLE case_events(family_id TEXT,fiscal_years TEXT,event_date TEXT);
            CREATE TABLE case_year_financials(family_id TEXT,fiscal_year TEXT);
        ''')

    def family(self, fid, company, siren='', *, norm=None, region='', sie=''):
        self.con.execute('INSERT INTO case_families VALUES(?,?,?,?,?,?)',
                         (fid, norm or company.upper(), company, siren, region, sie))

    def lookup(self, **query):
        self.assertTrue(callable(check_existing_dossiers), 'read-only dossier lookup is available')
        return check_existing_dossiers(connection=self.con, **query)

    def test_empty_or_insignificant_query_never_lists_the_portfolio(self):
        self.family('A', 'Alpha')
        for query in ({}, {'company': ' SA '}, {'company': 'a'}, {'siren': '12345'}):
            with self.subTest(query=query):
                data = self.lookup(**query)
                self.assertEqual(data['state'], 'needs_input')
                self.assertEqual(data['matches'], [])

    def test_exact_siren_precedes_the_name_and_echoes_normalized_query(self):
        self.family('LEGAL', 'Fiscal Mother', '834 605.032', region='Grand Est', sie='SIE Nancy')
        self.family('NAME', 'Operating Subsidiary', '123456789')
        data = self.lookup(company=' Operating Subsidiary ', siren='834.605 032')
        self.assertEqual(data['state'], 'checked')
        self.assertEqual(data['query'], {'company': 'Operating Subsidiary', 'siren': '834605032', 'exclude_family_id': ''})
        self.assertEqual((data['company'], data['siren']), ('Operating Subsidiary', '834605032'))
        self.assertEqual(data['matches'][0]['family_id'], 'LEGAL')
        self.assertEqual(data['matches'][0]['match_kind'], 'exact_siren')
        self.assertEqual(data['exact_count'], 1)
        homonym = next(m for m in data['matches'] if m['family_id'] == 'NAME')
        self.assertEqual(homonym['match_kind'], 'name_suggestion')
        self.assertIn('SIREN différent', homonym['confidence_label'])

    def test_accents_punctuation_and_legal_forms_normalize_without_fuzzy_identity(self):
        self.family('A', 'SAS Étoile-Conseil')
        data = self.lookup(company='etoile conseil')
        self.assertEqual([(m['family_id'], m['match_kind']) for m in data['matches']], [('A', 'exact_name')])
        self.assertEqual(data['exact_count'], 1)

    def test_two_character_company_is_searchable_while_siren_is_still_being_typed(self):
        self.family('A', 'AB', '123456789')
        data = self.lookup(company=' AB ', siren='123 45')
        self.assertEqual(data['state'], 'checked')
        self.assertEqual(data['matches'][0]['family_id'], 'A')
        self.assertEqual(data['query']['siren'], '12345')

    def test_typo_suggestions_are_distinct_from_exact_duplicates(self):
        self.family('A', 'Novaline Informatique')
        data = self.lookup(company='Novaline Informatiqu')
        self.assertEqual(data['exact_count'], 0)
        self.assertEqual(data['suggestion_count'], 1)
        self.assertEqual(data['matches'][0]['match_kind'], 'name_suggestion')
        self.assertIn('vérifier', data['matches'][0]['confidence_label'])

    def test_short_whole_name_in_a_composite_label_is_only_a_suggestion(self):
        self.family('FAM_AD68D4FD3013', 'TF1 (M) - E-TF1')
        data = self.lookup(company='TF1')
        self.assertEqual(data['state'], 'checked')
        self.assertEqual(data['exact_count'], 0)
        self.assertEqual(data['suggestion_count'], 1)
        self.assertEqual(data['matches'][0]['family_id'], 'FAM_AD68D4FD3013')
        self.assertEqual(data['matches'][0]['match_kind'], 'name_suggestion')
        self.assertIn('vérifier', data['matches'][0]['confidence_label'])

    def test_composite_name_suggestion_requires_whole_tokens_not_substrings(self):
        self.family('LONGER', 'TF10 (M) - Edition')
        self.family('PREFIX', 'SATF1 (M) - Edition')
        self.assertEqual(self.lookup(company='TF1')['matches'], [])

    def test_siren_conflict_on_composite_suggestion_remains_explicit(self):
        self.family('TF1', 'TF1 (M) - E-TF1', '123456789')
        data = self.lookup(company='TF1', siren='987654321')
        self.assertEqual(data['exact_count'], 0)
        self.assertEqual(data['suggestion_count'], 1)
        self.assertEqual(data['matches'][0]['match_kind'], 'name_suggestion')
        self.assertIn('SIREN différent', data['matches'][0]['confidence_label'])

    def test_legal_forms_alone_never_find_composite_name_suggestions(self):
        self.family('A', 'SAS TF1 (M) - E-TF1 SARL')
        for name in ('SAS', 'SA', 'SARL', 'SASU', 'EURL', 'Société'):
            with self.subTest(name=name):
                data = self.lookup(company=name)
                self.assertEqual(data['state'], 'needs_input')
                self.assertEqual(data['matches'], [])

    def test_parent_subsidiary_and_composite_labels_are_never_exact_name_matches(self):
        self.family('M', 'SEA DEV', norm='SEA DEV')
        self.family('S', 'SEA TPI', norm='SEA TPI')
        self.family('C', 'SOFINOREL (M) / NCI', norm='SOFINOREL')
        for company in ('SEA TPI GROUPE', 'SOFINOREL', 'NCI'):
            with self.subTest(company=company):
                self.assertEqual(self.lookup(company=company)['exact_count'], 0)

    def test_only_explicit_same_entity_aliases_are_exact_and_dossier_aliases_are_suggestions(self):
        self.family('A', 'Conseil Technologie Info Santé')
        self.family('M', 'Fiscal Mother')
        self.con.executemany('INSERT INTO entity_aliases VALUES(?,?,?,?)', [
            ('CTI SANTE', 'CTI Santé', 'A', 'same_entity'),
            ('OPERATING', 'Operating', 'M', 'dossier_alias'),
            ('SAME SIREN', 'Same Siren', 'M', 'same_siren_alias')])
        self.assertEqual(self.lookup(company='CTI Santé')['matches'][0]['match_kind'], 'exact_alias')
        for company in ('Operating', 'Same Siren'):
            with self.subTest(company=company):
                data = self.lookup(company=company)
                self.assertEqual(data['exact_count'], 0)
                self.assertEqual(data['matches'][0]['match_kind'], 'name_suggestion')

    def test_homonyms_stay_separate_and_exclusion_removes_only_current_family(self):
        self.family('A', 'Alpha', '111111111')
        self.family('B', 'Alpha', '222222222')
        data = self.lookup(company='Alpha')
        self.assertEqual([m['family_id'] for m in data['matches']], ['A', 'B'])
        self.assertEqual(data['exact_count'], 2)
        self.assertIn('identité à confirmer', data['matches'][0]['confidence_label'])
        excluded = self.lookup(company='Alpha', exclude_family_id='A')
        self.assertEqual([m['family_id'] for m in excluded['matches']], ['B'])
        self.assertEqual(excluded['query']['exclude_family_id'], 'A')

    def test_manual_territory_wins_and_only_explicit_fiscal_years_are_shown(self):
        self.family('A', 'Alpha', region='Occitanie', sie='SIE Toulouse')
        self.con.execute('INSERT INTO cases VALUES(?,?,?,?,?)', ('A', '2020; 2021', 'Grand Est', 'SIE Nancy', 1))
        self.con.execute('INSERT INTO source_records(family_id,fiscal_years,learning_region,administration) VALUES(?,?,?,?)',
                         ('A', 'Courrier reçu en 2026', 'Bretagne', 'SIE Rennes'))
        self.con.execute('INSERT INTO source_records(family_id,fiscal_years,device) VALUES(?,?,?)', ('A', '2018', 'CIR'))
        self.con.execute('INSERT INTO case_events VALUES(?,?,?)', ('A', '2023', '2026-11-20'))
        self.con.execute('INSERT INTO case_year_financials VALUES(?,?)', ('A', '2024'))
        match = self.lookup(company='Alpha')['matches'][0]
        self.assertEqual((match['region'], match['sie']), ('Occitanie', 'SIE Toulouse'))
        self.assertEqual(match['years'], ['2020', '2021', '2023', '2024'])

    def test_conflicting_source_territories_stay_unresolved_without_manual_override(self):
        self.family('A', 'Alpha')
        self.con.executemany('INSERT INTO cases VALUES(?,?,?,?,?)', [
            ('A', '2021', 'Grand Est', 'SIE Nancy', 1),
            ('A', '2022', 'Occitanie', 'SIE Toulouse', 1)])
        match = self.lookup(company='Alpha')['matches'][0]
        self.assertEqual((match['region'], match['sie']), ('', ''))

    def test_lookup_uses_only_read_statements_and_preserves_every_row(self):
        self.family('A', 'Alpha')
        before = '\n'.join(self.con.iterdump())
        writes = []
        denied = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE, sqlite3.SQLITE_CREATE_TABLE}
        def authorize(action, *args):
            if action in denied:
                writes.append(action)
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        self.con.set_authorizer(authorize)
        self.assertEqual(self.lookup(company='Alpha')['exact_count'], 1)
        self.con.set_authorizer(None)
        self.assertEqual(writes, [])
        self.assertEqual('\n'.join(self.con.iterdump()), before)

    def test_malformed_query_values_raise_a_user_error(self):
        for query in ({'company': []}, {'siren': {}}, {'exclude_family_id': True}):
            with self.subTest(query=query), self.assertRaises(ValueError):
                self.lookup(**query)

    def test_default_connection_reads_only_the_chosen_database_and_never_creates_it(self):
        self.family('A', 'Alpha')
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'isolated dossier.db'
            with closing(sqlite3.connect(database)) as target:
                target.executescript('\n'.join(self.con.iterdump()))
            before = database.read_bytes()
            with patch.object(storage, 'DB_PATH', database):
                self.assertEqual(check_existing_dossiers(company='Alpha')['exact_count'], 1)
            self.assertEqual(database.read_bytes(), before)
            missing = Path(directory) / 'missing.db'
            with patch.object(storage, 'DB_PATH', missing), self.assertRaises(sqlite3.OperationalError):
                check_existing_dossiers(company='Alpha')
            self.assertFalse(missing.exists())


if __name__ == '__main__':
    unittest.main()
