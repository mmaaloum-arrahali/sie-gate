"""Non-régression du moteur SIE Gate sur la copie locale des données."""
import unittest
import tempfile, shutil
from pathlib import Path
from unittest.mock import patch
import zipfile
from ipbox import storage
from ipbox import sie_gate_core as sg
from ipbox.sie_gate_export import build_xlsx

class TestSieGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.copy=Path(cls.tmp.name)/'ipbox.db'
        shutil.copyfile(storage.DB_PATH,cls.copy)
        cls.patch=patch.object(storage,'DB_PATH',cls.copy)
        cls.patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop();cls.tmp.cleanup()

    def test_scope_is_composite(self):
        d=sg.overview(limit=3000)
        keys=[(x['family_id'],x['fiscal_year'],x['device']) for x in d['records']]
        self.assertEqual(len(keys),len(set(keys)))
        self.assertEqual(len(keys),d['summary']['couples'])
        self.assertEqual(d['summary']['couples'],sum(d['summary'][k] for k in ('accepte','refuse_redresse','en_cours','a_qualifier')))

    def test_acceptances_not_lumped_with_instructions(self):
        data=sg.overview(limit=3000)['records']
        delta={(x['fiscal_year'],x['device']):x['decision'] for x in data if x['company']=='DELTA MU'}
        self.assertEqual(delta.get(('2019','IP BOX')),'accepte')
        self.assertEqual(delta.get(('2020','IP BOX')),'accepte')
        wee={x['fiscal_year']:x['decision'] for x in data if x['company']=='WEEZEVENT'}
        self.assertEqual(wee.get('2019'),'accepte')
        self.assertEqual(wee.get('2021'),'en_cours')

    def test_year_parser_never_converts_dates_to_fiscal_years(self):
        self.assertEqual(sg._fy('2019 & 2020'),['2019','2020'])
        self.assertEqual(sg._fy('Décalé 2022 2023'),['2022','2023'])
        self.assertEqual(sg._fy('Courrier daté du 10/03/2025 concernant 2021'),[])

    def test_ta_assumption_not_documentary_proof(self):
        d=sg.overview(limit=3000)['records']
        xs=[x for x in d if x['decision_basis']=='inference_recours_ta_a_confirmer']
        self.assertTrue(xs)
        self.assertTrue(all(x['needs_review'] and x['litigation_history'] and x['decision']=='refuse_redresse' for x in xs))

    def test_manual_decision_retains_original_records(self):
        data=sg.overview(limit=3000)['records'];x=next(r for r in data if r['company']=='DELTA MU' and r['fiscal_year']=='2021')
        with storage.db() as con:
            n=con.execute('SELECT COUNT(*) FROM source_records WHERE family_id=?',(x['family_id'],)).fetchone()[0]
        saved=sg.save_decision({'family_id':x['family_id'],'fiscal_year':'2021','device':x['device'],
                 'decision':'a_qualifier','note':'Nouveau courrier à analyser','evidence':'Note test'},'Utilisateur test')
        self.assertEqual(saved['decision'],'a_qualifier')
        self.assertTrue(saved['manual'])
        with storage.db() as con:
            self.assertEqual(n,con.execute('SELECT COUNT(*) FROM source_records WHERE family_id=?',(x['family_id'],)).fetchone()[0])

    def test_refuse_blank_note(self):
        data=sg.overview(limit=3000)['records'];x=data[0]
        with self.assertRaises(ValueError):sg.save_decision({'family_id':x['family_id'],'fiscal_year':x['fiscal_year'],
                 'device':x['device'],'decision':'accepte','note':''})

    def test_step_create_edit_delete_and_source_protection(self):
        x=sg.overview(limit=3000)['records'][0]
        payload={'family_id':x['family_id'],'fiscal_year':x['fiscal_year'],'device':x['device'],
               'procedure_type':'DIC','label':'Premier round de justificatifs','axis':'Technique','state':'ouverte',
               'question':'Travaux de recherche documentés','round_number':1}
        saved=sg.save_step(payload,'Testeur')
        self.assertEqual(saved['axis'],'Technique')
        update=sg.save_step({**payload,'id':saved['id'],'label':'Round rectifié','axis':'Financier'},'Testeur')
        self.assertEqual(update['label'],'Round rectifié')
        self.assertEqual(update['axis'],'Financier')
        self.assertTrue(sg.delete_step(saved['id'])['ok'])
        self.assertFalse(any(s['id']==saved['id'] for s in sg.steps_for(x['family_id'],x['fiscal_year'])))

    def test_round_scope_and_multiple_questions(self):
        x=sg.overview(limit=3000)['records'][0]
        scope=dict(family_id=x['family_id'], fiscal_year='2099', device=x['device'])
        payload=dict(**scope, procedure_type='DIC', label='Justificatifs')
        first=sg.save_step(payload)
        same=sg.save_step(dict(payload, round_number=1, label='Précision'))
        second=sg.save_step(payload)
        audit=sg.save_step(dict(payload, procedure_type='CF'))
        self.assertEqual([s['round_number'] for s in (first,same,second,audit)], [1,1,2,1])
        self.assertEqual(sg.save_step(dict(payload,id=second['id']))['round_number'],2)
        record=sg.overview(family_id=x['family_id'],year='2099',device=x['device'])['records'][0]
        self.assertEqual(record['rounds'],3)

    def test_dic_conflicting_context_requires_review(self):
        from ipbox.journey_engine import _attach_dic_origins
        rpc=dict(type='RPC',id='r',label='Réclamation')
        cf=dict(type='CF',id='c',label='Contrôle')
        dic=dict(id=7,type='DIC',events=[{'phase':'RPC-DIC','summary':'DIC du contrôle fiscal'}])
        _attach_dic_origins([rpc,cf,dic])
        self.assertIn('relationship_review',dic)
        self.assertNotIn('origin_process_id',dic)
        dic=dict(id=7,type='DIC',events=[{'phase':'DIC sur réclamation'}])
        _attach_dic_origins([rpc,cf,dic])
        self.assertEqual(dic['origin_process_id'],'r')

    def test_multiple_participants_are_scoped_to_their_year_and_procedure(self):
        x=sg.overview(limit=3000)['records'][0]
        inspector=sg.save_process_participant({
            'family_id':x['family_id'],'fiscal_year':x['fiscal_year'],'device':x['device'],
            'procedure_type':'CF','role':'inspecteur','name':'Mme Dupont'
        },'Testeur')
        direction=sg.save_process_participant({
            'family_id':x['family_id'],'fiscal_year':x['fiscal_year'],'device':x['device'],
            'procedure_type':'CF','role':'direction','name':'DIRCOFI Est'
        },'Testeur')
        same_scope=sg.process_participants_for(x['family_id'],x['fiscal_year'],'CF')
        self.assertEqual([p['name'] for p in same_scope],['Mme Dupont','DIRCOFI Est'])
        self.assertEqual(sg.process_participants_for(x['family_id'],x['fiscal_year'],'DIC'),[])
        self.assertTrue(sg.delete_process_participant(inspector['id'])['ok'])
        self.assertEqual([p['name'] for p in sg.process_participants_for(x['family_id'],x['fiscal_year'],'CF')],['DIRCOFI Est'])

    def test_source_references_not_cross_family(self):
        a,b=sg.overview(limit=3000)['records'][:2]
        other=next((x for x in sg.overview(limit=3000)['records'] if x['family_id']!=a['family_id'] and x['source_rows']),None)
        if not other:return
        with self.assertRaises(ValueError):sg.save_step({'family_id':a['family_id'],'fiscal_year':a['fiscal_year'],
                 'device':a['device'],'procedure_type':'CF','label':'Référence étrangère',
                 'source_record_id':other['source_rows'][0]['id']})

    def test_document_references_not_cross_family(self):
        families=sg.overview(limit=3000)['records']
        if not families:return
        x=families[0]
        other=storage.row("SELECT d.id FROM documents d JOIN cases c ON c.id=d.case_id WHERE c.family_id<>? ORDER BY d.id LIMIT 1",(x['family_id'],))
        if not other:return
        with self.assertRaises(ValueError):
            sg.save_step({'family_id':x['family_id'],'fiscal_year':x['fiscal_year'],
                 'device':x['device'],'procedure_type':'CF','label':'Pièce étrangère',
                 'document_id':other['id']})

    def test_no_gibberish_issue(self):
        self.assertEqual(sg._valid_issue('AZERTYUIOP¨£'),'')
        self.assertEqual(sg._valid_issue('TEST TEST'),'')
        self.assertIn('Nexus',sg._valid_issue('Rejet pour Nexus'))

    def test_learning_proofs_not_mixed(self):
        d=sg.learning_matrix()
        self.assertGreater(len(d['cells']),2)
        for c in d['cells']:
            self.assertEqual(c['total'],len({r['family_id'] for r in c['documented']}|{r['family_id'] for r in c['tracking_only']}))
            self.assertTrue(all('suivi' not in x.get('basis','').lower() for x in c['documented']))
            self.assertTrue(all('suivi' in x.get('basis','').lower() for x in c['tracking_only']))

    def test_xlsx_opens_and_contains_provenance(self):
        data=build_xlsx();self.assertTrue(data.startswith(b'PK'))
        with zipfile.ZipFile(__import__('io').BytesIO(data)) as z:
            self.assertIn('xl/styles.xml',z.namelist())
            self.assertIn(b'Motifs document',z.read('xl/workbook.xml'))

    def test_exports_no_raw_comments_in_main_view(self):
        c=sg.export_csv();h=sg.export_html()
        self.assertIn('Fichier source',c)
        self.assertIn('exercice',h.lower())
        self.assertNotIn('source_comment_facts',h)

if __name__=='__main__':unittest.main()
