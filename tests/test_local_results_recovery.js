const {test}=require('node:test');
const assert=require('node:assert/strict');
const local=require('../frontend/js/local_learning.js');
const failure=(message,code)=>({status:'rejected',reason:Object.assign(new Error(message),{code})});
const success={status:'fulfilled',value:{}};
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');

async function failedSearch(){
 const dom=new Map(),win=new Map(),results={innerHTML:''},calls=[];
 const listen=(map,type,fn)=>{if(!map.has(type))map.set(type,[]);map.get(type).push(fn)};
 const panel={isConnected:true,querySelector:()=>results};
 let knowledge={suspended:false},applied=0;
 const context={console,URLSearchParams,state:{view:'learning'},
  document:{querySelector:selector=>selector==='.localLearningPanel'?panel:selector==='.localLearningPanel [data-local-results]'?results:null,
   addEventListener:(type,fn)=>listen(dom,type,fn)},
  addEventListener:(type,fn)=>listen(win,type,fn),IPBox:{extend(){}},
  SIEGateExploration:require('../frontend/js/guided_exploration.js'),
  RPCKnowledgeContext:{snapshot:()=>knowledge,suspend(){knowledge.suspended=true},async apply(c){knowledge={...c,suspended:false};applied++}},
  API:{invalidate(){},async call(url){calls.push(url);throw Object.assign(Error('not_found'),{status:404})}},
  setTimeout(){return 1},clearTimeout(){}};
 context.window=context;
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/local_learning.js'),'utf8'),context);
 const dispatch=(map,type,event)=>{for(const fn of map.get(type)||[])fn(event)};
 dispatch(win,'sie:context-change',{detail:{scope_key:'draft',family_id:'A',region:'Grand Est',city:'',sie:''}});
 dispatch(dom,'change',{target:{value:'2023',matches:selector=>selector==='[data-local-year]',closest:()=>panel}});
 await new Promise(resolve=>setImmediate(resolve));
 assert.match(results.innerHTML,/data-local-failure="update"/);
 return {calls,results,focus:()=>dispatch(win,'focus',{}),applied:()=>applied,
  inputCity(value){const geo={dataset:{localGeo:'city'},value,isConnected:true,matches:()=>false,closest:selector=>selector==='[data-local-geo]'?geo:null};dispatch(dom,'input',{target:geo})}};
}

test('one update notice replaces duplicate comparable and learning failures',()=>{
 const state=local.resultFailure(failure('old','SERVICE_UPDATE_REQUIRED'),failure('old','SERVICE_UPDATE_REQUIRED'));
 assert.equal(state.kind,'update');assert.equal(state.blocked,true);
 const html=local.failureHTML(state);
 assert.equal((html.match(/role="alert"/g)||[]).length,1);
 assert.equal((html.match(/LANCER_IPBOX\.bat/g)||[]).length,1);
 assert.match(html,/data-local-retry/);
 assert.doesNotMatch(html,/Proposer un apprentissage|0 dossier|Apprentissages indisponibles/);
});

test('an incompatible endpoint blocks mixed results even when the other endpoint succeeds',()=>{
 assert.equal(local.resultFailure(success,failure('old','SERVICE_UPDATE_REQUIRED')).blocked,true);
 assert.equal(local.resultFailure(failure('old','SERVICE_UPDATE_REQUIRED'),success).blocked,true);
 assert.equal(local.resultFailure(success,success),null);
});

test('a temporary outage offers a retry without pretending that the service version is old',()=>{
 const all=local.resultFailure(failure('Network unavailable'),failure('Network unavailable'));
 assert.equal(all.kind,'unavailable');assert.equal(all.blocked,true);
 const partial=local.resultFailure(failure('Failed <script>'),success);
 assert.equal(partial.kind,'partial');assert.equal(partial.blocked,false);
 assert.match(local.failureHTML(partial),/comparables restent disponibles/i);
 assert.doesNotMatch(local.failureHTML(all),/LANCER_IPBOX|ancienne version/);
 assert.doesNotMatch(local.failureHTML(partial),/<script>/);
});

test('retry reloads the lower RPC learning view even when its failed filters did not change',async()=>{
 const h=await failedSearch(),before=h.applied();
 h.focus();await new Promise(resolve=>setImmediate(resolve));
 assert.equal(h.applied(),before+1,'the lower learning context must be suspended and fetched again');
 assert.equal(h.calls.length,4);
});

test('returning focus while a new city is being typed cannot retry the previous territory',async()=>{
 const h=await failedSearch(),before=h.calls.length;
 h.inputCity('Metz');h.focus();await new Promise(resolve=>setImmediate(resolve));
 assert.equal(h.calls.length,before,'the retired failure must not reload an old context during the debounce');
 assert.match(h.results.innerHTML,/role="status"/);
});
