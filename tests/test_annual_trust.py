"""Régressions métier : motifs annuels, preuve par exercice, enjeux non ventilés."""
import unittest
from unittest.mock import patch
from ipbox.motif_taxonomy import group_for,summarize
from ipbox.analytics import family_user_detail, consolidated_year_view, _canonical_motif_rows
from ipbox.finance import family_finance

class AnnualTrustTests(unittest.TestCase):
    def test_unscoped_motifs_stay_at_dossier_level(self):
        motifs = [
            {'human_status': 'confirmed', 'submotive': 'Sans exercice', 'fiscal_years': ''},
            {'human_status': 'confirmed', 'submotive': 'Date contextuelle', 'fiscal_years': 'Courrier envoyé en 2022'},
            {'human_status': 'confirmed', 'submotive': 'Motif annuel', 'fiscal_years': '2022'},
        ]
        with patch('ipbox.analytics.rows', return_value=[]):
            annual = consolidated_year_view('TEST_ONLY', {'motifs': motifs},
                                           {'years': [{'fiscal_year': '2021'}, {'fiscal_year': '2022'}]})
        by_year = {row['fiscal_year']: row['validated_motif_details'] for row in annual}
        self.assertEqual(by_year, {'2021': [], '2022': ['Motif annuel']})

    def test_shared_intro_does_not_hide_a_distinct_rejection_ground(self):
        intro=' '.join('word'+str(i) for i in range(20))
        base={'category':'Originalité','submotive':'Documentation','importance':'Principal','human_status':'confirmed'}
        records=[{**base,'id':1,'fact':intro+' missing contract'},{**base,'id':2,'fact':intro+' conflicting authorship'}]
        self.assertEqual(len(_canonical_motif_rows(records)),2)
    def test_all_distinct_documentary_grounds_survive_annual_grouping(self):
        labels=['Documentary ground '+str(i) for i in range(7)]
        workspace={'motifs':[{'submotive':label,'category':'Originalité','fiscal_years':'2022','human_status':'confirmed'} for label in labels]}
        with patch('ipbox.analytics.rows',return_value=[]):
            result=consolidated_year_view('TEST_ONLY',workspace,{'years':[{'fiscal_year':'2022'}]})
        self.assertEqual(result[0]['validated_motif_details'],labels)
    def test_semantic_families(self):
        self.assertEqual(group_for('R&D éligible'),group_for('Nexus / lien dépenses-actif'))
        self.assertEqual(group_for('Écart entre périmètre CIR/CII et dépenses retenues au Nexus'),group_for('R&D éligible'))
        self.assertEqual(group_for('Nature des revenus / concession'),group_for('Ventilation des revenus'))
        self.assertNotEqual(group_for('Preuves techniques et contractuelles insuffisantes'),group_for('R&D éligible'))
    def test_tracking_labels_grouped_without_claiming_proof(self):
        r=summarize(['R&D éligible · Nexus / lien dépenses-actif','Écart entre périmètre CIR/CII et dépenses retenues au Nexus'])
        self.assertEqual(len(r['all_groups']),1)
        self.assertEqual(len(r['details'][r['groups'][0]]),3)
    def test_unallocated_global_amount_not_invented_as_annual(self):
        fid='FAM_13DE385948FD'
        f=family_user_detail(fid)
        rows=consolidated_year_view(fid,f,family_finance(fid))
        pending=[r for r in rows if r.get('amount_warning')]
        self.assertTrue(pending)
        self.assertTrue(all(r['is_amount'] is None for r in pending))
    def test_document_evidence_has_explicit_year_for_multiyear(self):
        fid='FAM_B8BEDD5205BB'
        f=family_user_detail(fid)
        rows=consolidated_year_view(fid,f,family_finance(fid))
        with_docs={r['fiscal_year'] for r in rows if r['evidence']}
        self.assertIn('2021',with_docs)
        self.assertIn('2022',with_docs)
        self.assertNotIn('2020',with_docs)
    def test_user_governance_export_preserved(self):
        f=family_user_detail('FAM_13DE385948FD')
        self.assertEqual(f['manual_region'],'Île-de-France')
        self.assertEqual(f['manual_inspector'],'Céline MAUFFREY')

if __name__=='__main__':unittest.main()
