import unittest
from ipbox.admin_units import normalize_sie,same_sie
from ipbox.question_intelligence import extract_requests,question_signature


class QuestionAndSIEPolicyTests(unittest.TestCase):
    def test_sie_variants_unified(self):
        variants=[
            'SIE Service Des Impots Des Entreprises Sie Angers',
            'Service des impôts des entreprises Angers',
            'SIE Angers',
            'sie  angers',
        ]
        self.assertEqual({normalize_sie(x) for x in variants},{'SIE Angers'})
        self.assertTrue(same_sie(variants[0],variants[2]))
        self.assertEqual(normalize_sie('DIRCOFI Est'),'')

    def test_dic_explicit_finance_technical_contractual(self):
        text=('Demande d’informations.\n\n'
              'Veuillez nous communiquer les choix de conception et les développements techniques spécifiques à votre logiciel original IP BOX.\n\n'
              'Merci de fournir les contrats de concession, les factures et le calcul des revenus et du ratio Nexus pour l’article 238.\n\n'
              'Veuillez communiquer les descriptifs R&D retenus pour le CIR et les temps passés sur les travaux de recherche.')
        d=extract_requests([{'page':2,'text':text}], 'dic_request','Demande de renseignements.pdf')
        self.assertEqual(len(d['questions']),3)
        self.assertIn('Technique · originalité',d['questions'][0]['themes'])
        self.assertIn('Juridique / contractuel',d['questions'][1]['themes'])
        self.assertIn('Finance · revenus / ventilation',d['questions'][1]['themes'])
        self.assertIn('CIR',d['questions'][2]['dispositifs'])
        self.assertNotIn('CIR',d['questions'][1]['dispositifs'])

    def test_generic_accounting_request_not_ipbox(self):
        t=('Avis de vérification de comptabilité.\n\n'
           'Je vous prie de bien vouloir mettre à ma disposition les fichiers des écritures comptables pour les années vérifiées.\n\n'
           'Le régime IP BOX, le CIR et la TVA sont cités à titre de contexte dans la suite du courrier.')
        d=extract_requests([{'page':1,'text':t}], 'Avis de vérification de comptabilité', 'Avis de passage.pdf')
        self.assertTrue(d['applicable'])
        self.assertEqual(d['questions'][0]['dispositifs'],['PÉRIMÈTRE NON PRÉCISÉ'])

    def test_litigation_quotation_not_question(self):
        t='Le tribunal examine une proposition de rectification et cite un exemple de demande de renseignements du service.'
        d=extract_requests([{'page':1,'text':t}],'ta_memoir','Memoire.pdf')
        self.assertFalse(d['applicable'])

    def test_question_signature_stable(self):
        self.assertEqual(question_signature(5,2,'Tech','IP_BOX','passage'),question_signature(5,2,'Tech','IP_BOX','passage'))
        self.assertNotEqual(question_signature(5,2,'Tech','IP_BOX','passage'),question_signature(5,3,'Tech','IP_BOX','passage'))


if __name__=='__main__':unittest.main()
