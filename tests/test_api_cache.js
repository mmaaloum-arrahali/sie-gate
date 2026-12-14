const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../frontend/js/api.js'),'utf8');
function deferred(){let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no});return {promise,resolve,reject}}
function harness({manualTimers=false,fetchImpl}={}){
 const requests=[],events=[],timers=[];
 const context={Headers,AbortController,console,
  localStorage:{getItem(){return null},setItem(){}},sessionStorage:{getItem(){return null}},
  CustomEvent:class{constructor(type,options){this.type=type;this.detail=options.detail}},
  setTimeout:manualTimers?(fn=>{timers.push(fn);return timers.length}):((fn,ms)=>{const timer=setTimeout(fn,ms);timer.unref();return timer}),
  clearTimeout:manualTimers?(()=>{}):clearTimeout,
  fetch:fetchImpl||((url,opt)=>{const pending=deferred();requests.push({url,opt,
   resolve(value,status=200){pending.resolve({ok:status>=200&&status<300,status,json:async()=>value})},
   reject:pending.reject});return pending.promise}),
  dispatchEvent(event){events.push(event)}
 };context.window=context;vm.createContext(context);vm.runInContext(source,context);
 return {api:context.API,requests,events,timers};
}
const checks=[];function test(name,run){checks.push({name,run})}

test('concurrent GETs deduplicate and completed GETs remain cached',async()=>{
 const {api,requests}=harness();
 const first=api.call('/api/families/F1'),second=api.call('/api/families/F1');
 assert.equal(requests.length,1);requests[0].resolve({revision:1});
 assert.equal((await first).revision,1);assert.equal((await second).revision,1);
 assert.equal((await api.call('/api/families/F1')).revision,1);
 assert.equal(requests.length,1);assert.equal(api.stats().inflight,0);
});

test('invalidated old GET cannot cache its response or delete a newer inflight request',async()=>{
 const {api,requests}=harness();const old=api.call('/api/families/F1');
 api.invalidate('/api/families/');
 const fresh=api.call('/api/families/F1');assert.equal(requests.length,2);
 requests[0].resolve({revision:1});await old;
 const shared=api.call('/api/families/F1');assert.equal(requests.length,2);
 requests[1].resolve({revision:2});assert.equal((await fresh).revision,2);
 assert.equal((await shared).revision,2);assert.equal((await api.call('/api/families/F1')).revision,2);
});

test('successful mutation retires GETs launched before and during that mutation',async()=>{
 const {api,requests,events}=harness();const before=api.call('/api/learning/insights');
 const mutation=api.json('POST','/api/learning/42/revise',{statement:'Révision humaine'});
 const during=api.call('/api/learning/insights');assert.equal(requests.length,3);
 requests[1].resolve({saved:true});await mutation;
 const fresh=api.call('/api/learning/insights');assert.equal(requests.length,4);
 requests[0].resolve({revision:1});requests[2].resolve({revision:1});await Promise.all([before,during]);
 const shared=api.call('/api/learning/insights');assert.equal(requests.length,4);
 requests[3].resolve({revision:2});assert.equal((await fresh).revision,2);await shared;
 assert.equal((await api.call('/api/learning/insights')).revision,2);
 assert.equal(events.filter(e=>e.type==='ipbox:data-change').length,1);
});

test('prefix invalidation keeps unrelated inflight GETs deduplicated',async()=>{
 const {api,requests}=harness();const family=api.call('/api/families/F1'),learning=api.call('/api/learning/insights');
 api.invalidate('/api/families/');const sameLearning=api.call('/api/learning/insights');
 const newFamily=api.call('/api/families/F1');assert.equal(requests.length,3);
 requests[0].resolve({revision:1});requests[1].resolve({revision:4});requests[2].resolve({revision:2});
 await Promise.all([family,learning,sameLearning,newFamily]);
 assert.equal((await api.call('/api/learning/insights')).revision,4);
});

test('mutation completion clears a GET result cached while the write was pending',async()=>{
 const {api,requests}=harness();const mutation=api.json('POST','/api/families/F1',{company:'Révision'});
 const during=api.call('/api/families/F1');requests[1].resolve({revision:1});await during;
 assert.equal((await api.call('/api/families/F1')).revision,1);assert.equal(requests.length,2);
 requests[0].resolve({saved:true});await mutation;
 const fresh=api.call('/api/families/F1');assert.equal(requests.length,3);
 requests[2].resolve({revision:2});assert.equal((await fresh).revision,2);
});

test('failed mutation propagates its error without a success event or broken GET cache',async()=>{
 const {api,requests,events}=harness();const old=api.call('/api/families/F1');
 const mutation=api.json('POST','/api/families/F1',{company:'Révision'});
 requests[1].resolve({error:'Modification refusée'},400);
 await assert.rejects(mutation,e=>e.status===400&&e.url==='/api/families/F1');
 assert.equal(events.filter(e=>e.type==='ipbox:data-change').length,0);
 assert.equal(events.filter(e=>e.type==='ipbox:api-error').length,0,'A refused edit is reported by its form, not as an incomplete load');
 const fresh=api.call('/api/families/F1');assert.equal(requests.length,3);
 requests[0].resolve({revision:1});await old;
 requests[2].resolve({revision:2});assert.equal((await fresh).revision,2);
 assert.equal((await api.call('/api/families/F1')).revision,2);
});

test('a failed data read still raises the incomplete-load event',async()=>{
 const {api,requests,events}=harness();
 const load=api.call('/api/families/F1/workspace',{retries:0});
 requests[0].resolve({detail:'Service indisponible'},503);
 await assert.rejects(load);
 assert.equal(events.find(e=>e.type==='ipbox:api-error').detail.status,503);
});

test('unreadable response has a friendly message and keeps diagnostic URL',async()=>{
 const url='/api/families/F1?technical=true';
 const {api}=harness({fetchImpl:async()=>({ok:true,status:200,json:async()=>{throw new SyntaxError('Unexpected token')}})});
 await assert.rejects(api.call(url,{retries:0}),error=>{
  assert.equal(error.url,url);assert.equal(error.status,200);
  assert.ok(!/JSON|\/api\/|HTTP|200/.test(error.message));assert.match(error.message,/réessay/i);return true;
 });
});

test('timeout has a friendly message and keeps diagnostic URL',async()=>{
 const url='/api/families/F1';
 const {api,timers}=harness({manualTimers:true,fetchImpl:(url,opt)=>new Promise((resolve,reject)=>{
  opt.signal.addEventListener('abort',()=>{const error=new Error('aborted');error.name='AbortError';reject(error)})
 })});
 const pending=api.call(url,{timeout:100,retries:0});timers[0]();
 await assert.rejects(pending,error=>{
  assert.equal(error.name,'TimeoutError');assert.equal(error.url,url);
  assert.ok(!error.message.includes('/api/'));assert.match(error.message,/réessay/i);return true;
 });
});

(async()=>{let failed=0;for(const {name,run} of checks){try{await run();console.log('PASS '+name)}catch(error){failed++;console.error('FAIL '+name);console.error(error)}}if(failed)process.exitCode=1;else console.log(`API cache: ${checks.length} behavioral checks passed`);})();
