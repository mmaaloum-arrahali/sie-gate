/* Navigation into the existing timeline; documents and editors keep their original owners. */
(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const definitions={
  CF:[
   {id:'opening',label:'Engagement du contrôle',stages:['cf_start']},
   {id:'dialogue',label:'Échanges contradictoires',stages:['cf_request','cf_proposal','cf_observations','cf_admin_response']},
   {id:'appeals',label:'Recours et interlocuteurs',stages:['cf_rh1','cf_rh2','cf_hierarchical','cf_interlocutor','cf_commission']},
   {id:'outcome',label:'Position finale et recouvrement',stages:['cf_final','cf_collection','cf_collection_notice']}
  ],
  RPC:[
   {id:'preparation',label:'Préparation de la réclamation',stages:['rpc_preparation']},
   {id:'filing',label:'Dépôt',stages:['rpc_filed']},
   {id:'instruction',label:'Instruction et échanges',stages:['rpc_instruction']},
   {id:'decision',label:'Décision sur la réclamation',stages:['rpc_decision']}
  ],
  DIC:[
   {id:'request',label:'Demande et réponse',stages:['dic_request','dic_response','dic_exchange']},
   {id:'decision',label:'Projet et suite administrative',stages:['dic_project_rejection','dic_project_response','dic_decision']}
  ],
  RESCRIT:[
   {id:'request',label:'Demande d’avis',stages:['rescrit_preparation','rescrit_filed']},
   {id:'instruction',label:'Instruction',stages:['rescrit_instruction']},
   {id:'decision',label:'Réponse au rescrit',stages:['rescrit_decision']}
  ],
  CONTENTIEUX:[
   {id:'ta',label:'Tribunal administratif',stages:['ta_filing','ta_registration','ta_memoir','ta_closure_order','ta_hearing','ta_judgment']},
   {id:'caa',label:'Cour administrative d’appel',stages:['caa_filing','caa_memoir','caa_hearing','caa_decision']},
   {id:'ce',label:'Conseil d’État et exécution',stages:['ce','ce_decision','execution']}
  ]
 };
 const other={id:'other',label:'Autres étapes',stages:[]};
 const titles={CF:'Contrôle fiscal',RPC:'Réclamation contentieuse',DIC:'DIC',RESCRIT:'Rescrit',CONTENTIEUX:'Contentieux juridictionnel'};
 const labels={cf_start:'Engagement du contrôle',cf_request:'Demandes et échanges',cf_proposal:'Proposition de rectification',cf_observations:'Observations du contribuable',cf_admin_response:'Réponse de l’administration',cf_rh1:'Recours hiérarchique RH1',cf_rh2:'Recours hiérarchique RH2',cf_hierarchical:'Recours hiérarchique',cf_interlocutor:'Interlocuteur',cf_commission:'Commission',cf_final:'Position finale',cf_collection:'Avis de mise en recouvrement',cf_collection_notice:'Mise en demeure de payer',rpc_preparation:'Préparation',rpc_filed:'Réclamation déposée',rpc_instruction:'Instruction / échanges',rpc_decision:'Décision sur RPC',dic_request:'DIC reçue',dic_response:'Réponse à la DIC',dic_exchange:'Compléments / échanges',dic_project_rejection:'Projet de rejet',dic_project_response:'Réponse au projet',dic_decision:'Suite administrative'};
 Object.assign(labels,{
  rescrit_preparation:'Demande d’avis en préparation',rescrit_filed:'Rescrit déposé',rescrit_instruction:'Instruction du rescrit',rescrit_decision:'Réponse au rescrit',
  ta_filing:'Saisine du TA',ta_registration:'Enregistrement / instruction TA',ta_memoir:'Mémoires TA',ta_closure_order:'Ordonnance de clôture',ta_hearing:'Audience TA',ta_judgment:'Jugement TA',
  caa_filing:'Appel devant la CAA',caa_memoir:'Mémoires CAA',caa_hearing:'Audience CAA',caa_decision:'Décision CAA',
  ce:'Conseil d’État',ce_decision:'Décision du Conseil d’État',execution:'Exécution / remboursement'
 });
 const stageOf=e=>e.stage_code_canonical||e.stage_code||e.event_type||'';
 const followUp={id:'follow-up',label:'Échanges et repères à vérifier',stages:[]};
 function isFollowUp(e){
  if(e.synthetic_anchor)return true;
  const generic=!e.manual_stage_code&&['suivi','controle_fiscal'].includes(e.event_type)&&
   !e.historical_fact&&!(e.documents||[]).length&&String(e.source_tier||'').startsWith('tracker');
  if(!generic)return false;
  const stage=stageOf(e),appeal=/^cf_rh([12])$/.exec(stage);
  if(!appeal)return !stage||stage==='unclassified'||e.event_type==='suivi';
  const text=String(e.summary_clean||e.summary||'');
  return !new RegExp('\\bRH[\\s-]*'+appeal[1]+'\\b','i').test(text);
 }
 const viewPhase=(type,e)=>isFollowUp(e)?followUp:phaseFor(type,stageOf(e));
 const phaseFor=(type,stage)=>(definitions[type]||[]).find(g=>g.stages.includes(stage))||other;
 const defaultStages=type=>(definitions[type]||[]).flatMap(g=>g.stages.map(code=>[code,labels[code]||code]));
 function outline(processes){
  return (processes||[]).map(p=>{
   const events=(p.events?.length?p.events:(p.stage_groups||[]).flatMap(g=>g.events||[]));
   const phase=e=>e.synthetic_anchor&&events.some(peer=>!isFollowUp(peer)&&blockStage(peer)===blockStage(e))?phaseFor(p.type,blockStage(e)):viewPhase(p.type,e);
   const groups=[...(definitions[p.type]||[]),other,followUp].map(g=>({...g,events:events.filter(e=>phase(e).id===g.id)})).filter(g=>g.events.length);
   return {...p,groups};
  });
 }
 const dateLabel=d=>/^\d{4}-\d{2}-\d{2}$/.test(d||'')?d.slice(8,10)+'/'+d.slice(5,7)+'/'+d.slice(0,4):d||'Sans date';
 const compact=v=>String(v??'').trim().replace(/\s+/g,' ');
 const stageLabel=e=>labels[stageOf(e)]||e.stage_label||e.label||root.eventUiLabel?.(e)||'Étape complémentaire';
 const eventLabel=e=>isFollowUp(e)?(e.synthetic_anchor?stageLabel(e):'Repère de suivi'):stageLabel(e);
 // A response to a proposed rejection belongs to that exchange, while every
 // occurrence keeps its original stage, sources and identifiers.
 const blockStage=e=>stageOf(e)==='dic_project_response'?'dic_project_rejection':stageOf(e);
 function stageGroups(events,{process={},labelOf=eventLabel,phaseOf=()=>''}={}){
  const groups=new Map();
  const ordered=(events||[]).map((event,index)=>({event,index})).sort((a,b)=>String(a.event.event_date||'9999').localeCompare(String(b.event.event_date||'9999'))||a.index-b.index);
  for(const {event} of ordered){
   const code=blockStage(event),follow=isFollowUp(event)&&!event.synthetic_anchor;
   const stage=follow?'follow-up':code||compact(labelOf(event))||'unclassified';
   const key=JSON.stringify([process.id??process.type??'',stage]);
   if(!groups.has(key))groups.set(key,{key,code:stage,label:follow?'Repères de suivi':labels[code]||labelOf(event),phase:phaseOf(event),firstDate:'',lastDate:'',events:[]});
   const group=groups.get(key);
   group.events.push(event);
   if(event.event_date){if(!group.firstDate)group.firstDate=event.event_date;group.lastDate=event.event_date;}
  }
  return [...groups.values()];
 }
 const documentedFact=e=>e.historical_fact?.status==='documented'&&Number(e.historical_fact.document_id)>0?e.historical_fact:null;
 const outcomes={abandon:'Abandon',favorable:'Favorable',favorable_partiel:'Partiellement favorable',defavorable:'Défavorable'};
 const decisionStages=new Set(['cf_final','rpc_decision','dic_decision','rescrit_decision','ta_judgment','caa_decision','ce_decision']);
 const decisionTiers=new Set(['decision_admin','jurisprudence_case']);
 const outcomeOf=value=>Object.hasOwn(outcomes,value)?outcomes[value]:'';
 const proof=e=>{
  const fact=documentedFact(e),people=e.participants,doc=e.documents?.[0];
  if(fact)return {id:fact.document_id,page:fact.page_ref};
  if(doc)return {id:doc.id,page:Number(people?.document_id)===Number(doc.id)?people.page_ref:doc.pages};
  return people?.status==='documented'&&Number(people.document_id)>0?{id:people.document_id,page:people.page_ref}:null;
 };
 const detail=e=>{
  const note=compact(documentedFact(e)?.note||e.summary_clean||e.summary);
  const piece=e.documents?.[0];
  // A document title or a verified role conveys more than an abbreviation from the follow-up.
  const text=note.length<18?(e.participants?.status==='documented'&&e.participants.note)||piece?.document_type||note:note;
  return compact(text)===compact(eventLabel(e))?'':compact(text);
 };
 const byDate=(a,b)=>String(b.event_date||'').localeCompare(String(a.event_date||''));
 function position(e,cases){
  const fact=documentedFact(e);
  if(outcomeOf(fact?.outcome))return {issue:outcomeOf(fact.outcome),note:compact(fact.note),source:proof(e)};
  if(!decisionStages.has(stageOf(e)))return null;
  for(const doc of e.documents||[]){
   if(!(Number(doc.id)>0))continue;
   const record=cases.get(String(doc.case_id));
   const sameAct=Number(record?.validated)===1&&e.event_date&&doc.doc_date===e.event_date;
   if(decisionTiers.has(e.source_tier)||(sameAct&&record.source_quality==='human_validated_document'&&outcomeOf(record.outcome))){
    return {issue:outcomeOf(sameAct?record.outcome:e.outcome),note:detail(e)||compact(sameAct?record.summary:''),source:{id:doc.id,page:doc.pages}};
   }
  }
  return null;
 }
 function highlights(p,cases){
  const events=p.groups.filter(g=>g.id!==followUp.id).flatMap(g=>g.events);
  const decision=events.slice().sort(byDate).map(event=>({event,position:position(event,cases)})).find(x=>x.position);
  const marker=p.groups.find(g=>g.id===followUp.id)?.events.find(e=>stageOf(e)===p.current?.code);
  return {decision,marker};
 }
 function diagram(p,decision,marker){
  const phases=definitions[p.type]||[];
  const anchors=(p.groups.find(group=>group.id===followUp.id)?.events||[]).filter(e=>e.synthetic_anchor);
  const nodes=phases.flatMap(phase=>{
   const events=p.groups.find(group=>group.id===phase.id)?.events||[];
   const dated=events.slice().sort(byDate);
   const current=dated.find(e=>stageOf(e)===p.current?.code&&e.event_date===p.current?.date);
   const documented=events.includes(decision?.event)?decision.event:null;
   const currentAnchor=marker&&phase.stages.includes(stageOf(marker))?marker:null;
   const earlierAnchor=anchors.find(e=>phase.stages.includes(stageOf(e)));
   const event=documented||current||currentAnchor||dated.find(proof)||dated[0]||earlierAnchor;
   if(!event)return [];
   const effect=documented?'Position documentée':event.synthetic_anchor?'À confirmer':proof(event)?'Pièce liée':event.source_tier==='human_edit'?'Saisie humaine':'Signalé dans le suivi';
   const headline=documented?decision.position.issue||eventLabel(event):eventLabel(event);
   const tone=documented?'decision':event.synthetic_anchor?'marker':proof(event)?'source':'reported';
   return [`<li data-proof="${tone}"><button type="button" data-path-event="${E(event.id??'')}"${event.id==null?' disabled':''}><span class="processDiagramNode" aria-hidden="true"></span><span class="processDiagramPhase">${E(phase.label)}</span><small>${E(headline)}</small><span class="processDiagramProof">${E(effect)}</span></button></li>`];
  });
  return nodes.length?`<ol class="processPathDiagram" aria-label="Phases renseignées du parcours">${nodes.join('')}</ol>`:'';
 }
 function treeHtml(processes,documentLink=root.documentLink,caseRecords=[],isContinuation=false){
  const cases=new Map(caseRecords.map(record=>[String(record.id),record]));
  const jump=(e,label)=>`<button type="button" class="processPathJump" data-path-event="${E(e.id??'')}"${e.id==null?' disabled':''}>${E(label)}</button>`;
  const source=p=>p&&documentLink?documentLink(Number(p.id),p.page,'Voir la pièce'):'';
  const card=(e,decision=null)=>{
   const p=decision?.source||proof(e),text=decision?.note||detail(e);
   const people=e.participants||{}, actors=[e.actor,...(people.inspectors||[]),...(people.entities||[]).map(x=>x.name)].map(compact).filter(Boolean);
   const context=decision&&people.status==='documented'&&people.note?compact(people.note):[...new Set(actors)].filter(name=>!text.toLocaleLowerCase('fr').includes(name.toLocaleLowerCase('fr'))).join(' · ');
   const type=e.documents?.[0]?.document_type;
   const label=stageOf(e)==='cf_rh2'&&decision?'Position après RH2':type&&!decision?type:eventLabel(e);
   const sources=[...new Map([p,...(e.documents||[]).map(d=>({id:d.id,page:d.pages}))].filter(d=>Number(d?.id)>0).map(d=>[String(d.id)+'|'+String(d.page||''),d])).values()];
   return `<article class="${decision?'processPathDecision':'processPathMilestone'}"><div class="processPathMeta"><span>${E(e.synthetic_anchor?'À confirmer':decision?'Évolution documentée':p?'Pièce liée':e.source_tier==='human_edit'?'Saisie humaine':'À vérifier')}</span><time>${E(dateLabel(e.event_date))}</time></div><h5>${E(label)}${decision?.issue?' · '+E(decision.issue):''}</h5>${text&&compact(text)!==compact(label)?`<p>${E(text)}</p>`:''}${context?`<small class="processPathActors">${E(context)}</small>`:''}<div class="processPathActions">${sources.map(source).join('')}${jump(e,'Ouvrir le jalon')}</div></article>`;
  };
  return `<nav class="processPathTree" aria-label="Synthèse et étapes de la procédure">${outline(processes).map((p,index)=>{
   const {decision,marker}=highlights(p,cases);
   const fallback=marker?`<div class="processPathEvidenceGap"><p><b>${E(stageLabel(marker))}</b> · repère à confirmer${marker.event_date?' · '+E(dateLabel(marker.event_date)):''}</p>${jump(marker,'Ouvrir le repère')}</div>`:'<p class="processPathEmpty">Aucun jalon documenté dans cette procédure.</p>';
   const phases=p.groups.map(g=>{
    const blocks=stageGroups(g.events,{process:p}).map(block=>{
     const current=block.events.some(e=>stageOf(e)===p.current?.code&&(!p.current?.date||e.event_date===p.current.date));
     return `<details class="processPathStage" data-path-stage="${E(block.code)}"><summary>${E(block.label)} <span>${block.events.length}</span>${current?' · Étape actuelle':''}</summary><div class="processPathMilestones">${block.events.map(e=>card(e,position(e,cases))).join('')}</div></details>`;
    }).join('');
    return `<section class="processPathGroup">${g.id===followUp.id||stageGroups(g.events,{process:p}).length>1?`<h5>${E(g.label)}</h5>`:''}${blocks}</section>`;
   }).join('');
   const hasFacts=p.groups.some(g=>g.id!==followUp.id);
   return `<section class="processPathProcedure">${isContinuation&&index>0?'<span class="processPathContinuation"><span aria-hidden="true">↓</span> Suite du parcours</span>':''}<header><h4>${E(titles[p.type]||p.short_label||p.label||'Procédure')}</h4><span>${(p.years||[]).map(E).join(' · ')||'Exercices à préciser'}</span></header>${diagram(p,decision,marker)}${hasFacts?'':fallback}${phases?`<div class="processPathAll">${phases}</div>`:''}</section>`;
  }).join('')}</nav>`;
 }
 function stageOptions(type,items,selected){
  return [...(definitions[type]||[]),other].map(g=>{
   const options=(items||[]).filter(([code])=>phaseFor(type,code).id===g.id);
   return options.length?`<optgroup label="${E(g.label)}">${options.map(([code,label])=>`<option value="${E(code)}"${code===selected?' selected':''}>${E(label)}</option>`).join('')}</optgroup>`:'';
  }).join('');
 }
 function rpcNavigation(hasFamily){
  return `<nav class="rpcPathNavigation" aria-label="Chemin de préparation RPC">${[['context','Cadrer','Dossier et exercice'],['documents','Documenter','Pièces du dossier'],['knowledge','Argumenter','Connaissances et motifs'],['tracking','Suivre la RPC','Étapes et corrections']].map(([id,label,hint],i)=>`<button type="button" data-rpc-path="${id}"${!hasFamily&&['documents','tracking'].includes(id)?' disabled':''}><i aria-hidden="true">${i+1}</i><span><b>${label}</b><small>${hint}</small></span></button>`).join('')}</nav>`;
 }
 function unlinkedDocuments(f){
  const events=[...(f.events||[]),...(f.raw_events||[]),...(f.journeys?.processes||[]).flatMap(p=>p.events||[])];
  const attached=new Set(events.flatMap(e=>[
   ...(e.documents||[]).map(d=>d.id),
   e.historical_fact?.document_id,
   e.participants?.document_id,
   ...(e.participant_assignments||[]).map(a=>a.participants?.document_id)
  ]).map(Number).filter(Boolean));
  return (f.documents||[]).filter(d=>Number(d.id)>0&&!attached.has(Number(d.id)));
 }
 function unlinkedDocumentProof(doc,cases){
  const record=cases.get(String(doc.case_id));
  if(Number(record?.validated)!==1||record.source_file!==doc.filename)return '';
  if(!decisionTiers.has(record.source_quality)&&record.source_quality!=='human_validated_document')return '';
  return outcomeOf(record.outcome)?compact(record.summary):'';
 }
 function missionHistory(f,type,selectedYears='',tasks=[]){
  if(!f||!['CF','DIC'].includes(type))return '';
  const selected=new Set(String(selectedYears).match(/\b20\d{2}\b/g)||[]);
  const facts=new Map();
  for(const fact of f.piece_facts||[]){
   const id=String(fact.document_id);
   if(!facts.has(id))facts.set(id,new Map());
   const text=compact(fact.summary||fact.quote);
   if(text)facts.get(id).set([fact.page,text].join('|'),{text,page:fact.page});
  }
  const sections=[];
  for(const process of (f.journeys?.processes||[]).filter(p=>p.type===type)){
   const events=(process.events||[]).filter(e=>{
    const years=String(e.fiscal_years||'').match(/\b20\d{2}\b/g)||process.years||[];
    return !selected.size||years.some(y=>selected.has(String(y)));
   });
   if(!events.length)continue;
   const blocks=stageGroups(events,{process});
   const years=[...new Set(events.flatMap(e=>String(e.fiscal_years||'').match(/\b20\d{2}\b/g)||process.years||[]))].sort();
   sections.push(`<section><h4>${E(titles[type])} · ${E(years.join(' · ')||'Exercice à préciser')}</h4><ol class="missionHistoryLine">${blocks.map(block=>{
    const docs=new Map(),notes=new Set(),keys=new Set();
    for(const event of block.events){
     const text=compact(event.summary);
     if(text&&text!==block.label)notes.add(text);
     for(const id of [event.id,...(event.raw_event_ids||[])])keys.add('event:'+id);
     if(event.source_record_id)keys.add('source:'+event.source_record_id);
     for(const d of event.documents||[])if(Number(d.id)>0)docs.set(String(d.id),d);
    }
    const dates=[...new Set(block.events.map(e=>e.event_date).filter(Boolean))].sort().map(dateLabel);
    const deadlines=tasks.filter(t=>t.date&&(keys.has(t.key)||(t.key?.startsWith('doc:')&&docs.has(t.key.split(':')[1]))));
    return `<li><details><summary><b>${E(block.label)}</b><small>${E(dates.join(' · ')||'Date à préciser')}${docs.size?' · '+docs.size+' pièce(s)':''}${block.events.every(e=>e.synthetic_anchor)?' · À confirmer':''}</small></summary>${[...notes].map(n=>`<p>${E(n)}</p>`).join('')}${deadlines.map(t=>`<p><b>Échéance · ${E(dateLabel(t.date))}</b> ${E(t.task)}</p>`).join('')}${[...docs].map(([id,d])=>`<div class="missionHistorySource">${root.documentLink?.(Number(id),'',d.filename)||E(d.filename)}${[...(facts.get(id)?.values()||[])].map(fact=>`<p>${E(fact.text)} ${root.documentLink?.(Number(id),fact.page,'Source')||''}</p>`).join('')}</div>`).join('')}</details></li>`;
   }).join('')}</ol></section>`);
  }
  return sections.length?`<details class="missionHistory"><summary>Consulter les étapes du dossier · ${E(type)}</summary>${sections.join('')}</details>`:'';
 }
 const api={missionHistory,definitions,phaseFor,outline,treeHtml,stageGroups,stageOptions,defaultStages,rpcNavigation,isFollowUp,unlinkedDocuments};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;root.IPBoxProcessPaths=api;
 if(!root.document||!root.IPBox)return;
 const doc=root.document;
 function updateControl(){
  const form=doc.querySelector('#missionIntakeForm');if(!form)return;
  const type=form.elements.procedure.value,code=form.elements.stage_code.value;
  let note=form.querySelector('.missionStagePath');
  if(!note){note=doc.createElement('small');note.className='missionStagePath';note.setAttribute('role','status');form.elements.stage_code.after(note)}
  note.textContent=(titles[type]||type)+' › '+phaseFor(type,code).label;
 }
 api.updateControl=updateControl;
 api.focusProcedure=function(type,year=''){
  const host=doc.querySelector('#content .familyWorkspace');if(!host)return;
  const card=[...host.querySelectorAll('.moduleProcessDisclosure')].find(n=>(n.dataset.moduleProcedures||'').split(' ').includes(type)&&(!year||(n.dataset.moduleYears||'').split(' ').includes(String(year))));
  if(!card)return;card.open=true;
  const summary=card.querySelector(':scope>summary');summary?.focus({preventScroll:true});
  card.scrollIntoView({block:'start',behavior:root.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
 };
 function mountFamily(f){
  const host=doc.querySelector('#content .familyWorkspace');if(!host)return;
  const threads=root.timelineThreads(f);
  const pane=host.querySelector('[data-pane="case"]'),loose=unlinkedDocuments(f);
  const casesById=new Map((f.cases||[]).map(c=>[String(c.id),c]));
  if(pane&&loose.length){
   const pieces=loose.map(document=>({document,summary:unlinkedDocumentProof(document,casesById)})).sort((a,b)=>Number(!!b.summary)-Number(!!a.summary));
   const files=doc.createElement('details');files.className='processPathUnlinked';files.open=false;
   files.innerHTML=`<summary>Pièces sans jalon associé · ${loose.length}</summary><ul>${pieces.map(({document:d,summary})=>`<li><div><b>${E(d.filename||'Pièce du dossier')}</b><small>${E([d.document_type,d.fiscal_years].filter(Boolean).join(' · '))}</small>${summary?`<p>${E(summary)}</p>`:''}</div><div class="processPathActions">${root.documentLink(Number(d.id),'','Voir la pièce')}<button type="button" class="btn secondary small" data-action="assign-document" data-id="${Number(d.id)}">Vérifier l’affectation</button></div></li>`).join('')}</ul>`;
   pane.querySelector('.modulePaneHeader')?.after(files);
  }
  host.querySelectorAll('.moduleProcessDisclosure').forEach((card,index)=>{
   const timeline=card.querySelector('.compactTimeline');if(!timeline||timeline.closest('.processPathWorkspace'))return;
   const thread=threads[index],processes=root.threadProcesses(f,thread);
   if(!processes.length)return;
   const rows=[...timeline.querySelectorAll('[data-step-occurrences]')];
   if(!rows.length)return;
   const events=new Map(processes.flatMap(p=>(p.events||[]).map(e=>[String(e.id),e])));
   const list=doc.createElement('ol');
   list.className='journeyPreview journeyExpanded';
   list.setAttribute('aria-label','Tous les jalons du parcours');
   rows.sort((a,b)=>(a.dataset.journeyDate||'9999').localeCompare(b.dataset.journeyDate||'9999'));
   const rounds=new Map();
   for(const row of rows){
    const d=row.dataset,ids=JSON.parse(d.stepOccurrences);
    const key=d.journeyDate&&d.processId&&d.stageCode?JSON.stringify([d.processId,d.stageCode,d.journeyDate,d.estimated]):row;
    if(!rounds.has(key))rounds.set(key,[]);
    rounds.get(key).push({row,ids,event:ids.map(id=>events.get(id)).find(Boolean)});
   }
   for(const members of rounds.values()){
    const first=members[0].row,heading=first.dataset.journeyLabel||'Jalon';
    const item=doc.createElement('li'),step=doc.createElement('details'),summary=doc.createElement('summary');
    const date=first.querySelector('.compactStepDate')?.textContent||'Date à préciser';
    const notes=new Map(),issues=new Set();
    step.dataset.pathEvents=JSON.stringify([...new Set(members.flatMap(m=>m.ids))]);
    for(const {row,event} of members){
     const outcome=event&&position(event,casesById)?.issue;
     if(outcome)issues.add(outcome);
     const paragraph=row.querySelector('.compactStepDescription>p');
     const original=compact(paragraph?.textContent);
     const action=original.startsWith(date)?original.slice(date.length).replace(/^\s*[:·–-]?\s*/,'')||original:original;
     if(action&&action!=='Détail à compléter'&&action!==heading){
      const key=action.toLocaleLowerCase('fr');
      if(!notes.has(key))notes.set(key,action);
      paragraph.remove();
     }
     row.querySelector('.compactStepDate')?.remove();
     step.append(row);
    }
    const comments=[...notes.values()];
    const title=comments.length===1&&comments[0].length<=100?comments[0]:heading;
    const memberYears=new Set();
    if(thread.grouped_by_year)for(const {row,event} of members){
     const years=String(event?.fiscal_years||'').match(/\b20\d{2}\b/g)||processes.find(p=>p.id===row.dataset.processId)?.years||[];
     for(const year of years)memberYears.add(year);
    }
    const context=[memberYears.size?'Exercices '+[...memberYears].sort().join(' · '):'',first.dataset.journeyPhase,title!==heading?heading:'',...issues,first.dataset.estimated==='true'?'À confirmer':''].filter(Boolean);
    summary.innerHTML=`<time>${E(date)}</time><b>${E(title)}</b><small>${E(context.join(' · '))}</small>`;
    if(title===heading&&comments.length){
     const commentList=doc.createElement('ul');commentList.className='journeyRoundNotes';
     for(const comment of comments){const line=doc.createElement('li');line.textContent=comment;commentList.append(line)}
     if(comments.join(' ').length<=180)summary.append(commentList);else step.prepend(commentList);
    }
    step.prepend(summary);item.append(step);list.append(item);
   }
   timeline.replaceWith(list);
   card.querySelector(':scope>.processThreadPhases')?.remove();
   const header=card.querySelector(':scope>summary');
   if(header){
    let preview=header.querySelector('.journeyPreview');
    if(!preview){preview=doc.createElement('ol');preview.className='journeyPreview';header.append(preview)}
    preview.replaceChildren();
    const points=[...list.children];
    const dated=points.filter(point=>point.querySelector('[data-journey-date]')?.dataset.journeyDate);
    const visible=points.length<=4?points:dated.length>=3?[dated[0],null,...dated.slice(-2)]:[...dated,null];
    for(const point of visible){
     const item=doc.createElement('li');
     if(point){
      const title=point.querySelector('summary');
      item.append(title.querySelector('time').cloneNode(true),title.querySelector('b').cloneNode(true));
     }else{
      item.className='journeyPreviewMore';item.textContent='+'+(points.length-visible.length+1)+' jalons';
     }
     preview.append(item);
    }
    header.after(list);
   }

  });
  if(pane){
   const visible=new Set([...pane.querySelectorAll('[data-path-events],[data-step-occurrences]')].flatMap(n=>JSON.parse(n.dataset.pathEvents||n.dataset.stepOccurrences||'[]').map(String)));
   const pending=(f.raw_events||f.events||[]).filter(e=>e.source_tier==='human_edit'&&!visible.has(String(e.id)));
   if(pending.length){
    const section=doc.createElement('section');
    section.innerHTML='<h3>Autres jalons saisis</h3>'+pending.map(e=>`<details data-path-events="${E(JSON.stringify([String(e.id)]))}"><summary>${E([e.event_date,e.summary||e.phase||e.event_type].filter(Boolean).join(' · '))}</summary><button type="button" class="btn secondary small" data-action="edit-event" data-family="${E(f.id)}" data-id="${Number(e.id)}">Modifier</button></details>`).join('');
    pane.append(section);
   }
  }
  if(f.can_edit_milestones===false){
   host.querySelectorAll('[data-action="add-event"],[data-action="edit-event"],[data-action="assign-document"],[data-action="upload-event"],[data-action="upload-round"]').forEach(button=>button.remove());
  }

 }
 root.IPBox.extend('renderFamilyModal',function(next,f,...args){const result=next(f,...args);mountFamily(f);return result},{id:'process_paths',mode:'around'});
 doc.addEventListener('click',event=>{
  const button=event.target.closest('[data-path-event]');if(!button)return;
  const wrap=button.closest('.processPathWorkspace'),id=button.dataset.pathEvent;
  if(!wrap)return;
  const target=[...wrap.querySelectorAll('[data-path-events]')].find(n=>JSON.parse(n.dataset.pathEvents).includes(id));
  if(!target)return;
  const family=wrap.closest('.familyWorkspace')||wrap;
  family.querySelectorAll('[data-path-event]').forEach(n=>{if(n===button)n.setAttribute('aria-current','step');else n.removeAttribute('aria-current')});
  family.querySelectorAll('.processPathTarget').forEach(n=>n.classList.remove('processPathTarget'));target.classList.add('processPathTarget');
  for(let n=target;n&&n!==wrap;n=n.parentElement)if(n.tagName==='DETAILS')n.open=true;
  const row=[...target.querySelectorAll('[data-step-occurrences]')].find(n=>JSON.parse(n.dataset.stepOccurrences).includes(id));
  const selected=row||target.querySelector(':scope>summary');
  selected?.focus({preventScroll:true});
  target.scrollIntoView({block:'nearest',inline:'center',behavior:root.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
  row?.scrollIntoView({block:'nearest',inline:'nearest',behavior:root.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
 });
})(typeof window!=='undefined'?window:globalThis);
