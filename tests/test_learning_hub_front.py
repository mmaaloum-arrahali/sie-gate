"""Contrats de navigation du hub et de la matrice ; pas d'accès navigateur obligatoire."""
import unittest
from html.parser import HTMLParser
from pathlib import Path
from ipbox.procedure_truth import family_year_matrix
from ipbox.journey_engine import build_family_journeys
from ipbox.storage import rows

ROOT=Path(__file__).resolve().parents[1]

class FrontLearningHubTests(unittest.TestCase):
    def test_learning_is_accessed_from_rpc_under_two_primary_modules(self):
        html=(ROOT/'frontend/index.template.html').read_text(encoding='utf-8')
        class Navigation(HTMLParser):
            def __init__(self):
                super().__init__(); self.entries=[]
            def handle_starttag(self,tag,attrs):
                values=dict(attrs)
                if tag=='button' and values.get('data-view'):
                    self.entries.append(values['data-view'])
        navigation=Navigation();navigation.feed(html)
        self.assertEqual(navigation.entries,['home','bi'])
        missions=(ROOT/'frontend/js/workspace_missions.js').read_text(encoding='utf-8')
        self.assertIn("view:'learning',primary:true",missions)
        self.assertIn("learning:'#/home/rpc'",missions)
        self.assertIn('data-ih-action="classic"',missions)

    def test_modern_view_keeps_legacy_route_and_source_links(self):
        js=(ROOT/'frontend/js/learning_hub.js').read_text(encoding='utf-8')
        self.assertIn("const legacyLearning=window.renderLearning",js)
        self.assertIn("'/api/learning/insights?",js)
        self.assertIn('data-ih-action="classic"',js)
        self.assertIn('data-ih-action="modern"',js)
        self.assertIn('data-action="open-family-tab"',js)
        self.assertIn('data-action="edit-motif"',js)
        self.assertIn('role="tablist"',js)

    def test_procedure_matrix_has_no_family_wide_inheritance(self):
        js=(ROOT/'frontend/js/annual_matrix.js').read_text(encoding='utf-8')
        self.assertIn("'/api/procedures/annual?family_id='",js)
        self.assertIn('years[year]',js)
        self.assertIn("x.type===type",js)
        self.assertIn('status===\'confirmed\'',js)
        self.assertNotIn('process_lanes',js)
        self.assertNotIn('current_stage',js)

    def test_felix_matrix_still_disambiguates_years(self):
        fid='FAM_D6CF3518C8A6'
        cases=rows('SELECT id,validated,procedure_type,fiscal_years FROM cases WHERE family_id=? AND validated=1',(fid,))
        matrix=family_year_matrix(fid,journey=build_family_journeys(fid),validated_cases=cases)
        self.assertFalse(any(x['type']=='CF' for x in matrix['2021']))
        self.assertFalse(any(x['type']=='CF' for x in matrix['2022']))
        self.assertTrue(any(x['type']=='CF' for x in matrix['2023']))

    def test_review_protection_and_escape(self):
        js=(ROOT/'frontend/js/learning_hub.js').read_text(encoding='utf-8')
        self.assertIn('const E=x=>esc(',js)
        self.assertIn("scope_type:type",js)
        self.assertIn("role:L.actorRole",js)
        self.assertIn('manager_validated_cards',js)
        self.assertIn('learning_candidates',js)
        self.assertIn("candidate_type:'human_revision'",js)
        self.assertNotIn('/approve',js)

    def test_annual_api_preserves_document_attestation(self):
        code=(ROOT/'ipbox/server.py').read_text(encoding='utf-8')
        self.assertIn('validated_cases=verified_cases',code)
        self.assertIn('WHERE family_id=? AND validated=1',code)

if __name__=='__main__':unittest.main()
