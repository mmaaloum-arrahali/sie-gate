"""Vérification locale et isolée des nouveaux composants UI. Aucun navigateur réseau.

Utilise Chromium en mode page vierge avec API simulée par les VRAIES fonctions
Python sur la base locale. Ne modifie ni la base ni les sources métier.
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ipbox.learning_insights import learning_insights
from ipbox.procedure_truth import family_year_matrix
from ipbox.journey_engine import build_family_journeys
from ipbox.storage import rows

BOOTSTRAP="""
window.esc=s=>String(s??'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',"'":'&#39;'}[c]));
window.enc=encodeURIComponent;
window.state={view:'learning',globalFilters:{region:'',sie:'',inspector:''}};
window.toast=msg=>console.log('toast:',msg);
window.IPBoxFront={enhance:()=>{}};
window.API={call:url=>window.mockEndpoint(url)};
window.renderLearning=async()=>{document.querySelector('#content').innerHTML='<div class="section">Analyses historiques conservées</div>';};
window.renderFamilyModal=(f,tab)=>{window.state.view='family';window.state.currentFamily=f.id;
 document.querySelector('#content').innerHTML='<div class="familyWorkspace"><div class="consultantTabPane active" data-pane="case"><div class="sectionHead">Parcours et finance</div></div></div>';};
window.IPBox={extend:(target,impl,{mode='around'}={})=>{let prev=window[target];window[target]=(...args)=>mode==='around'?impl(prev,...args):impl(...args);}};
"""

def api(url):
    u=urlsplit(url);q={k:v[0] for k,v in parse_qs(u.query).items()}
    if u.path=='/api/learning/insights':
        return learning_insights(**{k:q[k] for k in (
            'scope_type','scope_value','fiscal_year','procedure','theme','role','region','sie','inspector','limit') if k in q})
    if u.path=='/api/procedures/annual':
        fid=q['family_id']
        verified=rows('SELECT id,validated,procedure_type,fiscal_years FROM cases WHERE family_id=? AND validated=1',(fid,))
        return {'family_id':fid,'years':family_year_matrix(fid,journey=build_family_journeys(fid),validated_cases=verified)}
    return {}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',default='/mnt/data')
    args=parser.parse_args()
    output=Path(args.output);output.mkdir(parents=True,exist_ok=True)
    template=(ROOT/'frontend/index.template.html').read_text(encoding='utf-8')
    template=template.replace('{{CSS}}','').replace('{{JS}}','')
    with sync_playwright() as pl:
        browser=pl.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        checks=[]
        for width,height in ((1440,900),(390,844)):
            page=browser.new_page(viewport={'width':width,'height':height})
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_function('mockEndpoint',api)
            page.set_content(template)
            page.add_style_tag(content=(ROOT/'frontend/css/styles.css').read_text(encoding='utf-8'))
            page.add_style_tag(content=(ROOT/'frontend/css/learning_hub.css').read_text(encoding='utf-8'))
            page.add_script_tag(content=BOOTSTRAP)
            page.add_script_tag(content=(ROOT/'frontend/js/learning_hub.js').read_text(encoding='utf-8'))
            page.add_script_tag(content=(ROOT/'frontend/js/annual_matrix.js').read_text(encoding='utf-8'))
            page.evaluate('window.renderLearning()')
            page.locator('.ihAreaCard').first.wait_for(timeout=30000)
            assert page.locator('.ihAreaCard').count()==6
            page.screenshot(path=str(output/f'IPBOX_FRONT_APPRENTISSAGES_{width}.png'),full_page=True)
            page.locator('.ihAreaCard').first.click()
            page.wait_for_function("document.querySelector('.ihPath')?.textContent.includes('Nouvelle-Aquitaine')")
            page.locator('[data-ih-action="mode"][data-ih-value="inspectors"]').click()
            n_actors=page.locator('.ihActorRows .ihActorRow').count()
            page.locator('[data-ih-action="mode"][data-ih-value="motifs"]').click()
            page.locator('.ihMotive').first.wait_for(timeout=30000)
            n_motives=page.locator('.ihMotive').count()
            assert n_motives>0
            page.locator('[data-ih-filter="procedure"]').select_option('CF')
            page.wait_for_function("document.querySelector('[data-ih-filter=procedure]').value==='CF' && !document.querySelector('.ihLoading')")
            page.locator('[data-ih-action="clear-filters"]').click()
            page.locator('.ihMotive').first.wait_for(timeout=30000)
            page.locator('.ihLegacy').click()
            page.locator('.ihBackToHub').wait_for(timeout=5000)
            page.locator('[data-ih-action="modern"]').click()
            page.locator('.ihHero').wait_for(timeout=15000)
            if width==1440:
                page.evaluate("window.renderFamilyModal({id:'FAM_D6CF3518C8A6',consolidated_years:[{fiscal_year:'2021'},{fiscal_year:'2022'},{fiscal_year:'2023'}]},'case')")
                page.locator('.ihAnnualMatrix table').wait_for(timeout=30000)
                rows_={r.locator('th').first.inner_text():r for r in page.locator('.ihAnnualMatrix tbody tr').all()}
                assert rows_['2021'].locator('[data-ih-annual-type="CF"]').count()==0, 'CF wrongly displayed 2021'
                assert rows_['2023'].locator('[data-ih-annual-type="CF"]').count()>0, 'CF missing 2023'
                page.locator('[data-ih-annual-year="2023"][data-ih-annual-type="CF"]').click()
                assert '2023' in page.locator('.ihMatrixDetail').inner_text()
                page.screenshot(path=str(output/'IPBOX_FRONT_MATRICE_1440.png'),full_page=True)
            overflow=page.evaluate('document.documentElement.scrollWidth>innerWidth+2')
            checks.append({'width':width,'actors':n_actors,'motifs':n_motives,'horizontal_overflow':overflow,'javascript_errors':errors})
            assert not errors,errors
            if overflow:
                print('OVERFLOW',page.evaluate('''() => ({width:innerWidth, scroll:document.documentElement.scrollWidth, offending:[...document.querySelectorAll('body *')].filter(e=>{let r=e.getBoundingClientRect();return r.right>innerWidth+2}).slice(0,16).map(e=>({class:e.className, tag:e.tagName,right:Math.round(e.getBoundingClientRect().right),width:Math.round(e.getBoundingClientRect().width)}))})'''))
            assert not overflow, 'Horizontal overflow on '+str(width)
            page.close()
        browser.close()
    print(json.dumps(checks,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
