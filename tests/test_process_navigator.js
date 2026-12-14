const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),file=__dirname+'/../frontend/js/process_navigator.js';
const nav=fs.existsSync(file)?require(file):{};
const family={id:'F',journeys:{processes:[
 {id:'cf-1',type:'CF',label:'Contrôle fiscal',years:['2021'],events:[{id:10,event_date:'2024-01-01',documents:[{id:1}]}]},
 {id:'cf-2',type:'CF',label:'Contrôle fiscal #2',years:['2023','2024'],events:[{id:20,event_date:'2026-01-01',documents:[{id:2}]},{id:21,event_date:'2026-02-01',documents:[{id:2},{id:3}]}]},
 {id:'rpc-1',type:'RPC',label:'RPC',years:['2023'],events:[{id:30,documents:[{id:4}]}]}
]}};
test('parallel procedures retain distinct keys, years and their own documents',()=>{
 const items=nav.instances(family);
 assert.equal(items.length,3);assert.equal(new Set(items.map(p=>p.key)).size,3);
 assert.deepEqual(items.find(p=>p.id==='cf-2').document_ids,[2,3]);
 assert.deepEqual(nav.instances(family,{type:'CF',year:'2023'}).map(p=>p.id),['cf-2']);
});
test('ambiguous type/year navigation does not silently select the first process',()=>{
 const repeated={...family,journeys:{processes:[...family.journeys.processes,{id:'rpc-2',type:'RPC',years:['2023'],events:[{id:31}]}]}};
 assert.equal(nav.choose(repeated,{type:'RPC',year:'2023'}),null);
 assert.equal(nav.choose(family,{type:'CF',year:'2023'}).id,'cf-2');
});
test('selection key survives sequence renumbering and labels are escaped',()=>{
 const before=nav.instances(family).find(p=>p.id==='cf-2');
 const updated={...family,journeys:{processes:family.journeys.processes.map(p=>({...p,id:p.id+'-renumbered'}))}};
 assert.ok(nav.instances(updated).some(p=>p.key===before.key));
 const html=nav.render({...family,journeys:{processes:[{id:'X',type:'CF',label:'<img>',years:['2023'],events:[]}]}});
 assert.ok(!html.includes('<img>'));assert.ok(html.includes('Tous les parcours'));
});
