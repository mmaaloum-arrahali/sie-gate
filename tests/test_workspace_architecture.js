const {test}=require('node:test');
const assert=require('node:assert/strict');
const dashboard=require('../frontend/js/workspace_dashboard.js');
require('../frontend/js/workspace_missions.js');
const families=[
 {family_id:'A',company:'Alpha',years:['2023'],priority:{score:90,band:'haute'},process_lanes:['CF']},
 {family_id:'B',company:'Beta',years:['2022','2024'],priority:{score:30},process_lanes:['RPC']},
 {family_id:'C',company:'Gamma',priority:{score:20}},
];
test('resume uses real recent visits before favorites and priorities without claiming assignments',()=>{
 assert.equal(typeof dashboard.resumeFamilies,'function');
 const recent=dashboard.resumeFamilies(families,{recent:[{id:'B',tab:'documents',at:3}],favorites:['A']});
 assert.equal(recent.kind,'recent');assert.deepEqual(recent.items.map(x=>x.family_id),['B']);
 assert.equal(recent.items[0].resume_tab,'documents');
 const favorites=dashboard.resumeFamilies(families,{favorites:['C']});
 assert.equal(favorites.kind,'favorites');assert.equal(favorites.items[0].family_id,'C');
 assert.equal(dashboard.resumeFamilies(families,{}).kind,'priority');
});
test('one live context drives geographic depth and sector filtering for every lower RPC block',()=>{
 const local=require('../frontend/js/local_learning.js');
 assert.equal(typeof local.contextFilters,'function');
 const c={region:'Grand Est',city:'Nancy',sie:'SIE Nancy',sector:'NAFRev2:62',activity:'NAFRev2:62.01Z'};
 assert.deepEqual(local.contextFilters(c,{type:'city',procedure:'RPC',year:'2023'}),{region:'Grand Est',city:'Nancy',sie:'',sector:'NAFRev2:62',activity:'NAFRev2:62.01Z',procedure:'RPC',year:'2023'});
 assert.equal(local.contextFilters(c,{type:'region'}).city,'');
 assert.equal(local.contextFilters(c,{type:'sie'}).sie,'SIE Nancy');
 assert.equal(typeof local.pickScope,'function');
 assert.equal(local.pickScope(local.scopes({...c,city:'',sie:''}),'city').type,'region');
});
test('home presents mission start and portfolio as explicit levels with advanced filters folded by default',()=>{
 const h=dashboard.homeHtml({families});
 assert.match(h,/data-workspace-panel="start"/);assert.match(h,/data-workspace-panel="portfolio"/);
 assert.match(h,/data-workspace-pane="portfolio" hidden/);
 assert.match(h,/data-workspace-advanced(?:\s|>)/);
 assert.doesNotMatch(h,/<details[^>]*data-workspace-advanced[^>]*\bopen/);
 assert.match(h,/data-workspace-legacy/);
 assert.ok(h.indexOf('workspaceMissions')<h.indexOf('workspaceMetrics'));
});
test('active activity filters remain visible when the advanced panel starts folded',()=>{
 const h=dashboard.homeHtml({families, panel:'portfolio',filters:{sector:'NAFRev2:62',year:'2023'}});
 assert.match(h,/data-workspace-clear="sector"/);assert.match(h,/data-workspace-clear="year"/);
 assert.match(h,/data-workspace-pane="portfolio"(?! hidden)/);
 assert.match(h,/2023/);
});
test('sector choices remain available before the first dossier has been classified',()=>{
 const catalogue={version:'NAFRev2',divisions:[{code:'62',label:'Programmation et conseil'}],activities:[{code:'62.01Z',division:'62',label:'Programmation informatique'}]};
 const h=dashboard.homeHtml({families,catalogues:[catalogue],filters:{sector:'NAFRev2:62'},panel:'portfolio'});
 assert.ok(h.includes('value="NAFRev2:62"'));
 assert.ok(h.includes('value="NAFRev2:62.01Z"'));
});
