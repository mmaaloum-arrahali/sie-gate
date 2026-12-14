"""Règles opposables à l'interface: périmètre BI exact et motifs réellement appliqués."""
import unittest
from ipbox.bi_engine import regional_bi
from ipbox.document_intelligence import extract_rejection_motifs
from ipbox.pdf_engine import propose_evidence


class StrictScopeAndEvidenceTests(unittest.TestCase):
    def test_same_financial_perimeter_all_levels(self):
        reg=regional_bi(region='Nouvelle-Aquitaine')
        for city in reg['filter_options']['cities'][:4]:
            for kwargs in ({'region':'Nouvelle-Aquitaine','city':city},
                           {'region':'Nouvelle-Aquitaine','city':city,'year':'2022'}):
                d=regional_bi(**kwargs)
                self.assertEqual(len(d['families']),d['kpis']['families'])
                self.assertAlmostEqual(sum(x['tracked'] for x in d['families']),d['kpis']['tracked'],places=2)
                self.assertEqual(sum(r['families'] for r in d['regions']),d['kpis']['families'])
                self.assertTrue(all(x['city']==city and x['region']=='Nouvelle-Aquitaine' for x in d['families']))
                self.assertLessEqual(d['kpis']['pdf_families'],d['kpis']['families'])

    def test_annual_finance_never_duplicates_multi_year_case(self):
        d=regional_bi()
        by_year=sum(x['tracked'] for x in d['finance_by_year'])
        self.assertAlmostEqual(by_year,d['kpis']['tracked'],places=2)
        for r in d['finance_by_year']:
            x=regional_bi(year=r['year'])
            self.assertAlmostEqual(x['kpis']['tracked'],r['tracked'],places=2)

    def test_false_context_not_promoted_into_rejection(self):
        pages=[{'page':1,'text':"""Note d'information.
Le logiciel comporte des travaux de recherche et développement et des dépenses de nexus.
Le contribuable soutient le caractère original du logiciel, sans conclusion du service.
"""}]
        doc={'rejection_motifs':extract_rejection_motifs(pages,'rpc','en_cours')}
        self.assertEqual(propose_evidence(pages,doc),[])

    def test_actual_conclusion_prioritized(self):
        pages=[{'page':1,'text':"""Rappel : article 238, revenus et dépenses de nexus dans le logiciel.
Conclusion
En conséquence, le service rejette les dépenses de recherche et développement éligibles présentées par la société car elle n'établit pas de démarche de R&D. Votre réclamation ne peut recevoir une suite favorable.
"""}]
        proposals=extract_rejection_motifs(pages,'rpc_decision','defavorable')
        self.assertTrue(any(x['category']=='R&D éligible' and x['decision_role']=='principal_candidat' for x in proposals))
        proposed=propose_evidence(pages,{'rejection_motifs':proposals})
        self.assertLessEqual(len(proposed),2)
        self.assertTrue(all(x['page']>0 and len(x['excerpt'])>=25 for x in proposed))

    def test_no_legacy_keyword_fallback_when_analysis_empty(self):
        pages=[{'page':1,'text':"La société souligne l'existence de dépenses de recherche et développement et la valorisation des revenus."}]
        self.assertEqual(propose_evidence(pages,{'rejection_motifs':[]}),[])


if __name__=='__main__':unittest.main()
