const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const file=__dirname+'/../frontend/js/connected_navigation.js',nav=fs.existsSync(file)?require(file):{};
const f={id:'A',company_display:'ÉLAN',derived_region:'Bretagne',derived_sie:'SIE Rennes',snapshot:{years:['2023','2024']},cases:[{id:'C1',validated:1},{id:'C2',validated:0}],documents:[{id:10,case_id:'C1',filename:'Décision.pdf'},{id:11,case_id:'C2',filename:'Projet.pdf'}],motifs:[{id:1,case_id:'C1',human_status:'confirmed',category:'NEXUS',fact:'Fait sourcé',pages:'2'},{id:2,case_id:'C1',human_status:'draft',category:'CIR'},{id:3,case_id:'C2',human_status:'confirmed',category:'Originalité'}],journeys:{processes:[{id:'p1',type:'CF',years:['2023'],events:[]},{id:'p2',type:'RPC',years:['2024'],events:[]}]}};
test('context projection keeps consultant-validated facts and real document references only',()=>{
 assert.equal(typeof nav.makeContext,'function');
 const c=nav.makeContext(f,{view:'family',actor:'consultant',tab:'documents'});
 assert.equal(c.family_id,'A');assert.deepEqual(c.years,['2023','2024']);
 assert.deepEqual(c.motifs.map(m=>m.category),['NEXUS']);
 assert.deepEqual(c.documents.map(d=>d.id),[10,11]);
 assert.equal(c.sie,'SIE Rennes');assert.ok(!('source_records' in c));
 assert.equal(nav.makeContext({id:'X',cases:[{id:'U',validated:0,service_city:'Paris'}]}).city,'');
 assert.equal(nav.makeContext({id:'X',manual_city:'Lyon',cases:[]}).city,'Lyon');
});
test('selected process scopes its own years and pieces, never auto-selects a year among several',()=>{
 const c=nav.makeContext(f,{view:'family',selected:{key:'rpc1',type:'RPC',years:['2024'],document_ids:[11]}});
 assert.deepEqual(c.years,['2024']);assert.deepEqual(c.documents.map(d=>d.id),[11]);assert.deepEqual(c.motifs,[]);
 assert.equal(nav.singleYear(nav.makeContext(f)), '');assert.equal(nav.singleYear(c),'2024');
 assert.deepEqual(nav.makeContext(f,{year:'2024'}).processes.map(p=>p.type),['RPC']);
});
test('BI axes, grounds and financial natures change the assistant scope and remain in its context',()=>{
 const all=nav.makeContext(null,{view:'bi'});
 for(const [key,value] of Object.entries({axis:'Technique',motif:'NEXUS',amount_nature:'is_gain',sector:'NAFRev2:62',activity:'NAFRev2:62.01Z'})){
  const c=nav.makeContext(null,{view:'bi',filters:{[key]:value}});
  assert.notEqual(c.scope_key,all.scope_key);assert.equal(c.filters[key],value);
 }
});
test('a portfolio subset has its own context and thread even with identical region filters',()=>{
 const a=nav.makeContext(null,{view:'home',portfolio:{family_ids:['A'],filters:{region:'Bretagne'}}});
 const b=nav.makeContext(null,{view:'home',portfolio:{family_ids:['A','B'],filters:{region:'Bretagne'}}});
 assert.equal(a.portfolio_count,1);assert.deepEqual(a.family_ids,['A']);assert.notEqual(a.scope_key,b.scope_key);
});
test('conversation keys separate profiles, dossiers and actual procedural instances',()=>{
 const a=nav.makeContext(f,{actor:'a',selected:{key:'one',type:'CF',years:['2023'],document_ids:[]}});
 assert.notEqual(a.scope_key,nav.makeContext(f,{actor:'b',selected:{key:'one'}}).scope_key);
 assert.notEqual(a.scope_key,nav.makeContext({...f,id:'B'},{actor:'a',selected:{key:'one'}}).scope_key);
 assert.notEqual(a.scope_key,nav.makeContext(f,{actor:'a',selected:{key:'two'}}).scope_key);
});
test('palette finds missions and dossiers with accents, SIE or inspector; caps results',()=>{
 const fams=[{family_id:'A',company:'ÉLAN',sie:'SIE Rennes',inspector:'Durand'}];
 assert.ok(nav.commandItems(fams,'elan').some(x=>x.family_id==='A'));
 assert.ok(nav.commandItems(fams,'durand').some(x=>x.family_id==='A'));
 assert.ok(nav.commandItems(fams,'reclamation').some(x=>x.view==='learning'));
 assert.ok(!nav.commandItems([], 'qualite', 'consultant').some(x=>x.view==='quality'));
 assert.ok(nav.commandItems([], 'qualite', 'manager').some(x=>x.view==='quality'));
 assert.ok(nav.commandItems(Array.from({length:200},(_,i)=>({family_id:String(i),company:'ACME '+i})),'acme').length<=14);
});
module.exports={fixture:f};
