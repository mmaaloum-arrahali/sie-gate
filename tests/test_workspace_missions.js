const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),file=__dirname+'/../frontend/js/workspace_missions.js';
const mission=fs.existsSync(file)?require(file):{};
test('workspace has two main tasks and two supporting actions without a separate analysis module',()=>{
 assert.equal(typeof mission.tasks,'object');
 assert.deepEqual(mission.tasks.filter(t=>t.primary).map(t=>t.view),['control','learning']);
 assert.deepEqual(mission.tasks.filter(t=>!t.primary).map(t=>t.view),['sie','import']);
});
test('canonical addresses group work under Mon espace and keep Cartographie separate',()=>{
 for(const [view,hash] of Object.entries({home:'#/home',control:'#/home/control',learning:'#/home/rpc',import:'#/home/dataroom',cases:'#/home/portfolio',sie:'#/home/sie',bi:'#/cartographie',quality:'#/home/dataroom/quality'})){
  assert.equal(mission.hashFor(view),hash);assert.equal(mission.parseRoute(hash).view,view);
 }
 assert.deepEqual(mission.parseRoute('#/learning'),{view:'learning'});
 assert.equal(mission.parseRoute('#/dossier/FAM_X/case'),null);
});
test('global quality is privileged while dataroom and corrections remain consultant tasks',()=>{
 assert.equal(mission.isPrivileged('consultant'),false);
 assert.equal(mission.isPrivileged('manager'),true);assert.equal(mission.isPrivileged('admin'),true);
 assert.ok(!mission.homeHtml({role:'consultant',families:[]}).includes('data-workspace-nav="quality"'));
 assert.ok(mission.homeHtml({role:'consultant',families:[]}).includes('J’actualise la dataroom'));
});
test('home and navigation escape company names and use a direct portfolio entry',()=>{
 const html=mission.homeHtml({role:'consultant',families:[{family_id:'X',company:'<script>'}]});
 assert.ok(html.includes('data-workspace-nav="cases"'));
 assert.ok(!html.includes('<script>'));
 assert.ok(!html.includes('Travailler'));
});
