const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');

function deferred(){
 let resolve,reject;
 const promise=new Promise((yes,no)=>{resolve=yes;reject=no});
 return {promise,resolve,reject};
}

function payload(familyIds,{region='',sie=''}={}){
 return {
  scope:{type:sie?'sie':region?'region':'global',value:sie||region,year:'',procedure:'RPC',
   cross_filters:{region,city:'',sie,inspector:'',sector:'',activity:'',naf_version:''}},
  summary:{adverse_documented_families:familyIds.length,adverse_documented_cases:familyIds.length,
   distinct_themes:familyIds.length?1:0,favorable_documented_families_separate:0},
  region_profiles:[],sie_profiles:[],actor_profiles:[],navigation_families:[],
  insights:familyIds.length?[{theme:'Nexus',support_families:familyIds.length,observations:familyIds.length,
   evidence:familyIds.map(family_id=>({family_id,case_id:family_id+'_CASE',company:family_id,
    procedure:'RPC',fiscal_years:['2023'],fact:family_id+' documentary fact',documents:[]}))}]:[],
  manager_validated_cards:[],learning_candidates:[]
 };
}

function harness(responses){
 const listeners=new Map(),inflight=new Map(),calls=[];
 const content={innerHTML:'',querySelector(){return null},querySelectorAll(){return []}};
 const context={console,URLSearchParams,state:{view:'learning',globalFilters:{}},esc:value=>String(value),
  renderLearning(){},addEventListener(){},
  document:{querySelector:selector=>selector==='#content'?content:null,
   addEventListener(type,fn){if(!listeners.has(type))listeners.set(type,[]);listeners.get(type).push(fn)}},
  API:{call(url){calls.push(url);if(inflight.has(url))return inflight.get(url);
   assert.ok(responses.length,'unexpected API call: '+url);
   const result=responses.shift(),request=Promise.resolve(result?.promise||result).finally(()=>inflight.delete(url));
   inflight.set(url,request);return request}},
  IPBox:{extend(name,impl){context[name]=impl}}
 };
 context.window=context;
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/learning_hub.js'),'utf8'),context);
 const click=(action,value='')=>{
  const button={dataset:{ihAction:action,ihValue:value}};
  for(const fn of listeners.get('click')||[])fn({target:{closest:selector=>selector==='[data-ih-action]'?button:null},
   preventDefault(){},stopPropagation(){}});
 };
 return {context,content,calls,click,ids:()=>Array.from(context.IPBoxLearningHub.familyIds())};
}

async function knownContext(next){
 const h=harness([payload(['GLOBAL']),payload(['A'],{region:'Grand Est'}),next]);
 await h.context.renderLearning();
 await h.context.RPCKnowledgeContext.apply({region:'Grand Est',procedure:'RPC'});
 assert.deepEqual(h.ids(),['A'],'the initial scoped result must actually contain its documented family');
 return h;
}

const newScope={region:'Grand Est',sie:'SIE nonexistent',procedure:'RPC'};

test('changing the learning perimeter exposes neither previous nor global families while its response is pending',async()=>{
 const pending=deferred(),h=await knownContext(pending);
 const loading=h.context.RPCKnowledgeContext.apply(newScope);
 try{
  assert.equal(h.context.IPBoxLearningHub.getState().sie,'SIE nonexistent');
  assert.match(h.content.innerHTML,/role="status"/);
  assert.deepEqual(h.ids(),[],'pending evidence must not retain family A or fall back to the global corpus');
 }finally{pending.resolve(payload([],{region:'Grand Est',sie:'SIE nonexistent'}));await loading}
});

test('a rejected learning request does not expose previous or global families under the new perimeter',async()=>{
 const pending=deferred(),h=await knownContext(pending);
 const loading=h.context.RPCKnowledgeContext.apply(newScope);
 pending.reject(Error('Scoped evidence unavailable'));await loading;
 assert.match(h.content.innerHTML,/Scoped evidence unavailable/);
 assert.deepEqual(h.ids(),[],'failed evidence must not retain family A or expose GLOBAL');
});

test('an empty current learning response stays empty instead of falling back to the populated global corpus',async()=>{
 const h=await knownContext(payload([],{region:'Grand Est',sie:'SIE nonexistent'}));
 await h.context.RPCKnowledgeContext.apply(newScope);
 assert.deepEqual(h.ids(),[]);
 assert.equal(h.context.IPBoxLearningHub.getState().sie,'SIE nonexistent');
 assert.doesNotMatch(h.content.innerHTML,/A documentary fact|GLOBAL documentary fact/);
 const query=new URL('http://test'+h.calls.at(-1)).searchParams;
 assert.equal(query.get('scope_type'),'sie');assert.equal(query.get('sie'),'SIE nonexistent');
});

test('switching learning modes during a pending perimeter request cannot render old or global evidence',async()=>{
 const pending=deferred(),h=await knownContext(pending);
 const loading=h.context.RPCKnowledgeContext.apply(newScope);
 try{
  h.click('mode','motifs');
  assert.doesNotMatch(h.content.innerHTML,/A documentary fact|GLOBAL documentary fact/,
   'changing the display mode must not resurrect evidence from another perimeter');
  assert.match(h.content.innerHTML,/role="status"/);
  assert.deepEqual(h.ids(),[]);
 }finally{pending.resolve(payload([],{region:'Grand Est',sie:'SIE nonexistent'}));await loading;await new Promise(setImmediate)}
});

test('suspending a pending context marks it for an explicit reload with identical filters',async()=>{
 const pending=deferred(),filters={region:'Grand Est',procedure:'RPC'};
 const h=harness([payload(['GLOBAL']),pending,payload(['CURRENT'],{region:'Grand Est'})]);
 await h.context.renderLearning();
 const loading=h.context.RPCKnowledgeContext.apply(filters);
 try{
  h.context.RPCKnowledgeContext.suspend();
  assert.equal(h.context.RPCKnowledgeContext.snapshot().suspended,true,
   'unchanged filters still require a reload after their in-flight request was cancelled');
  assert.deepEqual(h.ids(),[]);
  pending.resolve(payload(['CANCELLED'],{region:'Grand Est'}));await loading;
  assert.deepEqual(h.ids(),[],'the cancelled response cannot repopulate a suspended context');
  const resumed=h.context.RPCKnowledgeContext.apply(filters);
  assert.equal(h.context.RPCKnowledgeContext.snapshot().suspended,false,
   'starting the replacement request resumes the current context');
  await resumed;
  assert.deepEqual(h.ids(),['CURRENT']);
 }finally{
  pending.resolve(payload(['CANCELLED'],{region:'Grand Est'}));await loading;
 }
 assert.deepEqual(h.ids(),['CURRENT']);
 assert.doesNotMatch(h.content.innerHTML,/CANCELLED documentary fact|GLOBAL documentary fact/);
});

test('clearing the guided primary criteria stays suspended instead of loading the global corpus',async()=>{
 const h=harness([payload(['GLOBAL']),payload(['SCOPED'],{region:'Grand Est'})]);
 await h.context.renderLearning();
 await h.context.RPCKnowledgeContext.apply({region:'Grand Est',procedure:'RPC'});
 h.context.CustomEvent=class {constructor(type,options){this.type=type;this.detail=options.detail}};
 h.context.dispatchEvent=()=>h.context.RPCKnowledgeContext.suspend();
 h.context.SIEGateLocalLearning={searchState:()=>({ready:false,filters:null})};
 const callsBeforeReset=h.calls.length;
 h.click('reset');await new Promise(setImmediate);
 assert.equal(h.context.RPCKnowledgeContext.snapshot().suspended,true);
 assert.deepEqual(h.ids(),[]);
 assert.equal(h.calls.length,callsBeforeReset,'an incomplete entry cannot issue a global evidence request');
});
