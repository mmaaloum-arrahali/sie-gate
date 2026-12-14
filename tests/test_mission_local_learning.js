const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const local=require('../frontend/js/local_learning.js');
const initial={mode:'new',family_id:'',company:'Ma nouvelle société',region:'Grand Est',city:'Nancy',sie:'SIE Nancy',sector:'NAFRev2:62',activity:'NAFRev2:62.01Z',naf_version:'NAFRev2',procedure:'CF',year:'2024',years:['2023','2024'],scope_key:'draft-1'};
function deferred(){let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no});return {promise,resolve,reject}}
function filters(c){return Object.fromEntries(['region','city','sie','sector','activity','naf_version','procedure','year'].map(key=>[key,c[key]||'']))}
function result(c,axis,id){const f=filters(c);if(axis==='territory'){f.sector='';f.activity='';f.naf_version=''}else if(axis==='sector'){f.region='';f.city='';f.sie=''}return {cases:id?[{family_id:id,company:id,documents:[],motifs:[],years:['2024']}]:[],total:id?1:0,shown:id?1:0,filters:f,procedure:c.procedure,year:c.year,scope_type:'global',scope_value:''}}
function comparisons(c,tag='CURRENT'){return {context:{...filters(c),exclude:c.family_id||''},axes:{territory:result(c,'territory',tag+'-T'),sector:result(c,'sector',tag+'-S'),cross:result(c,'cross',tag+'-X')},cases:[],total:3,shown:3}}
function insights(c,tag='CURRENT'){return {scope:{type:'sie',value:c.sie,procedure:c.procedure,year:c.year,cross_filters:filters(c)},summary:{adverse_documented_families:1,distinct_themes:1},insights:[{theme:tag+' strict evidence',evidence:[{family_id:tag+'-X',company:tag+' strict evidence',fiscal_years:['2024'],documents:[]}]}],manager_validated_cards:[{id:7,title:'Approved observation',observation:'Connaissance',recommendation:'Recommandation'}],learning_candidates:[{id:9,theme:'Proposition',statement:'À relire'}]}}

test('mission filters keep all dossier criteria, the procedure and one explicit comparison exercise',()=>{
 assert.equal(typeof local.missionFilters,'function');
 assert.deepEqual(local.missionFilters(initial),filters(initial));
 assert.equal(local.missionFilters({...initial,year:'',years:['2023','2024']}).year,'');
 assert.equal(local.missionFilters({...initial,region:'À qualifier',sie:'Non localisé'}).region,'');
 assert.equal(local.missionFilters({...initial,region:'À qualifier',sie:'Non localisé'}).sie,'');
});
test('mission context echoes include the excluded dossier and cannot accept a broader or previous scope',()=>{
 assert.equal(typeof local.acceptsMissionContext,'function');
 const c={...initial,family_id:'SELF'};
 assert.equal(local.acceptsMissionContext(comparisons(c),c),true);
 for(const key of ['region','city','sie','sector','activity','naf_version','procedure','year','exclude']){const wrong=comparisons(c);wrong.context[key]='other';assert.equal(local.acceptsMissionContext(wrong,c),false,key)}
 const self=comparisons(c);self.axes.territory.cases.push({family_id:'SELF'});assert.equal(local.acceptsMissionContext(self,c),false);
});

function harness({context=initial,responses=[]}={}){
 const win=new Map(),dom=new Map(),calls=[],timers=new Map();let next=0,current={...context},panel=null,knowledge={suspended:true};
 const slots={comparison:{innerHTML:''},insights:{innerHTML:''},results:{innerHTML:''}};
 const form={company:{value:'Ma nouvelle société'},files:[{name:'pièce à conserver.pdf'}],summary:'Notes non enregistrées'};
 const brief={isConnected:true,querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){}};
 const slot={isConnected:true,append(node){panel=node;node.isConnected=true},contains(node){return panel===node}};
 const listen=(map,type,fn)=>{if(!map.has(type))map.set(type,[]);map.get(type).push(fn)};
 function makePanel(){return {className:'',dataset:{},isConnected:true,innerHTML:'',querySelector(selector){return selector==='[data-local-results]'?slots.results:selector==='[data-mission-comparables]'?slots.comparison:selector==='[data-mission-insights]'?slots.insights:null},remove(){this.isConnected=false;panel=null}}}
 const doc={querySelector(selector){return selector==='[data-mission-comparison-slot]'?slot:selector==='.localLearningPanel'?panel:selector==='.localLearningPanel [data-local-results]'?slots.results:selector==='#missionIntakeForm'?form:selector==='[data-mission-brief]'?brief:null},createElement:()=>makePanel(),addEventListener:(type,fn)=>listen(dom,type,fn)};
 const bot=[],chosen=[];
 const runtime={console,URLSearchParams,state:{view:context.procedure==='RPC'?'learning':'control',options:{}},document:doc,addEventListener:(type,fn)=>listen(win,type,fn),IPBox:{extend(){}},
  WorkspaceMissions:{missionContext:()=>current,patchMissionContext(patch){current={...current,...patch};dispatch(win,'sie:mission-brief-change',{detail:current})},chooseFamily(id){chosen.push(id)}},
  API:{call(url){calls.push(url);const request=responses.shift();assert.ok(request,'unexpected API call '+url);return Promise.resolve(request.promise||request)},invalidate(){}},
  SIEGateDiscovery:{attach(){return {refresh(){},retire(){},dispose(){},setCatalogues(){}}}},
  SIEGateReferences:{catalogues:async()=>[]},
  RPCKnowledgeContext:{suspend(){knowledge={...knowledge,suspended:true}},snapshot:()=>knowledge,async apply(c){knowledge={...c,suspended:false}}},
  SIEGateAssistant:{openForCases(data,c){bot.push({data,c})}},
  setTimeout(fn){const token=++next;timers.set(token,fn);return token},clearTimeout(token){timers.delete(token)}};
 runtime.window=runtime;
 for(const filename of ['comparable_cards','mission_comparison','local_learning'])vm.runInNewContext(fs.readFileSync(__dirname+'/../frontend/js/'+filename+'.js','utf8'),runtime);
 function dispatch(map,type,event){for(const fn of map.get(type)||[])fn(event)}
 return {runtime,calls,slots,form,bot,chosen,get panel(){return panel},get current(){return current},get knowledge(){return knowledge},
  announce(c=current){current=c;dispatch(win,'sie:mission-brief-change',{detail:c})},navigate(c={family_id:'OLD_PORTFOLIO',scope_key:'portfolio'}){dispatch(win,'sie:context-change',{detail:c})},
  flush(){const all=[...timers];timers.clear();for(const [,fn] of all)fn()},
  clickAxis(axis){const button={dataset:{missionComparisonAxis:axis}};dispatch(dom,'click',{target:{closest:s=>s==='[data-mission-comparison-axis]'?button:null}})},
  botClick(){const button={};dispatch(dom,'click',{target:{closest:s=>s==='[data-local-digibot]'?button:null}})},
 };
}
const settle=async()=>{await new Promise(setImmediate);await new Promise(setImmediate)};

test('the dossier brief is the source and comparisons mount after it without choosing a comparable',async()=>{
 const h=harness({responses:[insights(initial),comparisons(initial)]}),before=h.form;
 h.navigate();h.flush();await settle();
 assert.ok(h.panel,'comparison panel mounted in its dedicated slot');
 assert.equal(h.calls.length,2);assert.ok(h.calls.some(url=>url.startsWith('/api/mission-comparables?')));
 assert.ok(h.calls.every(url=>!url.startsWith('/api/local-context?')));
 for(const url of h.calls){const q=new URL('http://test'+url).searchParams;for(const key of ['region','city','sie','sector','activity','naf_version','procedure'])assert.equal(q.get(key),initial[key]);assert.equal(q.get(url.startsWith('/api/learning')?'fiscal_year':'year'),'2024')}
 assert.match(h.slots.comparison.innerHTML,/CURRENT-S/);assert.match(h.slots.insights.innerHTML,/CURRENT strict evidence/);
 assert.doesNotMatch(h.slots.comparison.innerHTML,/data-exploration-family/);
 assert.match(h.slots.insights.innerHTML,/data-local-revise="7"/);assert.match(h.slots.insights.innerHTML,/data-action="review-learning"/);
 assert.equal(h.form,before);assert.equal(h.form.files[0].name,'pièce à conserver.pdf');assert.equal(h.form.company.value,'Ma nouvelle société');assert.deepEqual(h.chosen,[]);
});

test('changing axes replaces only comparables and sends the selected axis to DigiBot',async()=>{
 const h=harness({responses:[insights(initial),comparisons(initial)]});h.announce();h.flush();await settle();
 const evidence=h.slots.insights.innerHTML,requests=h.calls.length,form=h.form;
 h.clickAxis('territory');
 assert.match(h.slots.comparison.innerHTML,/CURRENT-T/);assert.doesNotMatch(h.slots.comparison.innerHTML,/CURRENT-X/);
 assert.equal(h.slots.insights.innerHTML,evidence);assert.equal(h.calls.length,requests);assert.equal(h.form,form);
 h.botClick();assert.equal(h.bot.length,1);assert.equal(h.bot[0].data.cases[0].family_id,'CURRENT-T');
});

test('a pending earlier scope cannot overwrite results after the dossier criteria change',async()=>{
 const oldInsights=deferred(),oldCases=deferred(),next={...initial,city:'Metz',sie:'',scope_key:'draft-2'};
 const scopedInsights={...insights(next,'NEW'),scope:{...insights(next).scope,type:'city',value:'Metz'}};
 const h=harness({responses:[oldInsights,oldCases,scopedInsights,comparisons(next,'NEW')]});
 h.announce();h.flush();h.announce(next);
 h.botClick();assert.equal(h.bot.length,0,'old cases are retired before the debounce');
 h.flush();await settle();oldInsights.resolve(insights(initial,'OLD'));oldCases.resolve(comparisons(initial,'OLD'));await settle();
 assert.match(h.slots.comparison.innerHTML,/NEW-S/);assert.doesNotMatch(h.slots.comparison.innerHTML,/OLD-/);assert.match(h.slots.insights.innerHTML,/NEW strict evidence/);
});

test('missing geography and activity prompt for a criterion without querying the portfolio',async()=>{
 const blank={...initial,region:'',city:'',sie:'',sector:'',activity:'',naf_version:'NAFRev2'};
 const h=harness({context:blank});h.announce();h.flush();await settle();
 assert.equal(h.calls.length,0);assert.match(h.slots.comparison.innerHTML,/Renseignez l’activité/);assert.equal(h.knowledge.suspended,true);
});

test('existing dossiers wait for their workspace context and exclude themselves in the final query',async()=>{
 const c={...initial,mode:'existing',family_id:'SELF',loading:true},ready={...c,loading:false};
 const h=harness({context:c,responses:[insights(ready),comparisons(ready)]});h.announce();h.flush();await settle();assert.equal(h.calls.length,0);
 h.announce(ready);h.flush();await settle();
 const q=new URL('http://test'+h.calls.find(url=>url.startsWith('/api/mission-comparables'))).searchParams;assert.equal(q.get('exclude'),'SELF');
});

test('a response that echoes a different dossier scope never reaches the comparables or DigiBot',async()=>{
 const wrong=comparisons({...initial,year:'2022'},'WRONG'),h=harness({responses:[insights(initial),wrong]});h.announce();h.flush();await settle();
 assert.doesNotMatch(h.slots.comparison.innerHTML,/WRONG-/);h.botClick();assert.equal(h.bot.length,0);
 assert.match(h.slots.results.innerHTML+h.slots.comparison.innerHTML,/data-local-failure="update"/);
});
