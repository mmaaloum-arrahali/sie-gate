const assert=require('node:assert/strict');
const {consolidateConsecutive,renderTimeline,evidenceTier,renderSourceRecord,knowledgeBrief}=require('../frontend/js/timeline_learning_clarity.js');
const ev=(id,date,title,text)=>({id,event_date:date,stage_code_canonical:title,summary_clean:text,fiscal_years:'2023 2024',actor:'Inspecteur',documents:[]});
const originals=[
 ev(1,'2026-01-20','OC','Premier rendez-vous'),
 ev(2,'2026-03-04','OC','Compléments communiqués'),
 ev(3,'2026-03-13','OC','Question sur le calcul des revenus'),
 ev(4,'2026-04-03','OC','Appel administration'),
 ev(5,'2026-06-05','OC','Rendez-vous de fin de contrôle'),
 ev(6,'2026-06-18','PR','Proposition de rectification reçue'),
 ev(7,'2026-08-17','OC','Réponse à la PR envoyée'),
];
const grouped=consolidateConsecutive(originals,e=>e.stage_code_canonical,()=> 'Contrôle fiscal');
assert.equal(grouped.length,3,'Same phase and title are consolidated, but a PR splits the chronological run');
assert.deepEqual(grouped.map(g=>g.events.length),[5,1,1]);
assert.equal(grouped.flatMap(g=>g.events).length,7,'No factual events are discarded');
assert.equal(grouped[0].events[2].summary_clean,'Question sur le calcul des revenus');
const cases=originals.concat(ev(8,'2026-09-01','OC','Observations pour une autre phase'));
const groupedPerPhase=consolidateConsecutive(cases,e=>e.stage_code_canonical,e=>e.id===8?'Autre procédure':'Contrôle fiscal');
assert.equal(groupedPerPhase.length,4,'Matching stage names must not be joined across different processes');
const t={years:['2023','2024'],process_ids:['cf']};
const f={id:'EXAMPLE',journeys:{processes:[{id:'cf',type:'CF',short_label:'CF',events:originals}]}};
const html=renderTimeline(f,t,{
 threadProcesses:(f,t)=>f.journeys.processes,
 uniqueYearEvents:x=>x,
 eventUiLabel:e=>e.stage_code_canonical==='OC'?'Observations contribuable (OC)':'Proposition de rectification (PR)',
 processPhaseName:()=> 'Contrôle fiscal',processTypeTone:()=> 'blue',yearTokens:v=>v.split(' '),
 badge:(v)=>`<span>${v}</span>`,dateFr:v=>v,threadMotifHtml:()=>'',documentLink:()=>''
});
assert.equal((html.match(/class="compactStepGroup"/g)||[]).length,2,'Returning to an earlier stage keeps all its rounds in one block');
assert.equal((html.match(/data-action="edit-event"/g)||[]).length,7,'Every event keeps its own edit action');
assert.equal((html.match(/data-action="upload-event"/g)||[]).length,7,'Every event keeps its document-attachment action');
assert.match(html,/Rendez-vous de fin de contrôle/);
assert.match(html,/Question sur le calcul des revenus/);
assert.match(html,/Réponse à la PR envoyée/);
const knowledge={diagnostics:{documented_families:14,final_adverse_families:2},items:[{theme:'Nexus',support_families:2,final_families:1,primary_families:1,located_proof_families:1,evidence:[{company:'SAS TEST',family_id:'FAM_1',source:'Decision.pdf',page:2,fact:'La dépense litigieuse est écartée.',proof_located:true}],gaps:[{label:'Justificatif manquant',count:1,families:['FAM_1']}]}]};
const kb=knowledgeBrief(knowledge);
assert.match(kb,/Ce qu’il faut retenir/);assert.match(kb,/Décision administrative documentée/);assert.match(kb,/SAS TEST/);assert.match(kb,/preuve/);
assert.doesNotMatch(kb,/100% de rejets/);
console.log('OK 12 assertions : regroupement chronologique, conservation des corrections et preuves, connaissances compactes');

// Integration: the loaded script must replace the global timeline renderer,
// including helpers defined with const instead of window properties.
const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const mock={console,document:{querySelector:()=>null},module:undefined};mock.window=mock;
vm.createContext(mock);
vm.runInContext(`
const badge=(v)=>'<span>'+v+'</span>';
const state={view:'family'};
const IPBox={extend(t,impl,o){const prev=window[t];window[t]=(o&&o.mode==='replace')?impl:function(...a){return impl.call(this,prev,...a)}}};
function threadTimelineHtml(){return 'old-renderer'}
function renderLearning(){return Promise.resolve()}
function threadProcesses(f,t){return f.journeys.processes}
function uniqueYearEvents(e){return e}
function eventUiLabel(e){return e.stage_code_canonical==='OC'?'Observations contribuable (OC)':'Proposition de rectification (PR)'}
function processPhaseName(){return 'Contrôle fiscal'}
function processTypeTone(){return 'blue'}
function yearTokens(v){return v.split(' ')}
function dateFr(v){return v}
function threadMotifHtml(){return ''}
function documentLink(){return ''}
`,mock);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../frontend/js/process_paths.js'),'utf8'),mock);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../frontend/js/timeline_learning_clarity.js'),'utf8'),mock);
const rendered=vm.runInContext('threadTimelineHtml',mock)(f,t);
assert.match(rendered,/compactStepGroup/,'The actual application timeline function is overridden');
assert.ok(!rendered.includes('old-renderer'));
console.log('OK integration globale : renderer compact réellement installé');

// A source attachment must not silently promote a tracker statement to documentary proof.
const proofApi={threadProcesses:f=>f.journeys.processes,uniqueYearEvents:x=>x,eventUiLabel:e=>e.stage_code_canonical,
 processPhaseName:()=> 'Contrôle fiscal',processTypeTone:()=> 'blue',yearTokens:v=>(String(v||'').match(/20\d{2}/g)||[]),
 badge:v=>`<span>${v}</span>`,dateFr:v=>v,threadMotifHtml:()=>'',documentLink:(id,pages,label)=>`<button data-action="view-document" data-id="${id}">${label}</button>`};
// Same labels and years do not make two procedural instances the same stage.
const separateInstances={id:'ROUNDS',journeys:{processes:[
 {id:'rpc-first',type:'RPC',events:[
  {...ev(101,'2026-01-01','rpc_decision','Premier rejet'),raw_event_ids:[101,111],documents:[{id:201}]},
  ev(102,'2026-02-01','rpc_instruction','Contre-arguments'),
  {...ev(103,'2026-03-01','rpc_decision','Rejet après réexamen'),documents:[{id:203}]}
 ]},
 {id:'rpc-second',type:'RPC',events:[{...ev(104,'2026-01-01','rpc_decision','Décision d’une autre instance'),documents:[{id:204}]}]},
 {id:'dic',type:'DIC',events:[ev(105,'2026-04-01','dic_project_rejection','Projet de rejet DIC'),ev(106,'2026-04-10','dic_project_response','Réponse au projet DIC')]}
]}};
const roundsHtml=renderTimeline(separateInstances,{years:['2023','2024']},proofApi);
const stageBlocks=roundsHtml.split('<details class="compactStepGroup"').slice(1);
assert.equal(stageBlocks.length,4,'Two RPC instances stay independent; DIC response joins its proposed rejection');
const firstDecision=stageBlocks.find(block=>block.includes('Premier rejet'));
assert.match(firstDecision,/Rejet après réexamen/);
for(const id of [101,103,111])assert.ok(firstDecision.includes('&quot;'+id+'&quot;'),'Raw event navigation remains available');
assert.doesNotMatch(firstDecision,/Décision d’une autre instance/);
assert.match(stageBlocks.find(block=>block.includes('Projet de rejet DIC')),/Réponse au projet DIC/);
assert.equal((roundsHtml.match(/data-action="edit-event"/g)||[]).length,6);
for(const id of [201,203,204])assert.match(roundsHtml,new RegExp('data-action="view-document" data-id="'+id+'"'));
const proofEvents=[
 {...ev(11,'2026-03-02','cf_start','Origine documentaire'),source_tier:'decision_admin',documents:[{id:9,filename:'Decision.pdf',fiscal_years:'2023'}]},
 {...ev(12,'2026-03-03','cf_proposal','Correction conservée'),source_tier:'tracker_priority',human_corrected:true,source_record_ids:[42],date_conflict:true,date_variants:['2026-03-01','2026-03-03']},
 {...ev(13,'','cf_final','Repère financier'),source_tier:'financial_reconciliation',synthetic_anchor:true,financial_anchor:true,fiscal_years:''},
 {...ev(14,'2026-03-04','cf_reply','Suivi avec pièce jointe'),source_tier:'tracker_priority',documents:[{id:10,filename:'Annexe.pdf'}]}
];
const proofHtml=renderTimeline({id:'PROOF',journeys:{processes:[{type:'CF',events:proofEvents}]}},{years:['2023','2024']},proofApi);
assert.equal(evidenceTier(proofEvents[3]).kind,'tracking','Attaching an annex to a tracker event does not change its evidentiary origin');
assert.equal(evidenceTier({...proofEvents[0],synthetic_anchor:true}).kind,'to_confirm','A synthetic anchor stays unobserved even if a document becomes attached');
assert.match(proofHtml,/data-evidence="document"/,'Document-derived evidence is identifiable in the rendered milestone');
assert.match(proofHtml,/Correction humaine/,'Human correction stays visible alongside tracker origin');
assert.match(proofHtml,/data-evidence="tracking"/,'Attaching a PDF does not validate the tracker statement');
assert.match(proofHtml,/data-evidence="to_confirm"/,'Synthetic financial anchors remain unconfirmed');
assert.match(proofHtml,/Dates sources divergentes/);
assert.match(proofHtml,/2026-03-01/);
assert.match(proofHtml,/Exercice non rattaché/);
const docScopeEvent={...proofEvents[0],fiscal_years:'',documents:[{id:9,fiscal_years:'2021'}]};
const docScopeHtml=renderTimeline({id:'SCOPE',journeys:{processes:[{type:'CF',events:[docScopeEvent]}]}},{years:['2021']},proofApi);
assert.match(docScopeHtml,/Exercices de la pièce · 2021 · rattachement du jalon à vérifier/);
assert.match(proofHtml,/data-action="timeline-open-source" data-id="42"/,'Tracker source record is accessible directly');
assert.match(proofHtml,/data-action="view-document" data-id="9"/,'Document evidence is directly accessible');
assert.equal(consolidateConsecutive(proofEvents,e=>e.stage_code_canonical,()=> 'CF').at(-1).events[0].id,13,'Undated anchors follow dated history');
const sourceHtml=renderSourceRecord({id:42,company:'Société <test>',source_sheet:'Suivi',source_row:8,comments:'Original conservé',comments_display:'Correction humaine'});
assert.match(sourceHtml,/Original conservé/);
assert.match(sourceHtml,/Correction humaine/);
assert.match(sourceHtml,/Société &lt;test&gt;/,'Source data is escaped before display');
assert.match(sourceHtml,/data-editor-action="edit-source-comment" data-source="42"/,'The consultant can correct the comment');
assert.doesNotMatch(sourceHtml,/source-records\/42\/file/,'A comment does not present its spreadsheet as documentary proof');

// Exercise the real BI renderer and registered click handler with controlled scope data.
const biHandlers=[],biContext={console,state:{},IPBox:{extend(){}},document:{addEventListener:(type,fn)=>{if(type==='click')biHandlers.push(fn)}},esc:v=>String(v??'').replace(/[<>"&]/g,c=>({'<':'&lt;','>':'&gt;','"':'&quot;','&':'&amp;'}[c])),modal:html=>{biContext.dialog=html}};
vm.createContext(biContext);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../frontend/js/bi.js'),'utf8'),biContext);
const scope={families:[{family_id:'A',company:'Observé'},{family_id:'B',company:'Suivi seul'}],milestone_timeline:{scope_count:2,lanes:[{type:'CF',label:'CF',count:2,scope_count:2,definition:'Voie identifiée, avec ou sans jalon.',family_ids:['A','B'],observed_count:1,observed_family_ids:['A'],unobserved_count:1,unobserved_family_ids:['B'],stages:[{code:'cf_start',label:'Ouverture',count:1,denominator:2,kind:'observed',family_ids:['A'],definition:'Un événement observé.'}]}]}};
biContext.state.biData=scope;
const biHtml=biContext.biMilestoneTimeline(scope);
assert.match(biHtml,/1\s*\/\s*2/,'Milestone numerator uses the identified lane as denominator');
assert.match(biHtml,/Voie identifiée/);
assert.match(biHtml,/data-bi-subset="unobserved"/,'Unobserved lane families can be inspected directly');
const click=dataset=>biHandlers[0]({target:{closest:()=>({dataset})}});
click({biTimeline:'CF',biSubset:'unobserved'});
assert.match(biContext.dialog,/Suivi seul/);
assert.doesNotMatch(biContext.dialog,/Observé/,'The unobserved selector must not open observed families');
click({biTimeline:'CF',biStage:'cf_start'});
assert.match(biContext.dialog,/Observé/);
assert.doesNotMatch(biContext.dialog,/Suivi seul/,'The milestone selector opens exactly its source families');
console.log('OK audit timeline: evidence, uncertainty, direct sources, lane denominators and click subsets');
