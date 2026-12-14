"""Assisted enrichment never overwrites a consultant's classification or identity."""
import importlib.util
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager

@contextmanager
def connection(path):
    con=sqlite3.connect(path)
    try:
        with con:yield con
    finally:con.close()

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('sector_matching_tool',ROOT/'outils/sector_matching.py')
matching=importlib.util.module_from_spec(SPEC) if SPEC and SPEC.loader and (ROOT/'outils/sector_matching.py').exists() else None
if matching:SPEC.loader.exec_module(matching)


class SectorMatchingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.database=self.root/'input.db';self.cache=self.root/'official';self.cache.mkdir()
        with connection(self.database) as con:
            con.executescript("CREATE TABLE case_families(id TEXT PRIMARY KEY,company_display TEXT,siren TEXT,naf_code TEXT DEFAULT '',naf_version TEXT DEFAULT 'NAFRev2',updated_at TEXT);CREATE TABLE audit_log(id INTEGER PRIMARY KEY,event_type TEXT,entity_type TEXT,entity_id TEXT,payload_json TEXT);")
            con.execute("INSERT INTO case_families(id,company_display,siren) VALUES('A','Alpha logiciels','123456789')")
        self.official('123456789','Alpha logiciels','62.01Z')

    def official(self,siren,name,code,**extra):
        data={'requested_siren':siren,'source_url':'https://recherche-entreprises.api.gouv.fr/search?q='+siren+'&per_page=1','retrieved_at':'2026-11-19T12:00:00+00:00','result':{'siren':siren,'nom_complet':name,'activite_principale':code,**extra}}
        (self.cache/('official-'+siren+'.json')).write_text(json.dumps(data),encoding='utf-8')

    def plan(self,supplements=()):
        self.assertIsNotNone(matching,'the matching tool must exist')
        return matching.build_plan(self.database,self.cache,list(supplements),ROOT)

    def backup(self):
        target=self.root/'before.db'
        with connection(self.database) as source,connection(target) as backup:source.backup(backup)
        return target

    def test_existing_exact_siren_gets_the_official_legal_entity_activity(self):
        self.official('123456789','Alpha logiciels','58.29A',siege={'activite_principale':'58.29C'})
        row=self.plan()['rows'][0]
        self.assertEqual((row['status'],row['naf_code'],row['naf_version']),('ready','58.29A','NAFRev2'))
        self.assertIn('head_office_activity_differs',row['warnings'])

    def test_name_only_or_wrong_siren_cannot_produce_a_ready_match(self):
        path=self.cache/'official-123456789.json';data=json.loads(path.read_text());data['result']['siren']='987654321';path.write_text(json.dumps(data))
        self.assertNotEqual(self.plan()['rows'][0]['status'],'ready')

    def test_local_explicit_identity_requires_official_name_agreement(self):
        with connection(self.database) as con:con.execute("UPDATE case_families SET siren='' WHERE id='A'")
        evidence={'family_id':'A','company':'Alpha logiciels','siren':'123456789','match_name':'Alpha logiciels','match_kind':'exact_normalized_legal_name_or_registered_alias','source_file':'source.xlsx','sheet':'Clients','row':5}
        self.assertEqual(self.plan([evidence])['rows'][0]['status'],'ready')
        self.official('123456789','Une autre société','62.01Z')
        self.assertEqual(self.plan([evidence])['rows'][0]['status'],'review_identity')

    def test_conflicting_local_identifiers_and_unofficial_urls_are_not_applied(self):
        with connection(self.database) as con:con.execute("UPDATE case_families SET siren='' WHERE id='A'")
        candidates=[{'family_id':'A','siren':value} for value in ('123456789','987654321')]
        self.assertEqual(self.plan(candidates)['rows'][0]['status'],'review_identity')
        with connection(self.database) as con:con.execute("UPDATE case_families SET siren='123456789' WHERE id='A'")
        path=self.cache/'official-123456789.json';data=json.loads(path.read_text());data['source_url']='https://example.com/search?q=123456789';path.write_text(json.dumps(data))
        self.assertNotEqual(self.plan()['rows'][0]['status'],'ready')

    def test_apply_is_audited_requires_backup_and_preserves_later_manual_corrections(self):
        plan=self.plan();backup=self.backup()
        with self.assertRaises(ValueError):matching.apply_plan(self.database,plan,self.root/'absent.db',ROOT)
        with connection(self.database) as con:con.execute("UPDATE case_families SET naf_code='63.11Z' WHERE id='A'")
        result=matching.apply_plan(self.database,plan,backup,ROOT)
        self.assertEqual(result['applied'],0)
        with connection(self.database) as con:
            self.assertEqual(con.execute('SELECT naf_code FROM case_families').fetchone()[0],'63.11Z')
            self.assertEqual(con.execute('SELECT COUNT(*) FROM audit_log').fetchone()[0],0)

    def test_apply_records_evidence_and_adds_only_a_verified_missing_identifier(self):
        with connection(self.database) as con:con.execute("UPDATE case_families SET siren='' WHERE id='A'")
        evidence={'family_id':'A','company':'Alpha logiciels','siren':'123456789','match_name':'Alpha logiciels','match_kind':'explicit_taxpayer_siren_and_official_legal_name','evidence_document_id':7,'page':1}
        plan=self.plan([evidence]);result=matching.apply_plan(self.database,plan,self.backup(),ROOT)
        self.assertEqual((result['applied'],result['identifiers_added']),(1,1))
        with connection(self.database) as con:
            self.assertEqual(con.execute('SELECT siren,naf_code FROM case_families').fetchone(),('123456789','62.01Z'))
            event=con.execute('SELECT event_type,payload_json FROM audit_log').fetchone()
            self.assertEqual(event[0],'activity_enriched');self.assertIn('recherche-entreprises.api.gouv.fr',event[1]);self.assertIn('evidence_document_id',event[1])
        self.assertEqual(matching.apply_plan(self.database,plan,self.root/'before.db',ROOT)['applied'],0)

    def test_invalid_or_tampered_activity_is_not_written(self):
        self.official('123456789','Alpha logiciels','00.00Z')
        self.assertNotEqual(self.plan()['rows'][0]['status'],'ready')
        self.official('123456789','Alpha logiciels','62.01Z');plan=self.plan();plan['rows'][0]['naf_code']='63.11Z'
        with self.assertRaises(ValueError):matching.apply_plan(self.database,plan,self.backup(),ROOT)
        with connection(self.database) as con:self.assertEqual(con.execute('SELECT naf_code FROM case_families').fetchone()[0],'')

    def test_a_local_name_from_an_unrelated_dossier_does_not_bind_its_siren(self):
        with connection(self.database) as con:con.execute("UPDATE case_families SET company_display='Beta comptabilité',siren='' WHERE id='A'")
        evidence={'family_id':'A','siren':'123456789','match_name':'Alpha logiciels','match_kind':'exact_normalized_legal_name_or_registered_alias','source_file':'source.xlsx'}
        self.assertEqual(self.plan([evidence])['rows'][0]['status'],'review_identity')

    def test_apply_rechecks_local_identity_and_canonical_siren_after_plan_edits(self):
        plan=self.plan();plan['rows'][0]['expected_siren']='987654321'
        with connection(self.database) as con:con.execute("UPDATE case_families SET siren='987654321' WHERE id='A'")
        with self.assertRaises(ValueError):matching.apply_plan(self.database,plan,self.backup(),ROOT)
        with connection(self.database) as con:con.execute("UPDATE case_families SET siren='' WHERE id='A'")
        evidence={'family_id':'A','siren':'123456789','match_name':'Alpha logiciels','match_kind':'explicit_taxpayer_siren_and_official_legal_name','evidence_document_id':7,'page':1}
        plan=self.plan([evidence]);plan['rows'][0]['identity_evidence']={'bogus':True}
        with self.assertRaises(ValueError):matching.apply_plan(self.database,plan,self.backup(),ROOT)

    def test_matching_does_not_replace_a_preexisting_code_even_in_an_edited_plan(self):
        plan=self.plan()
        with connection(self.database) as con:con.execute("UPDATE case_families SET naf_code='63.11Z' WHERE id='A'")
        plan['rows'][0]['expected_naf_code']='63.11Z'
        with self.assertRaises(ValueError):matching.apply_plan(self.database,plan,self.backup(),ROOT)

    def test_a_consultants_explicit_empty_classification_is_preserved(self):
        with connection(self.database) as con:
            con.execute("INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('activity_corrected','family','A','{}')")
        self.assertEqual(self.plan()['rows'][0]['status'],'manual_choice_protected')

    def test_a_manual_clear_after_the_plan_is_also_preserved(self):
        plan=self.plan();backup=self.backup()
        with connection(self.database) as con:
            con.execute("INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('activity_corrected','family','A','{}')")
        self.assertEqual(matching.apply_plan(self.database,plan,backup,ROOT)['applied'],0)
