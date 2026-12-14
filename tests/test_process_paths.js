const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),file=__dirname+'/../frontend/js/process_paths.js';
const paths=fs.existsSync(file)?require(file):{};

test('les trois variantes girondines partagent une direction et conservent leur division',()=>{
 const {dossierRoster,administrationHtml}=require('../frontend/js/dossier_participants.js');
 const labels=['DRFIP Nouvelle Aquitaine','DRFIP Nouvelle Acquitaine Et Gironde Division Aff Jur',
  'DRFIP NOUVELLE AQUITAINE ET GIRONDE','TA Bordeaux'];
 const items=dossierRoster({journeys:{processes:[{events:labels.map((source_administration,id)=>({id,source_administration}))}]}});
 assert.equal(items.length,2);
 assert.equal(items[0].occurrences.length,3);
 assert.deepEqual(items[0].units,['Division des affaires juridiques']);
 assert.equal(administrationHtml(items),'<li><b>DRFIP Nouvelle-Aquitaine et Gironde</b><div class="actorUnitTags"><span>Division des affaires juridiques</span></div></li><li><b>TA Bordeaux</b></li>');
});

test('les variantes de Marseille se regroupent et le contact conserve son service et sa page',()=>{
 const {dossierRoster,rosterHtml}=require('../frontend/js/dossier_participants.js');
 const f={derived_sie:'SIE Marseille République',tribunal:'TA Marseille',
  journeys:{processes:[{events:['MARSEILLE REPUBLIQUE','SIE MARSEILLE REPUBLIQUE','Tribunal administratif de Marseille'].map((source_administration,id)=>({id,source_administration}))}]},
  contact_mentions:[{document_id:262,page_no:1,name:'Eric Diaz',service:'Pôle juridictionnel administratif'}]};
 const roster=dossierRoster(f);
 assert.equal(roster.filter(a=>a.kind==='sie').length,1);
 assert.equal(roster.filter(a=>a.kind==='tribunal').length,1);
 assert.match(rosterHtml(f,(id,page)=>'source-'+id+'-'+page),/Eric Diaz<\/strong> → Pôle juridictionnel administratif.*source-262-1/);
});

test('un intervenant et une note commune ne sont affichés qu’une fois par parcours',()=>{
 const {rosterHtml}=require('../frontend/js/dossier_participants.js');
 const stage={id:1,stage_label:'Décision',participants:{inspectors:['Alice Martin'],entities:[{kind:'sie',name:'SIE Nantes'}],document_id:3,page_ref:'2',note:'Demande reçue',status:'documented'}};
 const html=rosterHtml({documents:[{id:3}],journeys:{processes:[{label:'RPC',events:[stage,{...stage,id:2},{...stage,id:3,event_date:'2026-08-01'}]}]}},()=>'<button>PDF</button>');
 for(const name of ['Alice Martin','SIE Nantes'])assert.equal(html.split('<strong>'+name+'</strong>').length-1,1);
 assert.equal(html.split('Demande reçue').length-1,2);
 assert.match(html,/Étapes et sources \(2\)/);
});
test('the roster keeps all assigned people and services with their own year and source',()=>{
 const {dossierRoster,rosterHtml}=require('../frontend/js/dossier_participants.js');
 const event={id:5,fiscal_years:'2023',participants:{inspectors:['Alice Dupont','Béatrice Martin'],entities:[{kind:'brigade',name:'2e brigade'}],document_id:19,page_ref:'2',status:'documented'}};
 const f={inspectors:['Alice Dupont'],events:[event],journeys:{processes:[{years:['2021','2023'],events:[event]}]},documents:[{id:19}]};
 const roster=dossierRoster(f);
 assert.deepEqual(roster.map(x=>x.name),['Alice Dupont','Béatrice Martin','2e brigade']);
 assert.deepEqual(roster[0].occurrences[0].years,['2023']);
 assert.equal(roster[0].occurrences.length,1);
 assert.match(rosterHtml(f,(id,page)=>`pièce-${id}-${page}`),/Béatrice Martin.*pièce-19-2/);
});

test('CF and RPC stages have separate phase trees with each known stage exactly once',()=>{
 assert.equal(typeof paths.phaseFor,'function');
 assert.equal(paths.phaseFor('CF','cf_rh1').id,'appeals');
 assert.equal(paths.phaseFor('CF','cf_observations').id,'dialogue');
 assert.equal(paths.phaseFor('RPC','rpc_preparation').id,'preparation');
 assert.equal(paths.phaseFor('RPC','rpc_filed').id,'filing');
 assert.equal(paths.phaseFor('RPC','cf_proposal').id,'other');
 for(const groups of Object.values(paths.definitions)){
  const codes=groups.flatMap(g=>g.stages);assert.equal(new Set(codes).size,codes.length);
 }
});

test('a process outline preserves unknown stages, repeated rounds and independent processes',()=>{
 const processes=[{id:'CF-1',type:'CF',years:['2023'],events:[{id:1,stage_code_canonical:'cf_request'},{id:2,stage_code_canonical:'cf_request'},{id:3,stage_code_canonical:'custom_round'}]},
 {id:'RPC-1',type:'RPC',years:['2024'],events:[{id:4,stage_code_canonical:'rpc_filed'}]}];
 const tree=paths.outline(processes);
 assert.equal(tree.length,2);assert.equal(tree[0].groups.flatMap(g=>g.events).length,3);
 assert.ok(tree[0].groups.some(g=>g.id==='other'));
 assert.ok(tree[1].groups.every(g=>g.events.every(e=>e.id===4)));
});

test('the procedure recap promotes a sourced outcome, while unverified follow-up stays discoverable',()=>{
 const p={type:'CF',years:['2023'],events:[
  {id:16,event_type:'suivi',stage_code_canonical:'cf_rh2',source_tier:'tracker_priority',summary:'Rapport CIR',event_date:'2026-02-09'},
  {id:24,event_type:'recours_hierarchique_1',stage_code_canonical:'cf_rh1',event_date:'2026-06-25',participants:{inspectors:['Pierre P.'],status:'documented',document_id:253},summary:'Compte rendu RH1'},
  {id:29,event_type:'recours_hierarchique_2',stage_code_canonical:'cf_rh2',event_date:'2026-10-22',historical_fact:{status:'documented',outcome:'abandon',document_id:238,page_ref:'2',note:'Abandon intégral des rehaussements contestés.'}},
  {id:30,stage_code_canonical:'cf_final',event_date:'2026-11-01',historical_fact:{status:'reported',outcome:'maintain',note:'Retour à confirmer.'}}
 ]};
 const html=paths.treeHtml([p],(id,page)=>`source-${id}-page-${page}`);
 assert.match(html,/processPathDecision.*Position après RH2.*Abandon intégral.*source-238-page-2/);
 assert.match(html,/Recours hiérarchique RH1.*Pierre P\./);
 assert.match(html,/Échanges et repères à vérifier.*Repère de suivi.*Rapport CIR/);
 assert.equal((html.match(/class="processPathDecision"/g)||[]).length,1);
 assert.equal(paths.outline([p])[0].groups.find(g=>g.id==='appeals').events.length,2);
});

test('a sourced RPC decision leads its own instance and never takes the outcome of an earlier act',()=>{
 const events=[
  {id:10,stage_code_canonical:'rpc_filed',event_date:'2024-12-31',source_tier:'taxpayer_submission',documents:[{id:219,case_id:'request'}]},
  {id:11,stage_code_canonical:'rpc_decision',event_date:'2025-06-20',source_tier:'decision_admin',summary:'Rejet de la réclamation sur l’historique d’option.',documents:[{id:209,case_id:'decision',doc_date:'2025-06-20'}]}
 ];
 const draft={type:'RPC',years:['2021','2022','2023'],events:[{id:12,stage_code_canonical:'rpc_filed',summary:'Envoi de la réclamation suivante'}]};
 const html=paths.treeHtml([{type:'RPC',years:['2021'],events},draft],id=>`preuve-${id}`,[{id:'decision',validated:1,outcome:'defavorable'}]);
 assert.match(html,/processPathDecision.*Décision sur RPC · Défavorable.*historique d’option.*preuve-209/);
 assert.equal((html.match(/class="processPathDecision"/g)||[]).length,1);
});

test('the recap keeps the original assessment and its extension request even when the canonical stage is shared',()=>{
 const events=[
  {id:1,stage_code_canonical:'cf_proposal',event_date:'2024-12-23',source_tier:'procedure_admin',documents:[{id:203,document_type:'Proposition de rectification'}]},
  {id:2,stage_code_canonical:'cf_proposal',event_date:'2025-01-02',source_tier:'taxpayer_submission',documents:[{id:211,document_type:'Demande de prorogation'}]},
  {id:3,event_type:'controle_fiscal',source_tier:'tracker_curated',stage_code_canonical:'cf_rh1',event_date:'2025-07-07',summary:'Envoi RH1'}
 ];
 const html=paths.treeHtml([{type:'CF',years:['2021'],events,current:{code:'cf_rh1',date:'2025-07-07'}}],id=>`preuve-${id}`);
 assert.match(html,/<h5>Proposition de rectification<\/h5>.*preuve-203/);
 assert.match(html,/<h5>Demande de prorogation<\/h5>.*preuve-211/);
 assert.match(html,/<h5>Recours hiérarchique RH1<\/h5>/);
});

test('a rescrit anchor is visible as an unconfirmed marker and can open its step',()=>{
 const html=paths.treeHtml([{type:'RESCRIT',current:{code:'rescrit_instruction'},events:[{id:-1,stage_code_canonical:'rescrit_instruction',synthetic_anchor:true}]}]);
 assert.match(html,/Instruction du rescrit<\/b> · repère à confirmer/);
 assert.match(html,/data-path-event="-1">Ouvrir le repère/);
 assert.doesNotMatch(html,/Évolution documentée/);
 assert.match(html,/class="processPathDiagram".*data-proof="marker".*data-path-event="-1"/);
});

test('the procedure diagram links the evidenced outcome to its own occurrence',()=>{
 const html=paths.treeHtml([{type:'CF',events:[
  {id:-1,stage_code_canonical:'cf_start',synthetic_anchor:true},
  {id:1,stage_code_canonical:'cf_proposal',documents:[{id:9}]},
  {id:2,stage_code_canonical:'cf_rh2',historical_fact:{status:'documented',outcome:'abandon',document_id:12,note:'Abandon documenté.'}}
 ]}]);
 const diagram=html.match(/<ol class="processPathDiagram".*?<\/ol>/)[0];
 assert.match(diagram,/data-proof="marker".*data-path-event="-1".*Engagement du contrôle/);
 assert.match(diagram,/data-proof="source".*data-path-event="1".*Échanges contradictoires/);
 assert.match(diagram,/data-proof="decision".*data-path-event="2".*Abandon.*Position documentée/);
});

test('a PDF comment links only to valid pages of a document belonging to the open dossier',()=>{
 const comments=require('../frontend/js/case_comments.js');
 const f={id:'a',documents:[{id:14,page_count:4,filename:'Courrier <4>.pdf'}]};
 const note={id:27,text:'PDF 14 · p. 3, 1, 3\nPosition <à revoir>.'};
 assert.deepEqual(comments.pdfNote(note,f.documents).pages,[3,1]);
 assert.match(comments.editorNote(note,f,(id,page)=>`[${id}:${page}]`),/Courrier &lt;4&gt;.*Position &lt;à revoir&gt;.*\[14:3\]\[14:1\].*data-note="27"/);
 assert.equal(comments.pdfNote(note,[]),null);
 assert.equal(comments.pdfNote({text:'PDF 14 · p. 5\nTexte'},f.documents),null);
 const draft=comments.pdfNoteDraft(note);
 assert.equal(comments.saveNoteText(draft,'  Texte corrigé.  '),'PDF 14 · p. 3, 1\nTexte corrigé.');
 assert.equal(comments.saveNoteText(draft,' '),'');
});

test('documents without a stage exclude both direct links and reviewed evidence references',()=>{
 const f={events:[{documents:[{id:17}]},{historical_fact:{document_id:'18'}},{participants:{document_id:19}}],
  documents:[{id:17},{id:18},{id:19},{id:20}]};
 assert.deepEqual(paths.unlinkedDocuments(f),[{id:20}]);
});

test('motifs belong to the evidenced procedure when two instances share a fiscal year',()=>{
 const {threadMotifs}=require('../frontend/js/timeline_learning_clarity.js');
 const f={documents:[{id:209,case_id:'decision'}],motifs:[
  {id:1,case_id:'decision',fiscal_years:'2021',human_status:'confirmed'},
  {id:2,case_id:'draft',fiscal_years:'2021',human_status:'confirmed'},
  {id:3,case_id:'decision',fiscal_years:'2021',human_status:'draft'}
 ]};
 assert.deepEqual(threadMotifs(f,[{documents:[{id:209}]}]).map(m=>m.id),[1]);
 assert.deepEqual(threadMotifs(f,[{id:30,fiscal_years:'2021'}]),[]);
});

test('tree navigation targets existing event cards and escapes source text',()=>{
 const html=paths.treeHtml([{id:'P',type:'CF',label:'<script>',years:['2023'],events:[{id:42,stage_code_canonical:'cf_proposal',event_date:'2026-11-17',summary:'<img onerror=alert(1)>'}]}]);
 assert.ok(html.includes('data-path-event="42"'));
 assert.ok(html.includes('Échanges contradictoires'));
 assert.ok(!html.includes('<script>'));assert.ok(!html.includes('<img '));
 assert.ok(!html.includes('data-action="edit-event"'),'Editors must remain in the original timeline, not be recreated');
});

test('grouping the stage chooser retains all server supplied stages and its selection',()=>{
 const input=[['cf_start','Engagement'],['cf_request','Échanges'],['cf_custom','Étape libre']];
 const html=paths.stageOptions('CF',input,'cf_custom');
 assert.equal((html.match(/<option /g)||[]).length,3);
 assert.ok(html.includes('<optgroup'));
 assert.ok(html.includes('value="cf_custom" selected'));
});

test('control fallback retains appeals and collection stages with older application servers',()=>{
 const stages=paths.defaultStages('CF').map(([code])=>code);
 assert.ok(stages.includes('cf_rh1')&&stages.includes('cf_rh2'));
 assert.ok(stages.includes('cf_commission')&&stages.includes('cf_collection_notice'));
 assert.equal(new Set(stages).size,13);
});

test('stage blocks retain rejection rounds and their response under the same DIC step',()=>{
 const events=[
  {id:81,stage_code_canonical:'dic_project_rejection',event_date:'2026-01-02',documents:[{id:201}]},
  {id:82,stage_code_canonical:'dic_project_response',event_date:'2026-01-15',summary:'Contre-arguments transmis',documents:[{id:202}]},
  {id:83,stage_code_canonical:'dic_exchange',event_date:'2026-02-01'},
  {id:84,stage_code_canonical:'dic_project_rejection',event_date:'2026-02-20',raw_event_ids:[84,85],documents:[{id:204}]}
 ];
 const process={id:'DIC-2023',type:'DIC',events,current:{code:'dic_project_response',date:'2026-01-15'}};
 const html=paths.treeHtml([process],id=>`piece-${id}`);
 const blocks=[...html.matchAll(/<details class="processPathStage"[^>]*>[\s\S]*?<\/details>/g)].map(x=>x[0]);
 assert.equal(blocks.length,2);
 const rejection=blocks.find(block=>block.includes('data-path-stage="dic_project_rejection"'));
 assert.match(rejection,/Étape actuelle/);
 for(const id of [81,82,84])assert.ok(rejection.includes(`data-path-event="${id}"`));
 for(const id of [201,202,204])assert.ok(rejection.includes(`piece-${id}`));
 assert.match(rejection,/Contre-arguments transmis/);
 assert.deepEqual(process.events.map(e=>e.id),[81,82,83,84]);
});

test('a single RPC decision block keeps each dated outcome and all source links',()=>{
 const events=[
  {id:91,stage_code_canonical:'rpc_decision',event_date:'2026-01-01',historical_fact:{status:'documented',document_id:301,outcome:'defavorable',note:'Premier rejet documenté.'}},
  {id:92,stage_code_canonical:'rpc_instruction',event_date:'2026-02-01',summary:'Compléments transmis'},
  {id:93,stage_code_canonical:'rpc_decision',event_date:'2026-03-01',historical_fact:{status:'documented',document_id:303,outcome:'favorable',note:'Décision favorable après réexamen.'}}
 ];
 const html=paths.treeHtml([{id:'RPC-1',type:'RPC',events}],id=>`piece-${id}`);
 assert.equal((html.match(/data-path-stage="rpc_decision"/g)||[]).length,1);
 const block=[...html.matchAll(/<details class="processPathStage"[^>]*>[\s\S]*?<\/details>/g)].map(x=>x[0]).find(x=>x.includes('data-path-stage="rpc_decision"'));
 assert.match(block,/Défavorable.*Premier rejet documenté.*piece-301.*Favorable.*Décision favorable après réexamen.*piece-303/);
});

test('an unconfirmed anchor and a documented occurrence share their step without hiding the anchor',()=>{
 const events=[
  {id:-7,stage_code_canonical:'cf_proposal',synthetic_anchor:true},
  {id:7,stage_code_canonical:'cf_proposal',event_date:'2026-01-10',documents:[{id:17},{id:18}]}
 ];
 const html=paths.treeHtml([{id:'CF-1',type:'CF',events}],id=>`piece-${id}`);
 assert.equal((html.match(/data-path-stage="cf_proposal"/g)||[]).length,1);
 const block=html.match(/<details class="processPathStage"[^>]*>[\s\S]*?<\/details>/)[0];
 assert.match(block,/piece-17.*piece-18/);
 assert.match(block,/À confirmer.*data-path-event="-7"/);
 assert.match(block,/data-path-event="7"/);
});

test('une affiliation explicite reste limitée à son parcours',()=>{
 const {dossierRoster,rosterHtml}=require('../frontend/js/dossier_participants.js');
 const event={id:1,participants:{inspectors:['Alice Dupont','Léa Simon'],entities:[{kind:'sie',name:'SIE Caen'}],affiliations:[{name:'Alice Dupont',service:'SIE Caen'}]}};
 const f={journeys:{processes:[{label:'Contrôle',events:[event]},{label:'Recours',events:[{id:2,participants:{inspectors:['Alice Dupont']}}]}]}};
 const roster=dossierRoster(f);
 assert.deepEqual(roster[0].occurrences.map(o=>o.service),['SIE Caen',undefined]);
 assert.equal(roster[1].occurrences[0].service,undefined);
 assert.match(rosterHtml(f),/Recours.*Alice Dupont.*Service à confirmer/);
});
