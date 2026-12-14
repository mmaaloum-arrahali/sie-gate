const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const identity=require('../frontend/js/existing_dossier.js');
function harness(){
 const file=process.env.SIE_GATE_IDENTITY_FIXTURE||__dirname+'/../frontend/js/workspace_missions.js',full=fs.readFileSync(file,'utf8');
 const source=full.slice(full.indexOf(' const identityChecks=new WeakMap();'),full.indexOf(' const geoKeys='));
 const draft={mode:'new',company:'Client nouveau',siren:'',inFlight:false},state={view:'control'},timers=new Map(),calls=[];let next=0,reply=null;
 const host={markup:'',replacements:0,get innerHTML(){return this.markup},set innerHTML(value){this.markup=value;this.replacements++}};
 const context={root:{SIEExistingDossier:identity},API:{async call(url){calls.push(url);return reply?reply(url):{state:'checked',query:Object.fromEntries(new URL('http://test'+url).searchParams),exact_count:0,matches:[]}}},currentForm:()=>({querySelector:()=>host}),currentBrief:()=>draft,st:()=>state,setTimeout(fn){const id=++next;timers.set(id,fn);return id},clearTimeout(id){timers.delete(id)},URLSearchParams};
 vm.runInNewContext(source,context);
 return {draft,state,calls,context,host,setReply(fn){reply=fn},schedule(){context.scheduleIdentity(draft)},flush(){const pending=[...timers.values()];timers.clear();for(const fn of pending)fn()}};
}
const settle=async()=>{await new Promise(setImmediate);await new Promise(setImmediate)};
test('input followed by change preserves one pending identity verification',async()=>{
 const h=harness();h.schedule();h.schedule();h.flush();await settle();assert.equal(h.calls.length,1);
});
test('a blur/change with the same result keeps the dossier-opening button in the DOM',async()=>{
 const h=harness();h.schedule();h.flush();await settle();h.host.innerHTML+=' theme adapter decoration';const before=h.host.replacements;
 h.schedule();assert.equal(h.host.replacements,before,'unchanged identity results must not replace a pressed button');
});
test('leaving before the debounce and reopening the same draft resumes verification',async()=>{
 const h=harness();h.schedule();h.state.view='home';h.flush();await settle();assert.equal(h.calls.length,0);
 h.state.view='control';h.schedule();h.flush();await settle();assert.equal(h.calls.length,1);
});
test('switching to existing and back does not retain a cancelled verification timer',async()=>{
 const h=harness();h.schedule();h.draft.mode='existing';h.schedule();h.draft.mode='new';h.schedule();h.flush();await settle();assert.equal(h.calls.length,1);
});
test('a request completed while using an existing dossier cannot strand a new-dossier recheck',async()=>{
 const h=harness();let resolve;h.setReply(()=>new Promise(yes=>{resolve=yes}));h.schedule();h.flush();assert.equal(h.calls.length,1);
 h.draft.mode='existing';h.schedule();resolve({state:'checked',query:{company:h.draft.company,siren:'',exclude_family_id:''},exact_count:0,matches:[]});await settle();
 h.draft.mode='new';h.setReply(url=>({state:'checked',query:Object.fromEntries(new URL('http://test'+url).searchParams),exact_count:0,matches:[]}));h.schedule();h.flush();await settle();
 assert.equal(h.calls.length,2);const result=await h.context.checkIdentity(h.draft);assert.equal(result.state,'checked');
});
test('preflight checks again and stops an exact dossier appearing after the first check',async()=>{
 const h=harness();h.schedule();h.flush();await settle();h.setReply(url=>({state:'checked',query:Object.fromEntries(new URL('http://test'+url).searchParams),exact_count:1,matches:[{family_id:'EXISTING'}]}));
 await assert.rejects(h.context.checkBeforeCreate(h.draft),/existe déjà/);assert.equal(h.calls.length,2);
});
test('a response for an older name cannot replace the newer identity result',async()=>{
 const h=harness();let resolve;h.setReply(()=>new Promise(yes=>{resolve=yes}));h.schedule();h.flush();
 const old=h.draft.company;h.draft.company='Autre société';h.setReply(url=>({state:'checked',query:Object.fromEntries(new URL('http://test'+url).searchParams),exact_count:0,matches:[]}));h.schedule();h.flush();await settle();
 resolve({state:'checked',query:{company:old,siren:'',exclude_family_id:''},exact_count:1,matches:[{family_id:'WRONG'}]});await settle();
 const result=await h.context.checkIdentity(h.draft);assert.equal(result.query.company,'Autre société');assert.equal(result.exact_count,0);
});
