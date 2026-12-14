const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=__dirname+'/../frontend/js/workspace_overview.js';
const ui=fs.existsSync(path)?require(path):{};
const summary={portfolio:{families:9,active:5,priority:2},finance:{tracked:1200,active:700,secured:400,adverse:300,contested:200,known_families:3,unknown_families:6},documents:{total:4,indexed:3,needs_review:1},learning:{readings:7,topics:[{key:'a',label:'Preuve',families:2,readings:4}]},quality:{open_alerts:2}};
test('offers every module and restricts global validation to managers and admins',()=>{
 assert.equal(typeof ui.html,'function');
 for(const role of ['consultant','manager','admin']){
  const html=ui.html({summary,role});
  for(const nav of ['portfolio','finance','sectors','dataroom','control','rpc','sie','lessons','digibot'])assert.ok(html.includes(`data-dashboard-nav="${nav}"`),nav);
  assert.equal((html.match(/class="overviewModule /g)||[]).length,role==='consultant'?8:9);
  assert.equal(html.includes('data-dashboard-nav="quality"'),role!=='consultant');
  assert.equal(html.includes('data-dashboard-nav="validation"'),role!=='consultant');
  assert.equal((ui.moduleCards(role).match(/data-dashboard-nav="dataroom"/g)||[]).length,1);
 }
 assert.ok(!ui.html({role:'ADMIN<script>'}).includes('data-dashboard-nav="quality"'));
});
test('uses canonical portfolio stats and tracked finance without adding overlapping values',()=>{
 const html=ui.html({summary,stats:{total:42,active:6,priority:3,missing:2}});
 assert.match(html,/>42<\/strong>/);
 assert.match(html,/1[\s\u202f\u00a0]200/);
 assert.doesNotMatch(html,/2[\s\u202f\u00a0]800/);
 assert.match(html,/6 dossiers sans montant/);
 assert.equal(ui.formatCount(0),'0');
 assert.equal(ui.formatCount(null),'Indisponible');
 assert.equal(ui.formatMoney(null),'Indisponible');
 assert.match(ui.formatMoney(0),/^0/);
 const unknown=ui.html({summary:{finance:{tracked:0,known_families:0,unknown_families:3}}});
 assert.doesNotMatch(unknown,/>0\s*€/);
});
test('keeps modules usable for loading, errors, absent summaries and empty portfolios',()=>{
 for(const props of [{loading:true},{error:true},{summary:null},{families:[],stats:{total:0,active:0,priority:0,missing:0}}]){
  const html=ui.html(props);
  assert.match(html,/data-dashboard-nav="portfolio"/);
  assert.match(html,/data-dashboard-search/);
  assert.doesNotMatch(html,/NaN|undefined|>null</);
 }
 assert.match(ui.html({loading:true}),/Chargement…/);
 assert.match(ui.html({error:true}),/Indisponible/);
 assert.match(ui.html({stats:{total:0}}),/>0<\/strong>/);
 assert.match(ui.html({summary:{finance:{tracked:null}}}),/Indisponible/);
});
test('escapes priority identities, limits priority and topic shortcuts, and trusts only resume HTML',()=>{
 const priority={family_id:'a" onclick="bad',company:'<script>bad</script>',label:'<b>Action</b>',tab:'evil'};
 const html=ui.html({summary:{learning:{topics:Array.from({length:7},(_,i)=>({label:'<Topic '+i+'>',families:2,readings:3}))}},priorities:Array(5).fill(priority),resumeHtml:'<aside class="trustedResume">Reprendre</aside>'});
 assert.equal((html.match(/data-action="open-family-tab"/g)||[]).length,3);
 assert.equal((html.match(/data-dashboard-theme=/g)||[]).length,4);
 assert.ok(html.includes('&lt;script&gt;bad&lt;/script&gt;'));
 assert.ok(html.includes('data-id="a&quot; onclick=&quot;bad"'));
 assert.ok(html.includes('data-tab="overview"'));
 assert.ok(html.includes('<aside class="trustedResume">Reprendre</aside>'));
 assert.ok(!html.includes('<Topic'));
 for(const axis of ['all','sie','inspector','direction','company','question'])assert.ok(html.includes(`value="${axis}"`));
 assert.ok(html.includes('name="value"'));
});
test('restores the search draft and escapes its input value',()=>{
 const html=ui.html({search:{axis:'inspector',value:'"<Durand>'}});
 assert.ok(html.includes('<option value="inspector" selected>'));
 assert.ok(html.includes('value="&quot;&lt;Durand&gt;"'));
 assert.ok(ui.html({search:{axis:'invalid'}}).includes('<option value="all" selected>'));
});
