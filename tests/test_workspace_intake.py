import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipbox import storage, server
try:
    from ipbox.workspace_intake import create_intake, IntakeConflict
except ImportError:
    create_intake = None
    IntakeConflict = ValueError


class WorkspaceIntakeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db_patch = patch.object(storage, 'DB_PATH', self.root/'test.db')
        self.db_patch.start()
        storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display,manual_sie,manual_procedure) VALUES('EXISTING','EXISTING','Existing client','SIE origine','reclamation_contentieuse')")
        self.payload = {'request_id': 'test-intake-0001', 'company': 'Nouveau client exemple', 'procedure': 'CF',
                        'fiscal_years': '2023;2024', 'stage_code': 'cf_start', 'event_date': '2026-11-17',
                        'summary': 'Avis de vérification reçu', 'sie': 'SIE Nancy', 'region': 'Grand Est'}

    def tearDown(self):
        self.db_patch.stop()
        self.temp.cleanup()

    def test_inspector_affiliation_is_saved_for_family_and_first_stage(self):
        import json
        from ipbox.analytics import update_family
        payload = dict(self.payload, inspector='Alice Martin', affiliation_kind='sie', affiliation_service='Nancy')
        result = create_intake(payload, {'id':'consultant'})
        fid = result['family_id']
        def saved():
            return storage.row('SELECT inspector_affiliation FROM case_families WHERE id=?',(fid,))['inspector_affiliation']
        affiliation = json.loads(saved())
        self.assertEqual(affiliation, {'name':'Alice Martin','kind':'sie','service':'SIE Nancy'})
        event = storage.row('SELECT participants_json FROM case_events WHERE id=?',(result['event_id'],))
        self.assertEqual(json.loads(event['participants_json'])['affiliations'], [affiliation])
        update_family(fid, dict(manual_inspector='Alice Martin',affiliation_kind='direction',affiliation_service='DIRCOFI Est'))
        self.assertEqual(json.loads(saved())['service'],'DIRCOFI Est')
        update_family(fid, {'manual_inspector':'Autre personne'})
        self.assertEqual(saved(), '')
        with self.assertRaises(ValueError):
            update_family(fid, dict(manual_inspector='',affiliation_kind='direction',affiliation_service='DIRCOFI Est'))

    def test_new_family_and_round_have_an_explicit_process_and_tax_year_scope(self):
        self.assertTrue(callable(create_intake))
        result = create_intake(self.payload, {'id': 'consultant', 'display_name': 'Consultant'})
        event = storage.row('SELECT * FROM case_events WHERE id=?', (result['event_id'],))
        self.assertEqual(event['fiscal_years'], '2023;2024')
        self.assertEqual(event['procedure_path'], 'control')
        self.assertEqual(event['stage_code'], 'cf_start')
        self.assertEqual(event['source_tier'], 'human_edit')
        self.assertEqual(storage.rows('SELECT * FROM case_year_financials'), [])
        self.assertEqual(storage.rows('SELECT * FROM motif_observations'), [])
        from ipbox.journey_engine import build_family_journeys
        model = build_family_journeys(result['family_id'])
        self.assertTrue(any(p['type']=='CF' and p['years']==['2023','2024'] for p in model['processes']))

    def test_same_request_is_idempotent_and_a_changed_request_is_rejected(self):
        one = create_intake(self.payload, {'id': 'consultant'})
        two = create_intake(self.payload, {'id': 'consultant'})
        self.assertEqual(one['event_id'], two['event_id'])
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM case_events')['n'], 1)
        with self.assertRaises(IntakeConflict):
            create_intake({**self.payload, 'fiscal_years': '2025'}, {'id': 'consultant'})

    def test_advice_request_is_saved_as_preparation_without_filing_or_reclamation(self):
        request={**self.payload,'procedure':'RESCRIT','stage_code':'rescrit_preparation','summary':'Avis sollicité sur le dossier à présenter'}
        result=create_intake(request,{'id':'consultant'})
        event=storage.row('SELECT * FROM case_events WHERE id=?',(result['event_id'],))
        self.assertEqual(event['procedure_path'],'rescrit')
        self.assertEqual(event['stage_code'],'rescrit_preparation')
        self.assertFalse(storage.rows("SELECT * FROM case_events WHERE stage_code IN ('rescrit_filed','rpc_filed')"))
        from ipbox.journey_engine import build_family_journeys
        model=build_family_journeys(result['family_id'])
        self.assertTrue(any(p['type']=='RESCRIT' for p in model['processes']))

    def test_explicit_city_is_saved_for_new_family_without_guessing_from_sie(self):
        result=create_intake({**self.payload,'city':'Nancy'},{'id':'consultant'})
        self.assertEqual(storage.row('SELECT manual_city FROM case_families WHERE id=?',(result['family_id'],))['manual_city'],'Nancy')

    def test_explicit_inspector_is_saved_for_new_family(self):
        result=create_intake({**self.payload,'inspector':'Alice Inspectrice'},{'id':'consultant'})
        self.assertEqual(storage.row('SELECT manual_inspector FROM case_families WHERE id=?',(result['family_id'],))['manual_inspector'],'Alice Inspectrice')

    def test_explicit_inspector_updates_only_when_entered_on_existing_family(self):
        create_intake({**self.payload,'family_id':'EXISTING','inspector':'Bob Inspecteur','company':''},{'id':'consultant'})
        self.assertEqual(storage.row("SELECT manual_inspector FROM case_families WHERE id='EXISTING'")['manual_inspector'],'Bob Inspecteur')

    def test_new_family_keeps_explicit_official_naf_in_the_creation_transaction(self):
        result=create_intake({**self.payload,'naf_code':'6201z','naf_version':'NAFRev2'},{'id':'consultant'})
        family=storage.row('SELECT naf_code,naf_version FROM case_families WHERE id=?',(result['family_id'],))
        self.assertEqual((family['naf_code'],family['naf_version']),('62.01Z','NAFRev2'))

    def test_invalid_new_activity_does_not_create_a_family_or_round(self):
        with self.assertRaises(ValueError):
            create_intake({**self.payload,'naf_code':'00.00Z','naf_version':'NAFRev2'},{'id':'consultant'})
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM case_families')['n'],1)
        self.assertEqual(storage.rows('SELECT * FROM case_events'),[])

    def test_existing_activity_is_not_overwritten_by_a_new_round_search(self):
        with storage.db() as con:
            con.execute("UPDATE case_families SET naf_code='62.01Z',naf_version='NAFRev2' WHERE id='EXISTING'")
        create_intake({**self.payload,'family_id':'EXISTING','naf_code':'63.11Z','naf_version':'NAFRev2'},{'id':'consultant'})
        self.assertEqual(storage.row("SELECT naf_code FROM case_families WHERE id='EXISTING'")['naf_code'],'62.01Z')

    def test_new_activity_is_part_of_the_intake_idempotency_content(self):
        payload={**self.payload,'naf_code':'62.01Z','naf_version':'NAFRev2'}
        one=create_intake(payload,{'id':'consultant'})
        self.assertEqual(create_intake(payload,{'id':'consultant'})['family_id'],one['family_id'])
        with self.assertRaises(IntakeConflict):
            create_intake({**payload,'naf_code':'63.11Z'},{'id':'consultant'})

    def test_existing_family_identity_and_other_procedures_are_preserved(self):
        result = create_intake({**self.payload, 'family_id': 'EXISTING', 'company': ''}, {'id': 'consultant'})
        self.assertEqual(result['family_id'], 'EXISTING')
        family = storage.row("SELECT * FROM case_families WHERE id='EXISTING'")
        self.assertEqual(family['manual_sie'], 'SIE origine')
        self.assertEqual(family['manual_procedure'], 'reclamation_contentieuse')

    def test_duplicate_company_requires_an_explicit_existing_family_choice(self):
        with self.assertRaises(IntakeConflict):
            create_intake({**self.payload, 'company': 'EXISTING'}, {'id': 'consultant'})
        self.assertEqual(storage.rows('SELECT * FROM case_events'), [])

    def test_invalid_scope_is_atomic_and_document_dates_do_not_create_years(self):
        for fields in ({'fiscal_years': ''}, {'fiscal_years': '17/11/2026'}, {'fiscal_years': '2021 ou 2022'},
                       {'procedure': 'CIR'}, {'stage_code': 'rpc_filed'}, {'event_date': '2026-02-30'}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                create_intake({**self.payload, **fields}, {'id': 'consultant'})
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM case_families')['n'], 1)

    def test_rpc_preparation_is_not_a_filing_or_a_rejection(self):
        result = create_intake({**self.payload, 'procedure': 'RPC', 'stage_code': 'rpc_preparation'}, {'id': 'consultant'})
        event = storage.row('SELECT * FROM case_events WHERE id=?', (result['event_id'],))
        self.assertEqual(event['stage_code'], 'rpc_preparation')
        self.assertNotIn(event['event_type'], ('rpc_filed', 'rpc_deposee', 'rejet_rpc'))
        self.assertFalse(event['outcome'])

    def test_upload_duplicate_from_another_client_is_not_attached(self):
        import hashlib
        content = b'%PDF-test-existing'
        with storage.db() as con:
            con.execute("INSERT INTO cases(id,family_id,company) VALUES('OTHER_CASE','EXISTING','Existing client')")
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('OTHER','OTHER','Other client')")
            eid = con.execute("INSERT INTO case_events(family_id,source_tier) VALUES('OTHER','human_edit')").lastrowid
            con.execute("INSERT INTO documents(case_id,filename,sha256) VALUES('OTHER_CASE','original.pdf',?)", (hashlib.sha256(content).hexdigest(),))
        data, status = server._store_pdfs_on_event(eid, {}, [{'filename': 'same.pdf', 'content': content}])
        self.assertTrue(data['results'][0].get('error'))
        self.assertEqual(storage.rows('SELECT * FROM event_documents'), [])

    def test_dic_document_inherits_explicit_event_years_and_remains_dic(self):
        docs = self.root/'data/documents'
        docs.mkdir(parents=True)
        with storage.db() as con:
            eid = con.execute("INSERT INTO case_events(family_id,procedure_path,stage_code,fiscal_years,source_tier) VALUES('EXISTING','dic','dic_request','2023','human_edit')").lastrowid
        with patch.object(server, 'ROOT', self.root), patch.object(server, 'DOCS', docs), patch.object(server, '_start_analysis_job'):
            data, status = server._store_pdfs_on_event(eid, {}, [{'filename': 'dic.pdf', 'content': b'%PDF-1.4 test doc'}])
        case = storage.row('SELECT * FROM cases WHERE id=?', (data['results'][0]['case_id'],))
        self.assertEqual(case['procedure_type'], 'dic')
        self.assertEqual(case['fiscal_years'], '2023')

    def test_global_quality_routes_refuse_consultants_before_loading_the_data(self):
        for path in ('/api/data-quality', '/api/integrity-audit', '/api/corpus-reliability', '/api/quality/scope'):
            with self.subTest(path=path):
                handler = object.__new__(server.Handler)
                handler.path = path
                with patch.object(handler, 'send_json') as response, patch.object(server, '_request_actor', return_value={'role': 'consultant'}), patch.object(server, '_cached', return_value={}):
                    handler.do_GET()
                    self.assertEqual(response.call_args.args[1], 403)

    def test_consultant_can_still_read_quality_context_for_a_specific_dossier(self):
        handler = object.__new__(server.Handler)
        handler.path = '/api/quality/scope?family_id=EXISTING'
        with patch.object(handler, 'send_json') as response, patch.object(server, '_request_actor', return_value={'role': 'consultant'}), patch.object(server, 'rows', return_value=[]):
            handler.do_GET()
            self.assertEqual(response.call_args.args[0], {'items': []})

    def test_global_quality_arbitration_is_privileged(self):
        handler = object.__new__(server.Handler)
        handler.path = '/api/quality/scope/resolve'
        with patch.object(handler, 'body_json', return_value={}), patch.object(handler, 'send_json') as response, patch.object(server, '_request_actor', return_value={'role':'consultant'}):
            handler.do_POST()
            self.assertEqual(response.call_args.args[1], 403)

    def test_merge_keeps_the_original_retry_key_and_returns_the_surviving_family(self):
        from ipbox.identity import _merge_family
        result = create_intake(self.payload, {'id':'consultant'})
        with storage.db() as con:
            source = con.execute('SELECT * FROM case_families WHERE id=?',(result['family_id'],)).fetchone()
            target = con.execute("SELECT * FROM case_families WHERE id='EXISTING'").fetchone()
            _merge_family(con,source,target,'Unit test')
        repeated = create_intake(self.payload, {'id':'consultant'})
        self.assertTrue(repeated['replayed'])
        self.assertEqual(repeated['family_id'],'EXISTING')
        self.assertEqual(repeated['event_id'],result['event_id'])

    def test_exact_round_deduplication_preserves_both_retry_keys(self):
        from ipbox.family_governance import _dedupe_manual_events
        payload = {**self.payload,'family_id':'EXISTING'}
        first = create_intake(payload, {'id':'consultant'})
        second = create_intake({**payload,'request_id':'another-round-0002'}, {'id':'consultant'})
        with storage.db() as con:
            _dedupe_manual_events(con,'EXISTING')
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM workspace_intakes')['n'],2)
        repeated = create_intake({**payload,'request_id':'another-round-0002'}, {'id':'consultant'})
        self.assertTrue(repeated['replayed'])
        self.assertEqual(repeated['event_id'],first['event_id'])

    def test_a_validated_historical_alias_cannot_recreate_a_merged_dossier(self):
        with storage.db() as con:
            con.execute("INSERT INTO entity_aliases(alias_norm,family_id,alias_display) VALUES('ANCIEN NOM','EXISTING','Ancien nom')")
        with self.assertRaises(IntakeConflict):
            create_intake({**self.payload,'company':'Ancien nom'}, {'id':'consultant'})

    def test_document_review_does_not_reassign_a_manually_selected_homonymous_family(self):
        one=create_intake({**self.payload,'company':'Homonyme','siren':'111111111'}, {'id':'consultant'})
        two=create_intake({**self.payload,'request_id':'homonym-second-0002','company':'Homonyme','siren':'222222222'}, {'id':'consultant'})
        for action in ('validate','update'):
            with self.subTest(action=action):
                cid='CASE_'+action
                with storage.db() as con:
                    con.execute('INSERT INTO cases(id,family_id,company) VALUES(?,?,?)',(cid,two['family_id'],'Homonyme'))
                handler=object.__new__(server.Handler);handler.path=f'/api/cases/{cid}/{action}'
                with patch.object(handler,'body_json',return_value={}), patch.object(handler,'send_json'), patch.object(server,'rebuild_signals'), patch.object(server,'case_detail',return_value={}), patch.object(server,'resolve_admin_geo',return_value={}):
                    handler.do_POST()
                self.assertEqual(storage.row('SELECT family_id FROM cases WHERE id=?',(cid,))['family_id'],two['family_id'])

    def test_import_rejects_a_round_from_another_family_before_storing_a_pdf(self):
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('OTHER','OTHER','Other client')")
            eid=con.execute("INSERT INTO case_events(family_id,source_tier) VALUES('EXISTING','human_edit')").lastrowid
        import json
        handler=object.__new__(server.Handler);handler.path='/api/import'
        fields={'assignments_json':json.dumps({'new.pdf':{'family_id':'OTHER','event_id':eid}})}
        with patch.object(server,'parse_multipart',return_value=(fields,[{'filename':'new.pdf','content':b'%PDF mismatch'}])),patch.object(handler,'send_json') as response,patch.object(server,'_request_actor',return_value={'role':'consultant'}),patch.object(server,'extract_pdf') as extract:
            handler.do_POST()
        self.assertEqual(response.call_args.args[0]['results'][0]['error'],'event_assignment_mismatch')
        self.assertEqual(storage.rows('SELECT * FROM documents'),[])
        extract.assert_not_called()

    def test_import_attaches_an_existing_document_to_an_explicit_round_of_the_same_family(self):
        import hashlib,json
        content=b'%PDF same family'
        with storage.db() as con:
            con.execute("INSERT INTO cases(id,family_id,company) VALUES('CASE','EXISTING','Existing client')")
            did=con.execute("INSERT INTO documents(case_id,filename,sha256) VALUES('CASE','old.pdf',?)",(hashlib.sha256(content).hexdigest(),)).lastrowid
            eid=con.execute("INSERT INTO case_events(family_id,source_tier) VALUES('EXISTING','human_edit')").lastrowid
        handler=object.__new__(server.Handler);handler.path='/api/import'
        fields={'assignments_json':json.dumps({'new.pdf':{'family_id':'EXISTING','event_id':eid}})}
        with patch.object(server,'parse_multipart',return_value=(fields,[{'filename':'new.pdf','content':content}])),patch.object(handler,'send_json') as response,patch.object(server,'_request_actor',return_value={'role':'consultant'}):
            handler.do_POST()
        self.assertTrue(response.call_args.args[0]['results'][0]['duplicate'])
        self.assertEqual(storage.row('SELECT document_id FROM event_documents WHERE event_id=?',(eid,))['document_id'],did)

    def test_import_persists_document_fields_and_declares_inspectors_on_selected_round(self):
        import json
        with storage.db() as con:
            participants=json.dumps({'inspectors':['Inspecteur initial'],'entities':[{'kind':'direction','name':'DIRCOFI'}],'status':'documented','note':'Référence déjà contrôlée'})
            eid=con.execute("INSERT INTO case_events(family_id,event_type,phase,source_tier,participants_json) VALUES('EXISTING','decision','Décision','human_edit',?)",(participants,)).lastrowid
        docs=self.root/'documents';docs.mkdir()
        handler=object.__new__(server.Handler);handler.path='/api/import'
        fields={'assignments_json':json.dumps({'decision.pdf':{
            'family_id':'EXISTING','event_id':eid,'doc_date':'2026-03-04','document_type':'Décision administrative',
            'outcome':'favorable','summary':'Dégrèvement accordé','region':'Grand Est','sie':'SIE Nancy',
            'inspectors':['Alice Inspectrice','Bob Inspecteur']}})}
        pages=[{'page':1,'text':'Document','mode':'native'}]
        with patch.object(server,'parse_multipart',return_value=(fields,[{'filename':'decision.pdf','content':b'%PDF metadata'}])),\
             patch.object(handler,'send_json') as response,\
             patch.object(server,'_request_actor',return_value={'role':'consultant','display_name':'Consultant'}),\
             patch.object(server,'extract_pdf',return_value=(pages,'native','')),\
             patch.object(server,'guess_metadata',return_value={'company':'Nom détecté','document_type':'PDF importé','procedure_type':'dic','phase':'non_qualifie','fiscal_years':''}),\
             patch.object(server,'ROOT',self.root),patch.object(server,'DOCS',docs),patch.object(server,'_start_analysis_job'):
            handler.do_POST()
        result=response.call_args.args[0]['results'][0]
        case=storage.row('SELECT * FROM cases WHERE id=?',(result['case_id'],))
        self.assertEqual((case['doc_date'],case['document_type'],case['outcome'],case['summary']),('2026-03-04','Décision administrative','favorable','Dégrèvement accordé'))
        self.assertEqual((case['region'],case['sie'],case['inspector']),('Grand Est','SIE Nancy','Alice Inspectrice'))
        event=storage.row('SELECT participants_json FROM case_events WHERE id=?',(eid,))
        participants=json.loads(event['participants_json'])
        self.assertEqual(participants['inspectors'],['Inspecteur initial','Alice Inspectrice','Bob Inspecteur'])
        self.assertEqual(participants['status'],'declared')
        self.assertEqual(participants['entities'],[{'kind':'direction','name':'DIRCOFI'}])
        self.assertIn('Référence déjà contrôlée',participants['note'])
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM document_contacts WHERE document_id=?',(result['document_id'],))['n'],2)
        self.assertEqual(storage.row('SELECT COUNT(*) n FROM event_documents WHERE event_id=? AND document_id=?',(eid,result['document_id']))['n'],1)

    def test_import_inspectors_require_a_selected_round(self):
        import json
        handler=object.__new__(server.Handler);handler.path='/api/import'
        fields={'assignments_json':json.dumps({'inspectors.pdf':{'family_id':'EXISTING','inspectors':['Inspecteur 1']}})}
        with patch.object(server,'parse_multipart',return_value=(fields,[{'filename':'inspectors.pdf','content':b'%PDF no round'}])),\
             patch.object(handler,'send_json') as response,\
             patch.object(server,'_request_actor',return_value={'role':'consultant'}),\
             patch.object(server,'extract_pdf') as extract:
            handler.do_POST()
        self.assertEqual(response.call_args.args[0]['results'][0]['error'],'inspectors_require_event')
        extract.assert_not_called()

    def test_consultant_profiles_can_only_be_created_as_consultants_by_managers(self):
        from ipbox.profiles import create_consultant_profile
        with self.assertRaises(PermissionError):
            create_consultant_profile('Nouvelle consultante',{'id':'consultant','role':'consultant'})
        profile=create_consultant_profile('Nouvelle consultante',{'id':'manager','role':'manager'})
        self.assertEqual(profile['role'],'consultant')
        self.assertEqual(storage.row('SELECT role FROM workspace_users WHERE id=?',(profile['id'],))['role'],'consultant')

    def test_manual_assignment_rejects_an_event_outside_the_selected_family(self):
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('OTHER','OTHER','Other client')")
            con.execute("INSERT INTO cases(id,family_id,company) VALUES('CASE','EXISTING','Existing client')")
            did=con.execute("INSERT INTO documents(case_id,filename) VALUES('CASE','source.pdf')").lastrowid
            eid=con.execute("INSERT INTO case_events(family_id,source_tier) VALUES('EXISTING','human_edit')").lastrowid
        handler=object.__new__(server.Handler);handler.path=f'/api/documents/{did}/assign'
        with patch.object(handler,'body_json',return_value={'family_id':'OTHER','event_id':eid}),patch.object(handler,'send_json') as response,patch.object(server,'_request_actor',return_value={'role':'consultant'}):
            handler.do_POST()
        self.assertEqual(response.call_args.args[1],422)
        self.assertEqual(storage.row("SELECT family_id FROM cases WHERE id='CASE'")['family_id'],'EXISTING')

    def test_consultant_can_transfer_a_document_with_explicit_round_detachment(self):
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('OTHER','OTHER','Other client')")
            con.execute("INSERT INTO cases(id,family_id,company,fiscal_years) VALUES('CASE','EXISTING','Existing client','2023')")
            did=con.execute("INSERT INTO documents(case_id,filename) VALUES('CASE','source.pdf')").lastrowid
            eid=con.execute("INSERT INTO case_events(family_id,source_tier) VALUES('EXISTING','human_edit')").lastrowid
            con.execute('INSERT INTO event_documents(event_id,document_id) VALUES(?,?)',(eid,did))
        handler=object.__new__(server.Handler);handler.path=f'/api/documents/{did}/assign'
        with patch.object(handler,'body_json',return_value={'family_id':'OTHER','event_id':'','fiscal_years':'2024'}),patch.object(handler,'send_json') as response,patch.object(server,'_request_actor',return_value={'role':'consultant'}):
            handler.do_POST()
        self.assertTrue(response.call_args.args[0]['ok'])
        self.assertEqual(storage.row("SELECT family_id FROM cases WHERE id='CASE'")['family_id'],'OTHER')
        self.assertEqual(storage.rows('SELECT * FROM event_documents WHERE document_id=?',(did,)),[])
        handler.path=f'/api/documents/{did}/status'
        with patch.object(handler,'send_json') as response:handler.do_GET()
        self.assertEqual(response.call_args.args[0]['fiscal_years'],'2024')


if __name__ == '__main__':
    unittest.main()
