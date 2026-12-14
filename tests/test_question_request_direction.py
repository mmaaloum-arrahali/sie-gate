import unittest

from ipbox.question_intelligence import extract_requests


class RequestDirectionTests(unittest.TestCase):
    def questions(self, text):
        return extract_requests([{'page': 2, 'text': text}], 'cf_start', 'Avis de vérification.pdf')['questions']

    def test_offering_help_is_not_requesting_information(self):
        for text in [
            'Monsieur Serge AKOUN se tient à votre disposition pour vous fournir tous autres renseignements ou précisions.',
            'Je me tiens à votre disposition pour vous fournir tous renseignements qui vous paraîtraient utiles et vous remercie de votre collaboration.',
            'Adhérer à ce mode d’échange présente plusieurs avantages pour vous : disponibilité immédiate des courriers, possibilité de les transmettre à votre conseil.',
            'A ma demande, l’administration pourra m’adresser un lien me permettant d’accéder à la plateforme ESCALE pour y déposer des documents.',
            'Je vous prie d’agréer l’assurance de ma considération distinguée.',
            "Je vous prie d'agr6er l'assurance de ma consid6ration distingu6e.",
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.questions(text), [])

    def test_contact_sentence_does_not_pollute_following_real_request(self):
        questions=self.questions('Je me tiens à votre disposition pour vous fournir tous renseignements utiles. '
                                 'Je vous prie de bien vouloir mettre à ma disposition les fichiers des écritures comptables pour les années vérifiées.')
        self.assertEqual(len(questions),1)
        self.assertNotIn('me tiens',questions[0]['passage'])
        self.assertIn('fichiers des écritures',questions[0]['passage'])

    def test_direct_requests_and_justification_are_kept(self):
        questions=self.questions('Merci de fournir le détail du calcul du ratio Nexus et des dépenses de recherche pour l’article 238.')
        self.assertEqual(len(questions),1)
        self.assertIn('IP_BOX',questions[0]['dispositifs'])


if __name__ == '__main__':
    unittest.main()
