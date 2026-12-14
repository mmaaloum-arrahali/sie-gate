from playwright.sync_api import sync_playwright
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[1]
out={}
with sync_playwright() as p:
 
 try: b=p.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 except Exception:
  b=p.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-dev-shm-usage'])
 page=b.new_page()
 page.set_content('''<!doctype html><html><body><div id="dataReliabilityBanner" hidden><strong>Données partielles</strong><p data-reliability-description></p><button data-reliability-retry>Réessayer</button><button data-reliability-close>×</button></div><div id="content"></div><aside class="sidebar"><button class="nav">Navigation</button></aside></body></html>''')
 page.add_script_tag(content=(ROOT/'frontend/js/front_foundation.js').read_text())
 page.add_script_tag(content=(ROOT/'frontend/js/api.js').read_text())
 page.evaluate('''() => { window.fetch = async () => ({ok:true,status:200,json:async()=>{throw Error('invalid json')}}); }''')
 page.evaluate('''async () => { try{await API.call('/api/data-quality',{retries:0,cacheTtl:0})}catch(e){window._error=e.message} }''')
 out['api_rejects_malformed_json']='JSON invalide' in page.evaluate('window._error')
 out['banner_visible']=page.locator('#dataReliabilityBanner').is_visible()
 out['banner_mentions_partial']='données' in page.locator('#dataReliabilityBanner').inner_text().lower() or 'chargement' in page.locator('#dataReliabilityBanner').inner_text().lower()
 page.locator('#content').evaluate('''e => e.innerHTML = `<table><tr data-action="open-family" data-id="F01"><td><b>Dossier test</b></td></tr></table><div class="consultantTabs"><button data-tab="overview" class="active">Synthèse</button><button data-tab="case">Dossier</button></div><section class="consultantTabPane active" data-pane="overview">Un</section><section class="consultantTabPane" data-pane="case">Deux</section>`''')
 page.wait_for_timeout(180)
 out['row_focusable']=page.locator('tr[data-id=F01]').get_attribute('tabindex')=='0'
 out['tabs_aria']=page.locator('[role=tab]').count()==2
 out['inactive_tab_hidden']=page.locator('[data-pane=case]').get_attribute('hidden') is not None
 # simple click action to verify Enter routing
 page.evaluate('''() => document.addEventListener('click',e=>{const p=e.target.closest('tr[data-action]');if(p)window._opened=p.dataset.id})''')
 page.locator('tr[data-id=F01]').focus();page.keyboard.press('Enter')
 out['keyboard_opens_row']=page.evaluate('window._opened')=='F01'
 page.evaluate('''() => {window._jobChecks=0; IPBoxFront.startJobPolling(async()=>{window._jobChecks++;return {active:0}})}''')
 page.wait_for_timeout(900)
 first=page.evaluate('window._jobChecks')
 page.wait_for_timeout(500)
 out['no_idle_polling']=first==1 and page.evaluate('window._jobChecks')==1
 page.evaluate('''() => window.dispatchEvent(new CustomEvent('ipbox:data-change',{detail:{path:'/api/import',method:'POST'}}))''')
 page.wait_for_timeout(700)
 out['job_poll_resumes_on_change']=page.evaluate('window._jobChecks')==2
 b.close()
print(json.dumps(out,ensure_ascii=False,indent=2));assert all(out.values()),out
