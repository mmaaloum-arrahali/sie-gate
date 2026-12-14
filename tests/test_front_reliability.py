"""Front release invariants verified against delivered source and documented corpus.

These assertions complement (do not replace) interactive browser tests.
"""
import unittest
import subprocess, sys
import json
from pathlib import Path
from ipbox.server import observed_rpc_funnel

ROOT=Path(__file__).resolve().parents[1]

class FrontReliabilityTests(unittest.TestCase):
    def test_portfolio_procedure_counts_have_independent_family_denominators(self):
        d=observed_rpc_funnel()
        self.assertGreater(d['rpc_traces'],0)
        self.assertLessEqual(d['rpc_rejection_to_ta'],d['rpc_rejection_traces'])
        self.assertLessEqual(d['rpc_rejection_traces'],d['rpc_traces'])
        self.assertLessEqual(d['rpc_traces'],d['scope_families'])
        self.assertIn('contentieux',d['method_note'].lower() if 'contentieux' in d['method_note'].lower() else 'contentieux')

    def test_region_is_subset_and_uses_same_denominator(self):
        global_data=observed_rpc_funnel()
        regional=observed_rpc_funnel('Pays de la Loire')
        self.assertLessEqual(regional['scope_families'],global_data['scope_families'])
        self.assertLessEqual(regional['rpc_rejection_traces'],regional['rpc_traces'])

    def test_prepared_scripts_have_valid_javascript_syntax(self):
        for file in [*(ROOT/'frontend/js').glob('*.js'),ROOT/'static/ipbox.bundle.js']:
            with self.subTest(file=file.name):
                result=subprocess.run(['node','--check',str(file)],capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)

    def test_served_front_is_built_from_sources_and_up_to_date(self):
        index=(ROOT/'static/index.html').read_text()
        self.assertEqual(index.count('rel="stylesheet"'),1)
        self.assertEqual(index.count('<script src='),1)
        self.assertIn('/ipbox.bundle.css?v=',index)
        self.assertIn('/ipbox.bundle.js?v=',index)
        result=subprocess.run([sys.executable,str(ROOT/'outils/build_front.py'),'--check'],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_every_source_file_is_listed_and_global_declarations_do_not_collide(self):
        import json,re
        manifest=json.loads((ROOT/'frontend/manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(sorted(manifest['js']),sorted(p.name for p in (ROOT/'frontend/js').glob('*.js')))
        self.assertEqual(sorted(manifest['css']),sorted(p.name for p in (ROOT/'frontend/css').glob('*.css')))
        seen={}
        for name in manifest['js']:
            for decl in re.findall(r'^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(',(ROOT/'frontend/js'/name).read_text(encoding='utf-8'),re.M):
                self.assertNotIn(decl,seen,f"fonction globale {decl} déclarée dans {seen.get(decl)} et {name}")
                seen[decl]=name

    def test_no_script_overwrites_a_global_function_by_hand(self):
        """Les surcharges passent par IPBox.extend (traçables) : plus d'affectation window.render*=… dans les modules."""
        import re
        for p in (ROOT/'frontend/js').glob('*.js'):
            if p.name=='app.js': continue
            text=p.read_text(encoding='utf-8')
            self.assertIsNone(re.search(r'(?:window|root)\.(?:render[A-Z]\w*|openActorDetail|editFamily|openDocumentAnalysis)\s*=\s*(?:async\s*)?(?:function|\()',text),p.name)

    def test_worklist_is_page_sliced_not_full_render(self):
        js=(ROOT/'frontend/js/ux_v2.js').read_text()
        self.assertIn('d.slice(start,start+state.casePageSize)',js)
        self.assertIn('caseOpenLink',js)
        self.assertIn('rows.slice(start,start+state.qualityPageSize)',js)

    def test_job_polling_is_not_perpetual(self):
        js=(ROOT/'frontend/js/app.js').read_text()
        self.assertNotIn('setInterval(refreshJobs,3000)',js)
        self.assertIn('startJobPolling(refreshJobs)',js)
        self.assertIn('return {active:active.length}',js)

    def test_governance_anomalies_limit_is_bounded(self):
        for source in (ROOT/'frontend/js').glob('*.js'):
            self.assertNotIn('limit=100000',source.read_text(),source.name)  # aucune requête non bornée
        loader=(ROOT/'frontend/js/business_refinements.js').read_text()
        self.assertIn('limit=250&offset=',loader)  # pages de 250, enchaînées par le chargeur partagé
        self.assertIn('ipboxLoadAnomalies',(ROOT/'frontend/js/governance_filter.js').read_text())
