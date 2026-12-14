const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');

test('a geography debounce cannot reload the old exercise after a valid RPC year was typed',()=>{
 const documentListeners=new Map(),windowListeners=new Map(),timers=new Map(),requests=[];
 let now=0,nextTimer=1;
 const results={innerHTML:''},scale={innerHTML:'',value:''};
 const panel={isConnected:true,dataset:{},querySelector:selector=>selector==='[data-local-results]'?results:selector==='[data-local-scope]'?scale:null};
 const year={value:'2023',isConnected:true,matches:selector=>selector==='[data-rpc-context=year]'};
 const listen=(listeners,type,callback)=>{if(!listeners.has(type))listeners.set(type,[]);listeners.get(type).push(callback)};
 const context={console,URLSearchParams,state:{view:'learning',options:{}},
  document:{querySelector:selector=>selector==='.localLearningPanel'?panel:selector==='.localLearningPanel [data-local-results]'?results:selector==='[data-rpc-context=year]'?year:null,
   addEventListener:(type,callback)=>listen(documentListeners,type,callback)},
  addEventListener:(type,callback)=>listen(windowListeners,type,callback),IPBox:{extend(){}},
  SIEGateExploration:require('../frontend/js/guided_exploration.js'),
  RPCKnowledgeContext:{suspend(){},snapshot:()=>({suspended:true}),apply:async()=>{}},
  API:{call(url){requests.push(new URL('http://test'+url));return new Promise(()=>{})}},
  setTimeout(callback,delay){const id=nextTimer++;timers.set(id,{callback,due:now+delay});return id},
  clearTimeout:id=>timers.delete(id)};
 context.window=context;
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/local_learning.js'),'utf8'),context);
 const dispatch=(listeners,type,event)=>{for(const callback of listeners.get(type)||[])callback(event)};
 const advance=milliseconds=>{now+=milliseconds;for(const [id,timer] of [...timers])if(timer.due<=now){timers.delete(id);timer.callback()}};
 dispatch(windowListeners,'sie:context-change',{detail:{scope_key:'base',family_id:'A',region:'Grand Est',city:'Nancy',sie:'',years:['2023']}});
 const city={dataset:{localGeo:'city'},value:'Metz',isConnected:true,matches:()=>false,closest:selector=>selector==='[data-local-geo]'?city:null};
 dispatch(documentListeners,'input',{target:city});
 advance(100);year.value='2024';dispatch(documentListeners,'input',{target:year});
 advance(300);
 assert.equal(requests.length,2,'the earlier geography timer should issue both scoped requests');
 for(const request of requests){
  assert.equal(request.searchParams.get('city'),'Metz');
  assert.equal(request.searchParams.get(request.pathname==='/api/local-context'?'year':'fiscal_year'),'2024',
   'every request must use the valid year already visible in the RPC header');
 }
});
