"""Contrôles du parcours sans redirection et de la qualité des citations."""
import unittest
from pathlib import Path
from ipbox.document_intelligence import complete_excerpt, extract_decision_zones, extract_rejection_motifs
from ipbox.reference_directory import TA_CITIES, CAA_CITIES, jurisdictions

class IntuitiveWorkflowsTests(unittest.TestCase):
    def test_full_sentence_context(self):
        t='Contexte initial. Le service rejette le montant présenté en raison des calculs insuffisants. Une seconde phrase donne les détails.'
        q=complete_excerpt(t,t.index('montant'),t.index('montant')+len('montant'))
        self.assertEqual(q,'Le service rejette le montant présenté en raison des calculs insuffisants.')
    def test_uncitable_fragment_not_used_as_quote(self):
        q=complete_excerpt('Début sans terminaison ponctuée dans une photographie',6,16)
        self.assertEqual(q,'')
    def test_favorable_decision_never_generates_rejection_motifs(self):
        p=[{'page':1,'text':'La société présente des dépenses en lien avec son actif. La demande est acceptée.'}]
        self.assertEqual(extract_rejection_motifs(p,overall_outcome='favorable'),[])
    def test_national_courts_with_free_input_still_possible(self):
        self.assertEqual(len(TA_CITIES),42)
        self.assertEqual(len(CAA_CITIES),9)
        d=jurisdictions()
        self.assertGreaterEqual(len(d['items']),51)
        self.assertTrue(any(x['value']=='CAA Nantes' for x in d['items']))
    def test_contextual_upload_and_corrective_ui_loaded(self):
        root=Path(__file__).parents[1]
        js=(root/'frontend/js/workflow_ux.js').read_text()
        assert 'window.openContextualUpload' in js
        assert 'assignments_json' in js
        assert 'quality-resolve' in js
        assert 'api/acceptances' in js
if __name__=='__main__':unittest.main()
