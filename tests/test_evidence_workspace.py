import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ipbox import storage


class EvidenceWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = patch.object(storage, 'DB_PATH', Path(self.tmp.name) / 'test.db')
        self.patch.start()
        storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('TF','TF1','TF1 exemple')")
            con.execute("INSERT INTO source_records(source_name,source_key,family_id,company,procedure_type,status,stage_code,device,is_current) VALUES('test','test1','TF','TF1 exemple','rescrit','RESCRIT','rescrit_instruction','IP BOX',1)")
            con.execute("INSERT INTO cases(id,family_id,company,validated,outcome,fiscal_years,learning_region,service_city,sie,procedure_type,source_quality) VALUES('C','TF','TF1 exemple',1,'defavorable','2023','Île-de-France','Paris','SIE Paris','reclamation_contentieuse','decision_admin')")
            con.execute("INSERT INTO documents(id,case_id,filename,page_count) VALUES(1,'C','Décision.pdf',2)")
            con.execute("INSERT INTO document_pages(document_id,page_no,text,extraction_mode) VALUES(1,1,'Le calcul du ratio NEXUS est contesté dans cette décision administrative. Les dépenses éligibles sont examinées.','native')")
            con.execute("INSERT INTO motif_observations(case_id,category,submotive,importance,fact,pages,human_status) VALUES('C','NEXUS','Dépenses','Principal','Ratio contesté','1','confirmed')")
            con.execute("INSERT INTO motif_observations(case_id,category,submotive,importance,fact,pages,human_status) VALUES('C','Revenus','Ventilation','Subsidiaire','Revenus contestés','2','confirmed')")
            con.execute("INSERT INTO case_events(id,family_id,event_type,stage_code,procedure_path,fiscal_years,summary) VALUES(1,'TF','rpc_filed','rpc_filed','rpc','2023','Dépôt explicite')")

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_rescrit_is_present_in_the_worklist_even_without_a_documented_year(self):
        from ipbox.analytics import family_worklist
        self.assertIn('Rescrit', family_worklist()[0]['process_lanes'])

    def test_matrix_keeps_all_documented_axes_and_source_references(self):
        from ipbox.sie_gate_core import learning_matrix
        cells = learning_matrix(include_tracking=False)['cells']
        self.assertEqual({c['axis'] for c in cells}, {'Technique','Financier'})
        self.assertTrue(all(c['documented_count'] == 1 for c in cells))
        self.assertTrue(all(c['documented'][0]['motifs'][0]['document_ids'] == [1] for c in cells))

    def test_city_learning_uses_the_validated_location(self):
        from ipbox.learning_insights import learning_insights
        hit = learning_insights(scope_type='city',scope_value='paris',procedure='RPC')
        self.assertEqual(hit['summary']['adverse_documented_families'],1)
        self.assertEqual(learning_insights(scope_type='city',scope_value='Lyon')['summary']['adverse_documented_families'],0)
        with storage.db() as con:
            con.execute("INSERT INTO knowledge_cards(scope_type,scope_value,title,observation,recommendation,source_case_ids,validated) VALUES('city','Paris','Retour Paris','Constat approuvé','Préparer la pièce','C',1)")
        self.assertEqual(len(learning_insights(scope_type='city',scope_value='Paris')['manager_validated_cards']),1)
        self.assertEqual(len(learning_insights(scope_type='city',scope_value='Paris',procedure='CF')['manager_validated_cards']),0)

    def test_search_returns_literal_passages_and_respects_the_chosen_scope(self):
        from ipbox.document_research import search_documents
        result = search_documents('nexus dépenses', family_ids=['TF'])
        self.assertEqual(result['total_matches'],1)
        self.assertIn('NEXUS',result['items'][0]['excerpt'])
        self.assertEqual(result['items'][0]['page_no'],1)
        self.assertEqual(search_documents('nexus',family_ids=[])['items'],[])
        self.assertEqual(search_documents('absent',family_ids=['TF'])['total_matches'],0)

    def test_assignments_are_explicit_scoped_and_do_not_change_the_inspector(self):
        from ipbox.consultant_assignments import save_assignment, assignments_for, effective_assignment
        actor={'id':'consultant','display_name':'Consultant'}
        save_assignment('TF',{'scope_type':'family','scope_key':'','consultant_name':'Alice'},actor)
        save_assignment('TF',{'scope_type':'event','scope_key':'1','consultant_name':'Bob'},actor)
        assignments=assignments_for('TF')
        self.assertEqual(effective_assignment(assignments,event_id=1)['consultant_name'],'Bob')
        self.assertEqual(effective_assignment(assignments,event_id=999)['consultant_name'],'Alice')
        self.assertEqual(storage.row("SELECT inspector FROM cases WHERE id='C'")['inspector'],None)
        with self.assertRaises(ValueError):save_assignment('TF',{'scope_type':'event','scope_key':'999','consultant_name':'X'},actor)

    def test_search_excerpt_uses_original_offsets_after_large_whitespace(self):
        from ipbox.document_research import search_documents
        with storage.db() as con:
            con.execute('INSERT INTO document_pages(document_id,page_no,text,extraction_mode) VALUES(1,2,?,?)',('En-tête\n'+' '*1400+'Originalité analysée sur les pièces.','ocr'))
        found=search_documents('originalité',family_ids=['TF'])
        self.assertEqual(found['total_matches'],1)
        self.assertIn('Originalité',found['items'][0]['excerpt'])

    def test_matrix_does_not_include_cf_tracking_in_rpc_filter(self):
        from ipbox.sie_gate_core import learning_matrix
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('CF','CF','Contrôle seul')")
            con.execute("INSERT INTO source_records(source_name,source_key,family_id,company,fiscal_years,status,procedure_type,issue_outcome,problematic,learning_region,device,is_current) VALUES('test','cf1','CF','Contrôle seul','2023','REDRESSE','controle_fiscal','defavorable','Calcul revenus contesté','Bretagne','IP BOX',1)")
        result=learning_matrix(procedure='RPC')
        self.assertFalse(any(v['family_id']=='CF' for c in result['cells'] for v in c['tracking_only']))

    def test_merge_preserves_assignments_and_blocks_conflicting_responsibles(self):
        from ipbox.consultant_assignments import save_assignment,assignments_for
        from ipbox.family_governance import merge_families
        actor={'id':'manager','role':'manager'}
        with storage.db() as con:con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('DEST','DEST','Destination')")
        save_assignment('TF',{'scope_type':'family','scope_key':'','consultant_name':'Alice'},actor)
        merge_families('TF','DEST',actor,'Fusion de recette explicite')
        self.assertEqual(assignments_for('DEST')[0]['consultant_name'],'Alice')
        with storage.db() as con:con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('OTHER','OTHER','Autre')")
        save_assignment('OTHER',{'scope_type':'family','scope_key':'','consultant_name':'Bob'},actor)
        with self.assertRaises(ValueError):merge_families('OTHER','DEST',actor,'Fusion à arbitrer')
        self.assertIsNotNone(storage.row("SELECT id FROM case_families WHERE id='OTHER'"))

    def test_merge_rekeys_responsibility_when_identical_milestones_are_collapsed(self):
        from ipbox.consultant_assignments import save_assignment,assignments_for
        from ipbox.family_governance import merge_families
        actor={'id':'manager','role':'manager'}
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('DEST','DEST','Destination')")
            con.execute("INSERT INTO case_events(id,family_id,event_type,stage_code,procedure_path,fiscal_years,summary) VALUES(2,'DEST','rpc_filed','rpc_filed','rpc','2023','Dépôt explicite')")
        save_assignment('TF',{'scope_type':'event','scope_key':'1','consultant_name':'Alice'},actor)
        save_assignment('DEST',{'scope_type':'event','scope_key':'2','consultant_name':'Alice'},actor)
        merge_families('TF','DEST',actor,'Fusion des doublons de recette')
        assignments=assignments_for('DEST')
        self.assertEqual(len(assignments),1)
        self.assertEqual(assignments[0]['scope_key'],'1')
        self.assertEqual(assignments[0]['consultant_name'],'Alice')
