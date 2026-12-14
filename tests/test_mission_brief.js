const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const helperPath='../frontend/js/mission_brief.js';
const brief=fs.existsSync(require.resolve('../frontend/js/workspace_missions.js').replace('workspace_missions.js','mission_brief.js'))?require(helperPath):{};
const mission=require('../frontend/js/workspace_missions.js');
const options={families:[{id:'F1',company_display:'Alpha'}],regions:['Grand Est'],sies:['SIE Nancy'],activities:{NAFRev2:{divisions:[{code:'62',label:'Programmation'}],activities:[{code:'62.01Z',label:'Programmation informatique'}]}}};

test('new mission context ignores a previously selected family and keeps all fiscal years',()=>{
 assert.equal(typeof brief.context,'function');
 const c=brief.context({mode:'new',family_id:'F1',company:'Nouveau',region:'Grand Est',city:'Nancy',sie:'SIE Nancy',naf_code:'62.01Z',naf_version:'NAFRev2',procedure:'DIC',fiscal_years:'2023;2024'});
 assert.equal(c.family_id,'');assert.equal(c.company,'Nouveau');assert.equal(c.activity,'NAFRev2:62.01Z');assert.equal(c.sector,'NAFRev2:62');
 assert.deepEqual(c.years,['2023','2024']);assert.equal(c.year,'');
 assert.equal(brief.context({...c,mode:'new',fiscal_years:'2023;2024',comparison_year:'2024'}).year,'2024');
});

test('existing dossier context includes its official scope and a stable scope key',()=>{
 const d={mode:'existing',family_id:'F1',procedure:'CF',fiscal_years:'2023'};
 const f={company_display:'Alpha',manual_city:'Nancy',naf_code:'62.01Z',naf_version:'NAFRev2',scope_resolution:{region:'Grand Est',sie:'SIE Nancy'}};
 const c=brief.context(d,f);
 assert.equal(c.company,'Alpha');assert.equal(c.region,'Grand Est');assert.equal(c.city,'Nancy');assert.equal(c.sie,'SIE Nancy');assert.equal(c.year,'2023');
 assert.equal(c.scope_key,brief.context(d,f).scope_key);
 assert.notEqual(c.scope_key,brief.context({...d,comparison_year:''},f).scope_key);
});
test('partially typed activity does not become an invalid API filter',()=>{
 for(const value of ['6','62','62.0','62.01'])assert.equal(brief.context({naf_code:value}).activity,'');
 assert.equal(brief.context({naf_code:'6201z'}).activity,'NAFRev2:62.01Z');
});

test('RPC and CF payloads preserve idempotency and omit inactive new identity for existing dossiers',()=>{
 const fresh=brief.payload({request_id:'retry-1',mode:'new',family_id:'F1',company:'Nouveau',naf_code:'62.01Z',naf_version:'NAFRev2',procedure:'RPC',fiscal_years:'2023;2024'});
 assert.equal(fresh.request_id,'retry-1');assert.equal(fresh.family_id,'');assert.equal(fresh.company,'Nouveau');assert.equal(fresh.stage_code,'rpc_preparation');assert.equal(fresh.fiscal_years,'2023;2024');
 const existing=brief.payload({request_id:'retry-2',mode:'existing',family_id:'F1',company:'Brouillon',naf_code:'63.11Z',procedure:'CF',stage_code:'cf_start',fiscal_years:'2024'});
 assert.equal(existing.company,'');assert.equal(existing.naf_code,'');assert.equal(existing.family_id,'F1');
 assert.ok(!Object.hasOwn(existing,'files'));assert.ok(!Object.hasOwn(existing,'comparison_year'));
});

test('mission dossier and received stage precede comparison with directly visible geography and activity',()=>{
 const html=mission.intakeHtml({mode:'new',procedure:'CF'},options);
 assert.ok(html.indexOf('name="company"')<html.indexOf('data-mission-comparison-slot'));
 assert.ok(html.indexOf('name="stage_code"')<html.indexOf('data-mission-comparison-slot'));
 for(const key of ['region','city','sie','sector','activity'])assert.ok(html.includes('data-brief-'+key),key);
 const sections=[...html.matchAll(/<details\b[\s\S]*?<\/details>/g)].map(m=>m[0]);
 for(const key of ['region','city','sie','sector','activity'])assert.ok(!sections.some(s=>s.includes('data-brief-'+key)),key+' must remain visible');
 assert.match(html,/<input[^>]*name="mode"[^>]*value="new"[^>]*checked/);
});

test('RPC offers new dossier identity, multiple fiscal years and file attachment before explicit save',()=>{
 const html=mission.rpcHeaderHtml({mode:'new',procedure:'RPC',fiscal_years:'2023;2024',company:'Alpha',files:[{name:'Demande.pdf'}]},options);
 assert.match(html,/id="missionRPCForm"/);assert.match(html,/name="company"/);assert.match(html,/name="fiscal_years"[^>]*value="2023;2024"/);assert.match(html,/data-mission-comparison-slot/);
 assert.ok(html.indexOf('</form>')<html.indexOf('data-mission-comparison-slot'),'the live companion is separate from the editable form');
 assert.match(html,/type="file"[^>]*data-rpc-files/);assert.match(html,/Demande\.pdf/);assert.match(html,/Enregistrer la préparation/);
});
