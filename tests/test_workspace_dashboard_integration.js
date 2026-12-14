const {test}=require('node:test');
const assert=require('node:assert/strict');
const d=require('../frontend/js/workspace_dashboard.js');

test('dashboard destinations use existing detail screens and enforce privileged navigation',()=>{
 assert.deepEqual(d.dashboardTarget('finance','consultant'),{view:'bi',lens:'decisions'});
 assert.deepEqual(d.dashboardTarget('sectors','consultant'),{view:'bi',lens:'sectors'});
 assert.deepEqual(d.dashboardTarget('research','consultant'),{view:'research'});
 assert.deepEqual(d.dashboardTarget('quality','consultant'),{view:'import'});
 assert.equal(d.dashboardTarget('validation','consultant'),null);
 assert.deepEqual(d.dashboardTarget('validation','manager'),{view:'manager'});
 for(const key of ['constructor','__proto__','unsafe'])assert.equal(d.dashboardTarget(key,'admin'),null);
});

test('dashboard is distinct from the detailed portfolio and documentary research',()=>{
 const h=d.homeHtml({panel:'start'});
 assert.match(h,/data-workspace-panel="research"/);
 assert.match(h,/data-workspace-pane="research" hidden/);
 assert.ok(h.indexOf('data-workspace-pane="start"')<h.indexOf('data-workspace-research-host'));
 assert.match(d.homeHtml({panel:'research'}),/data-workspace-pane="research"(?! hidden)/);
 assert.equal((h.match(/data-workspace-research-host/g)||[]).length,1);
});

test('canonical research route supports reload and browser navigation',()=>{
 const m=require('../frontend/js/workspace_missions.js');
 assert.equal(m.hashFor('research'),'#/home/recherche');
 assert.deepEqual(m.parseRoute('#/home/recherche'),{view:'research'});
});

test('every displayed module resolves to an allowed existing destination',()=>{
 const overview=require('../frontend/js/workspace_overview.js');
 for(const role of ['consultant','manager','admin']){
  for(const [,key] of overview.moduleCards(role).matchAll(/data-dashboard-nav="([^"]+)"/g)){
   assert.ok(d.dashboardTarget(key,role),`${role}: ${key}`);
  }
 }
});

test('next dossier stays inside the research scope and isolates explicitly opened comparables',()=>{
 const f=[{family_id:'A',company:'A'},{family_id:'B',company:'B'},{family_id:'C',company:'C'}];
 assert.deepEqual(d.familyOrderForPanel(f,{query:'C'},d.normalizePrefs(null),'research',['A','B'],'A'),['A','B']);
 assert.deepEqual(d.familyOrderForPanel(f,{},d.normalizePrefs(null),'research',['A','B'],'C'),['C']);
});
