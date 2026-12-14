const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {test}=require('node:test');
const model=require('../frontend/js/sie_gate_model.js');

// Run the real annual controller through its DOM events and rendering extension.
function harness(){
 const listeners=new Map(),fields=new Map(),modals=[],exports=[],calls=[],routes=[];
 let revision=0,redraws=0,learningRefreshes=0;
 const record=()=>({family_id:'A',company:'Alpha',fiscal_year:'2023',device:'IP BOX',decision:'accepte',subtype:'Admission',procedures:['CF'],source_rows:[],discrepancies:[],manual_evidence:'Document "7" p.4',manual_note:'Admission confirmée'});
 const payload=()=>({families:[{family_id:'A'}],filters:{year:'2023',region:'Occitanie'},traceability:{generated_at:'calculation-'+revision,data_updated_at:'data-'+revision,filters:{year:'2023',region:'Occitanie'}},milestone_timeline:{lanes:[{type:'CF',count:revision}]}});
 const result={set innerHTML(value){this.html=value;redraws++},html:''};
 const hub={querySelector:selector=>selector==='#sgResults'?result:null,querySelectorAll:()=>[]};
 const host={isConnected:true,innerHTML:'',prepend(){}};
 const document={
  addEventListener(type,fn){if(!listeners.has(type))listeners.set(type,[]);listeners.get(type).push(fn)},
  querySelector(selector){if(selector==='#sgAnnualHost')return host;if(selector==='.sgHub')return hub;if(selector==='#biLocalDecisionScope')return {};return fields.get(selector)||null},
  querySelectorAll(){return []},createElement(){return {append(){}}}
 };
 const context={document,console,URLSearchParams,CustomEvent:class{},esc:value=>String(value).replaceAll('&','&amp;').replaceAll('"','&quot;'),enc:encodeURIComponent,SIEGateModel:model,state:{view:'bi',biLens:'decisions',biFilters:{year:'2023',region:'Occitanie'},biData:payload()},
  modal(html){modals.push({html,revision:context.state.biData.traceability.data_updated_at});},closeModal(){},toast(){},
  API:{async json(method,url){calls.push(url);revision++;return {ok:true}},async call(url){calls.push(url);if(url.startsWith('/api/bi/regions'))return payload();if(url.startsWith('/api/sie-gate/overview'))return {records:[record()],summary:{couples:1}};if(url.startsWith('/api/sie-gate/steps'))return {steps:revision?[{id:1,device:'IP BOX',procedure_type:'CF',round_number:1,label:'Nouveau round',date:'2026-11-16'}]:[]};return {processes:[]}}},
  SIEGateAudit:{annualCsv(rows,options){exports.push({rows,options});return ''},download(){}},
  renderBIBody(data){context.state.biData=data},renderLearning(){learningRefreshes++},renderFamilyModal(){},openFamily:async(fid,tab)=>routes.push({fid,tab})
 };
 context.IPBox={extend(target,impl){const previous=context[target]||(()=>{});context[target]=(...args)=>impl(previous,...args)}};
 context.renderBI=async()=>{const data=await context.API.call('/api/bi/regions?'+new URLSearchParams(context.state.biFilters));context.renderBIBody(data)};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/sie_gate_refonte.js'),'utf8'),context);
 const fire=(type,button)=>{const event={target:{closest:selector=>selector==='[data-sg-action]'||selector==='[data-sg-filter]'||selector==='[data-sg-filter="query"]'?button:null},preventDefault(){},stopImmediatePropagation(){}};for(const fn of listeners.get(type)||[])fn(event)};
 const action=(name,extra={})=>fire('click',{dataset:{sgAction:name,sgId:'A',sgYear:'2023',sgDevice:'IP BOX',...extra}});
 const flush=async()=>{for(let n=0;n<8;n++)await new Promise(resolve=>setImmediate(resolve))};
 const field=(id,value)=>fields.set('#'+id,{value,focus(){}});
 return {context,calls,modals,exports,routes,action,fire,field,flush,learningRefreshes:()=>learningRefreshes,redraws:()=>redraws,async mount(){context.renderBIBody(payload());await flush()},export(){for(const fn of listeners.get('sie-gate-export-displayed')||[])fn({})}};
}

test('a second decision edit preserves its stored evidence reference',async()=>{
 const h=harness();await h.mount();h.action('edit-decision');
 assert.match(h.modals.at(-1).html,/id="sgEvidence" value="Document &quot;7&quot; p\.4"/);
});

test('saving a decision refreshes BI dates and keeps local decision criteria',async()=>{
 const h=harness();await h.mount();
 h.fire('input',{dataset:{sgFilter:'query'},value:'Alpha'});
 h.fire('change',{dataset:{sgFilter:'device'},value:'IP BOX'});
 h.action('bucket',{sgBucket:'accepte'});
 for(const [id,value] of Object.entries({sgDecision:'accepte',sgSubtype:'Admission',sgEvidence:'Document 7',sgNote:'Admission confirmée'}))h.field(id,value);
 h.action('save-decision');await h.flush();h.export();
 assert.equal(h.context.state.biData.traceability.data_updated_at,'data-1');
 assert.equal(h.exports.at(-1).options.scope.generated_at,'calculation-1');
 assert.deepEqual({...h.exports.at(-1).options.localFilters},{query:'Alpha',device:'IP BOX',status:'accepte'});
 assert.deepEqual({...h.context.state.biFilters},{year:'2023',region:'Occitanie'});
});

test('saving a round refreshes lane counts before reopening its updated modal',async()=>{
 const h=harness();await h.mount();
 const values={sgStepYear:'2023',sgStepType:'CF',sgRound:'1',sgStepLabel:'Nouveau round',sgStepDate:'2026-11-16',sgStepState:'ouverte',sgAxis:'Technique',sgQuestion:'Question',sgResponse:'',sgDocId:'',sgSourceId:'',sgStepNote:''};
 for(const [id,value] of Object.entries(values))h.field(id,value);
 h.action('save-step');await h.flush();
 assert.equal(h.context.state.biData.milestone_timeline.lanes[0].count,1);
 assert.match(h.modals.at(-1).html,/Nouveau round/);
 assert.equal(h.modals.at(-1).revision,'data-1');
});

test('query blur keeps the category button in place for the pending pointer click',async()=>{
 const h=harness();await h.mount();const query={dataset:{sgFilter:'query'},value:'Alpha'};
 h.fire('input',query);const before=h.redraws();h.fire('change',query);
 assert.equal(h.redraws(),before,'blur must not replace the metrics between pointerdown and click');
});

test('a decision saved from a family opens the edited family annual decisions',async()=>{
 const h=harness();await h.mount();h.context.state.view='family';h.context.state.currentFamily='STALE_FAMILY';
 for(const [id,value] of Object.entries({sgDecision:'accepte',sgSubtype:'Admission',sgEvidence:'Document 7',sgNote:'Validated'}))h.field(id,value);
 h.action('save-decision');await h.flush();
 assert.deepEqual(h.routes,[{fid:'A',tab:'decisions'}]);
 assert.ok(!h.calls.some(url=>url.startsWith('/api/bi/regions')));
});

test('a corrected tracker comment reloads its current family quality module',async()=>{
 const h=harness();await h.mount();h.context.state.view='family';h.context.state.currentFamily='A';h.field('sgSourceCorrected','New source reading');
 h.action('save-source',{source:'42'});await h.flush();
 assert.ok(h.calls.includes('/api/source-records/42/comment-correction'));
 assert.deepEqual(h.routes,[{fid:'A',tab:'quality'}]);
});

test('a corrected tracker comment refreshes BI when a previous family id remains in state',async()=>{
 const h=harness();await h.mount();h.context.state.currentFamily='OLD';h.field('sgSourceCorrected','New source reading');
 h.action('save-source',{source:'42'});await h.flush();
 assert.equal(h.context.state.biData.traceability.data_updated_at,'data-1');assert.equal(h.routes.length,0);
});

test('a corrected tracker comment refreshes active learning without opening an old family',async()=>{
 const h=harness();await h.mount();h.context.state.view='learning';h.context.state.currentFamily='OLD';h.field('sgSourceCorrected','New source reading');
 h.action('save-source',{source:'42'});await h.flush();
 assert.equal(h.learningRefreshes(),1);assert.equal(h.routes.length,0);
});
