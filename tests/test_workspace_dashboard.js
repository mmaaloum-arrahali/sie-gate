const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const file=__dirname+'/../frontend/js/workspace_dashboard.js';
const d=fs.existsSync(file)?require(file):{};
const families=[
 {family_id:'a',company:'ÉLAN',region:'Bretagne',sie:'SIE Rennes',inspector:'Durand',years:'2022;2023',lifecycle:'en_cours',process_lanes:['CF','RPC'],procedure_years:{CF:['2022'],RPC:['2023']},has_probative_document:true,priority:{score:88,band:'critique',label:'Vérifier la décision',tab:'decisions'}},
 {family_id:'b',company:'Beta',region:'Bretagne',years:[2023],lifecycle:'cloture',process_lanes:['DIC'],has_probative_document:false,document_count:4,priority:{score:43,band:'normale',label:'Rattacher la pièce clé',tab:'documents'}},
 {family_id:'c',company:'Gamma',region:'Occitanie',years:'2024',lifecycle:'non_qualifie',process_lanes:['Contentieux / TA'],has_probative_document:true,priority:{score:20,band:'normale'}},
];
test('dashboard counts families once and keeps procedure presence distinct from observed stages',()=>{
 assert.equal(typeof d.stats,'function');
 assert.deepEqual(d.stats(families),{total:3,active:1,priority:1,missing:1,multi:1,documented:2,lanes:{CF:1,DIC:1,RPC:1,TA:1,RESCRIT:0}});
 assert.deepEqual(d.stats([]),{total:0,active:0,priority:0,missing:0,multi:0,documented:0,lanes:{CF:0,DIC:0,RPC:0,TA:0,RESCRIT:0}});
});
test('filters combine accent-insensitive search, region, year, procedure and chosen queue',()=>{
 assert.deepEqual(d.selectFamilies(families,{query:'elan',region:'Bretagne',year:'2023',process:'RPC'}).map(f=>f.family_id),['a']);
 assert.deepEqual(d.selectFamilies(families,{view:'missing'}).map(f=>f.family_id),['b']);
 assert.deepEqual(d.selectFamilies(families,{view:'multi'}).map(f=>f.family_id),['a']);
 assert.deepEqual(d.selectFamilies(families,{query:'durand'}).map(f=>f.family_id),['a']);
 assert.deepEqual(d.selectFamilies(families,{year:'2025'}),[]);
 assert.deepEqual(d.selectFamilies(families,{year:'2022',process:'RPC'}),[]);
});
test('favorites and successful recent visits are sanitized, deduplicated and ordered by actual consultation',()=>{
 const prefs=d.normalizePrefs({favorites:['b','b',4],recent:[{id:'b',tab:'documents',at:2},{id:'a',tab:'case',at:1},{id:'b',tab:'analysis',at:3},{id:'c',tab:'javascript:bad',at:4}]});
 assert.deepEqual(prefs.favorites,['b']);
 assert.deepEqual(prefs.recent.map(x=>[x.id,x.tab]),[['c','overview'],['b','analysis'],['a','case']]);
 assert.deepEqual(d.selectFamilies(families,{view:'favorites'},prefs).map(f=>f.family_id),['b']);
 assert.deepEqual(d.selectFamilies(families,{view:'recent'},prefs).map(f=>f.family_id),['c','b','a']);
 assert.deepEqual(d.normalizePrefs(null),{version:1,favorites:[],recent:[]});
 assert.deepEqual(d.normalizePrefs({favorites:{bad:1},recent:'bad'}),d.normalizePrefs(null));
});
test('profile storage separates actors and tolerates corrupt or unavailable storage',()=>{
 assert.notEqual(d.storageKey('a'),d.storageKey('b'));
 const records=new Map(),storage={getItem:k=>records.get(k),setItem:(k,v)=>records.set(k,v)};
 assert.equal(d.writePrefs(storage,'a',{favorites:['a']}),true);
 assert.deepEqual(d.readPrefs(storage,'a').favorites,['a']);
 assert.deepEqual(d.readPrefs(storage,'b').favorites,[]);
 assert.deepEqual(d.readPrefs({getItem:()=>'{broken'},'a'),d.normalizePrefs(null));
 assert.deepEqual(d.readPrefs({getItem:()=>{throw Error('blocked')}},'a'),d.normalizePrefs(null));
 assert.equal(d.writePrefs({setItem:()=>{throw Error('full')}},'a',{}),false);
});
test('next action uses the existing dossier tab and rejects unknown targets',()=>{
 assert.deepEqual(d.nextAction(families[0]),{label:'Vérifier la décision',tab:'decisions'});
 assert.equal(d.nextAction({priority:{label:'Test',tab:'unsafe'}}).tab,'overview');
 assert.equal(d.nextAction({priority:{tab:'constructor'}}).tab,'overview');
 assert.equal(d.nextAction({priority:{tab:'__proto__'}}).tab,'overview');
 assert.equal(d.nextAction(families[1]).tab,'documents');
});
test('visual home escapes dossier content and keeps actionable labels for empty and filtered lists',()=>{
 require('../frontend/js/workspace_missions.js');
 const html=d.homeHtml({families:[{...families[0],company:'<script>alert(1)</script>',sie:'<img src=x onerror=alert(1)>'}],prefs:d.normalizePrefs(null),filters:{view:'all'}});
 assert.ok(!html.includes('<script>'));assert.ok(!html.includes('<img src=x'));
 assert.ok(html.includes('&lt;script&gt;'));assert.ok(html.includes('data-dashboard-nav="control"'));assert.ok(html.includes('data-dashboard-nav="rpc"'));
 assert.ok(d.homeHtml({families:[]}).includes('Ouvrir un premier dossier'));
});
test('export uses every filtered family, quotes values and neutralizes spreadsheet formulas',()=>{
 const list=Array.from({length:16},(_,i)=>({...families[0],family_id:'id'+i,company:i?'Société "'+i+'"':' =HYPERLINK("bad")'}));
 const csv=d.exportCsv(list,{region:'Bretagne',year:'2023',view:'priority'});
 assert.ok(csv.startsWith('\ufeff'));
 assert.ok(csv.includes('Bretagne'));assert.ok(csv.includes('2023'));
 assert.ok(csv.includes('id15'));assert.ok(csv.includes("' =HYPERLINK"));
 assert.ok(csv.includes('Société ""15""'));assert.ok(csv.includes('Présence d’une procédure'));
});
