import unittest
from ipbox.digibot_bridge import DIGIBOT_URL,build_prompt,chosen_pages,validate_answer,parse_answer

class DigiBotBridgeTest(unittest.TestCase):
    def setUp(self):
        self.quote='En conclusion, les critères d originalité ne sont pas établis pour cet actif, donc la demande est rejetée.'
        self.pages=[{'page':1,'text':'Le contribuable soutient que ses investissements doivent bénéficier du régime IP BOX. '*4},
                    {'page':2,'text':self.quote+' La décision mentionne aussi de nombreux arguments secondaires.'}]

    def test_source_page_is_in_prompt(self):
        prompt=build_prompt(self.pages,'courrier.pdf')
        self.assertEqual(prompt['pages_preparees'],2)
        self.assertIn('page',prompt['prompt'])
        self.assertIn('collez',prompt['avertissement'])

    def test_valid_citation(self):
        j={'decision':'Rejet','conclusion':'Rejet du dossier','motifs':[{'categorie':'Originalité','motif':'Originalité insuffisante','niveau':'principal','page':2,'citation':self.quote}]}
        r=validate_answer(j,self.pages)
        self.assertEqual(len(r['motifs_retenus_candidats']),1)
        self.assertFalse(r['auto_validation'])

    def test_invalid_quote_rejected(self):
        r=validate_answer({'decision':'Rejet','motifs':[{'categorie':'X','motif':'Hallucination','niveau':'principal','page':2,'citation':'Un motif qui ne figure pas dans cette page de ce document fiscal.'}]},self.pages)
        self.assertFalse(r['motifs_retenus_candidats'])
        self.assertEqual(len(r['propositions_exclues']),1)

    def test_context_not_promoted(self):
        r=validate_answer({'decision':'Rejet','motifs':[{'categorie':'X','motif':'Mention','niveau':'mention','page':2,'citation':self.quote}]},self.pages)
        self.assertFalse(r['motifs_retenus_candidats'])
        self.assertEqual(len(r['mentions_contextuelles']),1)

    def test_favorable_never_becomes_rejection(self):
        r=validate_answer({'decision':'Demande acceptée','motifs':[{'categorie':'X','motif':'Mention','niveau':'principal','page':2,'citation':self.quote}]},self.pages)
        self.assertFalse(r['motifs_retenus_candidats'])

    def test_only_two_motifs(self):
        items=[{'categorie':'R&D','motif':str(i),'niveau':'secondaire','page':2,'citation':self.quote} for i in range(5)]
        r=validate_answer({'decision':'Rejet','motifs':items},self.pages)
        self.assertEqual(len(r['motifs_retenus_candidats']),2)

    def test_json_code_fence(self):
        self.assertEqual(parse_answer('Voici la réponse:\n```json\n{"decision":"Rejet","motifs":[]}\n```')['decision'],'Rejet')

    def test_visual_batches_and_fact_provenance(self):
        import tempfile
        from pathlib import Path
        try:import pymupdf
        except ImportError:self.skipTest('PyMuPDF absent')
        from ipbox.digibot_bridge import visual_batch
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'scan.pdf'
            with pymupdf.open() as doc:
                for i in range(3):doc.new_page().insert_text((30,40),str(i+1))
                doc.save(path)
            batches=[visual_batch(path,n,path.name) for n in (1,3)]
            self.assertEqual([(b['first'],b['last'],len(b['images'])) for b in batches],[(1,2,2),(3,3,1)])
            self.assertTrue(batches[1]['images'][0].startswith('data:image/jpeg;base64,'))
        facts=[dict(page=i,citation=self.quote,observation='Position du service') for i in (1,2,3)]
        result=validate_answer({'faits':facts},self.pages)
        self.assertEqual([f['source_verifiee'] for f in result['faits']],[False,True])

    def test_non_json_refused(self):
        with self.assertRaises(ValueError):parse_answer('Analyse libre sans objet structuré')

if __name__=='__main__':unittest.main()
