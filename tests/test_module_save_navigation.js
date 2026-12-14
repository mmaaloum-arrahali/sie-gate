const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');

function fixture(){
 const elements=new Map(),listeners=[],routes=[],writes=[],reads=[];
 const workspace={id:'F1',company_display:'Fixture',finance:{years:[{fiscal_year:'2024',is_gain_claimed:100}]},cases:[{id:'CASE17',document_type:'Decision',doc_date:'2024-02-03'}],events:[{id:21,event_type:'controle_fiscal',summary:'Existing step'}],motifs:[{id:17,category:'Nexus',submotive:'Actif',importance:'Principal',pages:'4-5',fact:'Existing fact',reading_note:'Existing note',human_status:'confirmed'}]};
 const candidate={id:19,status:'validated',scope_type:'sie',scope_value:'SIE Alpha',theme:'Nexus',submotive:'Actif',statement:'Published statement',action:'Published action',why_it_matters:'Published limit',support_case_ids:'CASE17,CASE18',support_family_ids:'F1,F2'};
 const element=selector=>{if(!elements.has(selector))elements.set(selector,{value:selector==='#moAxis'?'':'42',closest(){return {previousElementSibling:{querySelectorAll:()=>[]}}},classList:{add(){},remove(){},toggle(){}},addEventListener(){},scrollTo(){},scrollIntoView(){}});return elements.get(selector)};
 const context={console,encodeURIComponent,Intl,Map,Set,Promise,setTimeout,clearTimeout,setInterval,confirm:()=>true,
  document:{querySelector:element,querySelectorAll:()=>[],addEventListener(type,fn){if(type==='click')listeners.push(fn)}},
  addEventListener(){},API:{profile:()=>({role:'consultant'}),call:async(url,opt={})=>{
   reads.push(url);
   if(url==='/api/session')return new Promise(()=>{});
   if(opt.method){writes.push({url,payload:JSON.parse(opt.body)});return {}}
   if(url.endsWith('/editor'))return {family:{company_display:'Fixture',user_comments:'Existing'},years:[{fiscal_year:'2024'}],notes:[{id:7,text:'Note',fiscal_year:'2024'}]};
   if(url==='/api/source-records/8')return {comments:'Original',comments_display:'Corrected'};
   if(url==='/api/options')return {themes:['Nexus','Nature des revenus'],families:[{id:'F1',company_display:'Fixture'}]};
   if(url==='/api/cases/CASE17')return {id:'CASE17',family_id:'F1',company:'Fixture',procedure_type:'controle_fiscal'};
   if(url==='/api/learning/19')return {...candidate};
   if(url==='/api/learning/20')return {...candidate,id:20,status:'draft',statement:'Revised statement'};
   return workspace;
  },json:async(method,url,payload)=>{writes.push({url,payload});return url==='/api/learning/propose'?{id:20}:{}}},
  // The participant editor is a separate module; navigation tests stub that boundary.
  SIEGateParticipants:{stageEditorHTML:()=>'',bindStageEditor(){},stageEditorValues:()=>({})},
  IPBox:{extend(){}},modalHtml:''};
 context.window=context;vm.createContext(context);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../frontend/js/app.js'),'utf8'),context);
 // Network and page rendering are boundaries: retain the real forms, delegated actions and callbacks.
 context.openFamily=async(fid,tab)=>routes.push({fid,tab});
 context.renderFamilyModal=()=>{};
 context.modal=html=>{context.modalHtml=html};context.toast=()=>{};
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../frontend/js/case_comments.js'),'utf8'),context);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../frontend/js/workspace_editor.js'),'utf8'),context);
 const editor=async(action,extra={})=>{
  const button={dataset:{editorAction:action,fid:'F1',...extra}};
  const event={target:{closest:selector=>selector==='[data-editor-action]'?button:null},preventDefault(){},stopPropagation(){}};
  for(const fn of listeners)await fn(event);
 };
 const action=async(name,extra={})=>{
  const button={dataset:{action:name,...extra}};
  const event={target:{closest:selector=>selector==='[data-action]'?button:null},preventDefault(){},stopPropagation(){}};
  for(const fn of listeners)await fn(event);
 };
 const flush=async()=>{for(let n=0;n<4;n++)await new Promise(resolve=>setImmediate(resolve))};
 return {context,element,routes,writes,reads,workspace,editor,action,flush};
}

test('saving finance returns to the annual decisions containing the edited amount',async()=>{
 const f=fixture();await f.context.editFinance('F1','2024');
 await f.element('#saveFinance').onclick();
 assert.equal(f.writes[0].url,'/api/families/F1/finance/2024');
 assert.equal(f.writes[0].payload.is_gain_claimed,'42');
 assert.equal(f.routes.at(-1).tab,'decisions');
});

for(const [action,extra,save] of [
 ['new-note',{},'#editorSaveNote'],['edit-note',{note:'7'},'#editorSaveNote'],
 ['edit-family-comment',{},'#saveFamilyComment'],['edit-source-comment',{source:'8'},'#saveSourceComment']
])test(`${action} saves and returns to quality where the correction is visible`,async()=>{
 const f=fixture();await f.editor(action,extra);await f.element(save).onclick();
 assert.equal(f.writes.length,1);assert.equal(f.routes.at(-1).tab,'quality');
});

for(const [action,extra] of [['new-note',{}],['edit-family-comment',{}],['edit-source-comment',{source:'8'}]])
 test(`${action} cancel returns to quality without writing`,async()=>{
  const f=fixture();await f.editor(action,extra);
  const cancel=f.context.modalHtml.match(/data-editor-action="([^"]+)"[^>]*>Annuler/);
  assert.ok(cancel,'form exposes a cancel action');await f.editor(cancel[1]);
  assert.equal(f.writes.length,0);assert.equal(f.routes.at(-1)?.tab,'quality');
 });

test('cancelling creation of an exercise returns to decisions without writing',async()=>{
 const f=fixture();await f.editor('new-year');
 const cancel=f.context.modalHtml.match(/data-editor-action="([^"]+)"[^>]*>Annuler/);
 await f.editor(cancel[1]);assert.equal(f.writes.length,0);assert.equal(f.routes.at(-1)?.tab,'decisions');
});

test('editing a motif saves its exact fields and returns to that family analysis',async()=>{
 const f=fixture();await f.context.editMotif(17,'F1');
 const fields={moCat:'Nexus',moSub:'Lien actif R&D',moImp:'Subsidiaire',moPages:'4-6',moFact:'Corrected fact',moNote:'Consultant note',moStatus:'confirmed',moAxis:''};
 for(const [id,value] of Object.entries(fields))f.element('#'+id).value=value;
 await f.element('#saveMotif').onclick();
 assert.deepEqual(JSON.parse(JSON.stringify(f.writes)),[{url:'/api/motifs/17/update',payload:{category:'Nexus',submotive:'Lien actif R&D',importance:'Subsidiaire',pages:'4-6',fact:'Corrected fact',reading_note:'Consultant note',human_status:'confirmed',rejection_axis:''}}]);
 assert.deepEqual(f.routes.at(-1),{fid:'F1',tab:'analysis'});
});

test('cancelling motif correction opens analysis without a write',async()=>{
 const f=fixture();await f.context.editMotif(17,'F1');
 const cancel=f.context.modalHtml.match(/data-action="([^"]+)" data-id="([^"]+)" data-tab="([^"]+)">Annuler/);
 assert.ok(cancel);await f.action(cancel[1],{id:cancel[2],tab:cancel[3]});
 assert.equal(f.writes.length,0);assert.deepEqual(f.routes.at(-1),{fid:'F1',tab:'analysis'});
});

test('editing an older duplicate saves its exact raw motif while the displayed canonical observation remains intact',async()=>{
 const f=fixture();f.workspace.motifs=[{id:102,category:'Nexus',fact:'Canonical observation',human_status:'confirmed'}];f.workspace.raw_motifs=[{id:101,category:'Nexus',submotive:'Original source',fact:'Older source observation',reading_note:'Original note',human_status:'confirmed'}];
 await f.context.editMotif(101,'F1');
 assert.match(f.context.modalHtml,/Older source observation/);assert.doesNotMatch(f.context.modalHtml,/Canonical observation/);
 f.element('#moFact').value='Corrected original source';await f.element('#saveMotif').onclick();
 assert.equal(f.writes.length,1);assert.equal(f.writes[0].url,'/api/motifs/101/update');assert.equal(f.writes[0].payload.fact,'Corrected original source');
 assert.equal(f.workspace.motifs[0].id,102);assert.equal(f.workspace.motifs[0].fact,'Canonical observation');assert.deepEqual(f.routes.at(-1),{fid:'F1',tab:'analysis'});
});

test('cancelling a source case correction returns to documents without a write',async()=>{
 const f=fixture();await f.context.editCase('CASE17','F1');
 const cancel=f.context.modalHtml.match(/data-action="([^"]+)" data-id="([^"]+)" data-tab="([^"]+)">Annuler/);
 assert.ok(cancel);await f.action(cancel[1],{id:cancel[2],tab:cancel[3]});
 assert.equal(f.writes.length,0);assert.deepEqual(f.routes.at(-1),{fid:'F1',tab:'documents'});
});

for(const [form,args,button,url,tab] of [
 ['addEventForm',['F1'],'#saveEvent','/api/families/F1/events','case'],
 ['editEvent',[21,'F1'],'#saveEvent','/api/events/21/update','case'],
 ['addMotifForm',['F1'],'#saveMotif','/api/families/F1/motifs','analysis']
])test(`${form} saves and opens the module containing the change`,async()=>{
 const f=fixture();await f.context[form](...args);await f.element(button).onclick();
 assert.equal(f.writes[0].url,url);assert.deepEqual(f.routes.at(-1),{fid:'F1',tab});
});

test('consultants can edit a published learning as a new draft revision',async()=>{
 const f=fixture();f.context.openLearningReview(19);await f.flush();
 assert.doesNotMatch(f.context.modalHtml,/readonly/);
 assert.match(f.context.modalHtml,/data-action="save-learning-revision" data-id="19"/);
 assert.doesNotMatch(f.context.modalHtml,/data-action="submit-learning"/);
 for(const [id,value] of Object.entries({lrStatement:'Revised statement',lrAction:'Revised action',lrWhy:'Revised limits',lrNote:'Document 7 p.4'}))f.element('#'+id).value=value;
 await f.action('save-learning-revision',{id:'19'});await f.flush();
 assert.equal(f.writes.length,1);assert.equal(f.writes[0].url,'/api/learning/propose');
 const payload=f.writes[0].payload;
 assert.equal(payload.candidate_type,'human_revision');assert.equal(payload.scope_type,'sie');assert.equal(payload.scope_value,'SIE Alpha');assert.equal(payload.theme,'Nexus');
 assert.equal(payload.support_case_ids,'CASE17,CASE18');assert.equal(payload.support_family_ids,'F1,F2');
 assert.equal(payload.statement,'Revised statement');assert.equal(payload.action,'Revised action');assert.equal(payload.why_it_matters,'Revised limits');assert.match(payload.review_note,/#19/);assert.match(payload.review_note,/Document 7 p\.4/);
 assert.equal(f.reads.filter(url=>url==='/api/learning/19').length,2,'revision uses a freshly loaded original scope');
 assert.ok(f.reads.includes('/api/learning/20'),'the returned draft opens for further review');
 assert.match(f.context.modalHtml,/data-action="submit-learning" data-id="20"/);
});
