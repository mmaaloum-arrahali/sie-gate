/* IPBox — lecture synthétique des étapes et connaissances.
 * Présentation uniquement : aucun événement, commentaire ou document n'est supprimé.
 * Utilisable dans Node pour les tests des regroupements.
 */
(function(root){
'use strict';
const enc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clean=v=>String(v??'').trim().replace(/\s+/g,' ');
const normalize=v=>clean(v).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const eventKeys=events=>[...new Set(events.flatMap(e=>[e.id,...(e.raw_event_ids||[])]).filter(id=>id!=null).map(String))];
const excerpt=(value,max=150)=>{const s=clean(value);return s.length<=max?s:s.slice(0,max).replace(/\s+\S*$/,'')+'…';};
function consolidateConsecutive(events,labelOf,phaseOf){
 const sorted=(events||[]).map((event,index)=>({event,index})).sort((a,b)=>{
  const cmp=String(a.event.event_date||'9999').localeCompare(String(b.event.event_date||'9999'));return cmp||a.index-b.index;
 });
 const groups=[];
 for(const {event} of sorted){
  const label=clean(labelOf(event))||'Étape à qualifier',phase=clean(phaseOf(event))||'parcours';
  const key=normalize(phase)+'|'+normalize(label);
  const previous=groups[groups.length-1];
  if(previous?.key===key){previous.events.push(event);previous.lastDate=event.event_date||previous.lastDate;}
  else groups.push({key,label,phase,firstDate:event.event_date||'',lastDate:event.event_date||'',events:[event]});
 }
 return groups;
}
function evidenceTier(event){
 const tier=String(event.source_tier||'');
 if(event.synthetic_anchor)return {kind:'to_confirm',label:'À confirmer',detail:event.financial_anchor?'Repère du suivi financier, sans jalon observé.':'Repère du suivi structuré, sans jalon observé.'};
 if(tier==='history_reconstructed_from_later_document')return {kind:'to_confirm',label:'À confirmer · historique reconstitué',detail:'Historique reconstitué depuis une pièce ultérieure ; vérifier la pièce de l’étape.'};
 if(['document','validated_document','human_validated_document','decision_admin','procedure_admin','taxpayer_submission','jurisprudence_case'].includes(tier))return {kind:'document',label:'Issu d’un document',detail:'Origine documentaire du jalon. Cette indication ne valide ni son interprétation ni son issue.'};
 if(tier==='human_edit')return {kind:'human',label:'Saisie humaine',detail:'Événement saisi par un utilisateur ; origine documentaire à vérifier.'};
 if(tier.startsWith('tracker')||event.source_record_id||(event.source_record_ids||[]).length)return {kind:'tracking',label:'Commentaire à confirmer',detail:'Information du suivi ; une pièce jointe ne la transforme pas en conclusion documentaire validée.'};
 return {kind:'to_confirm',label:'À confirmer',detail:'Origine du jalon à qualifier.'};
}
function threadMotifs(f,events){
 const documentIds=new Set(events.flatMap(e=>[
  ...(e.documents||[]).map(d=>d.id),
  e.historical_fact?.status==='documented'?e.historical_fact.document_id:null
 ]).map(Number).filter(Boolean));
 const caseIds=new Set([
  ...events.flatMap(e=>[e.case_id,...(e.documents||[]).map(d=>d.case_id)]),
  ...(f.documents||[]).filter(d=>documentIds.has(Number(d.id))).map(d=>d.case_id)
 ].filter(Boolean).map(String));
 return (f.motifs||[]).filter(m=>(m.human_status||'confirmed')==='confirmed'&&
  (m.document_id?documentIds.has(Number(m.document_id)):caseIds.has(String(m.case_id))));
}
function renderTimeline(f,t,api){
 const phases=api.threadProcesses(f,t)||[],allEvents=phases.flatMap(p=>p.events||[]);
 // The application may consolidate identical occurrences: retain correction and source metadata.
 const collected=phases.map(process=>({process,events:api.uniqueYearEvents(process.events||[]).map(e=>{
  const ids=new Set((e.raw_event_ids||[e.id]).map(String));
  const sources=(process.events||[]).filter(x=>(x.raw_event_ids||[x.id]).some(id=>ids.has(String(id))));
  return {...e,human_corrected:e.human_corrected||sources.some(x=>x.human_corrected),
   source_record_ids:[...new Set([...(e.source_record_ids||[]),...sources.flatMap(x=>x.source_record_ids||[x.source_record_id]).filter(Boolean)])],
   date_variants:[...new Set([...(e.date_variants||[]),...sources.flatMap(x=>x.date_variants||[x.event_date]).filter(Boolean)])]};
 })}));
 const seen=collected.flatMap(item=>item.events);
 const owners=new Map(collected.flatMap(({process,events})=>events.map(event=>[event,process])));
 const matchPhase=e=>owners.get(e);
 const phaseName=e=>{const p=matchPhase(e);return p?api.processPhaseName(p):''};
 const label=e=>root.IPBoxProcessPaths?.isFollowUp(e)&&!e.synthetic_anchor?'Repères de suivi':api.eventUiLabel(e);
 const paths=root.IPBoxProcessPaths||(typeof module!=='undefined'&&module.exports?require('./process_paths.js'):null);
 const groups=collected.flatMap(({process,events})=>paths?.stageGroups?paths.stageGroups(events,{process,labelOf:label,phaseOf:phaseName}):consolidateConsecutive(events,label,phaseName));
 const proofBadges=events=>{
  const tiers=[...new Map(events.map(e=>{const tier=evidenceTier(e);return [tier.kind+'|'+tier.label,tier]})).values()];
  return tiers.map(tier=>`<span class="timelineEvidence" data-evidence="${enc(tier.kind)}" title="${enc(tier.detail)}">${enc(tier.label)}</span>`).join('')+(events.some(e=>e.human_corrected)?'<span class="timelineEvidence" data-evidence="human">Correction humaine</span>':'');
 };
 const uncertainty=e=>{
  const warnings=[],years=api.yearTokens(e.fiscal_years),dates=e.date_variants||[];
  const docYears=[...new Set((e.documents||[]).flatMap(d=>api.yearTokens(d.fiscal_years)))].sort();
  if(e.date_conflict||dates.length>1)warnings.push('Dates sources divergentes · '+dates.map(fmt).join(' / '));
  if(!e.event_date)warnings.push('Date non renseignée');
  if(!years.length)warnings.push(docYears.length?'Exercices de la pièce · '+docYears.join(', ')+' · rattachement du jalon à vérifier':'Exercice non rattaché · date du courrier non utilisée');
  else if(years.length>1)warnings.push('Rattachement commun aux exercices '+years.join(', ')+' · ventilation à vérifier');
  if(years.length&&docYears.some(y=>!years.includes(y)))warnings.push('Exercices des pièces divergents · '+docYears.join(', '));
  if(e.classification_review_required)warnings.push('Qualification du jalon à confirmer');
  return warnings;
 };
 const warningHtml=events=>[...new Set(events.flatMap(uncertainty))].map(w=>`<span class="timelineUncertainty">${enc(w)}</span>`).join('');
 const marker=(events)=>{
  const yrs=[...new Set(events.flatMap(e=>api.yearTokens(e.fiscal_years)))];
  const phase=matchPhase(events[0]);
  return `${phase?api.badge(api.processPhaseName(phase),api.processTypeTone(phase.type)):''}${yrs.map(y=>api.badge(y)).join('')}`;
 };
 const fmt=d=>d?api.dateFr(d):'Date non renseignée';
 const row=(e)=>{
  const docs=e.documents||[],synthetic=!!e.synthetic_anchor,summary=clean(e.summary_clean||e.summary);
  const notes=Number(e.duplicate_count||0);
  const actions=synthetic?`<button type="button" class="btn secondary small" data-action="upload-round" data-family="${enc(f.id)}" data-stage="${enc(e.stage_code||e.event_type||'suivi')}" data-label="${enc(api.eventUiLabel(e))}">Joindre une pièce</button>`:
    `<button type="button" class="btn secondary small" data-action="upload-event" data-id="${Number(e.id)}" data-family="${enc(f.id)}">Joindre une pièce</button><button type="button" class="btn ghost small" data-action="edit-event" data-id="${Number(e.id)}" data-family="${enc(f.id)}">Modifier</button>`;
  const sourceIds=[...new Set([...(e.source_record_ids||[]),e.source_record_id].filter(id=>Number(id)>0))];
  const sources=sourceIds.map(id=>`<button type="button" class="btn secondary small" data-action="timeline-open-source" data-id="${Number(id)}">Commentaire lié à l’étape</button>`).join('');
  const fact=e.historical_fact, people=e.participants;
  const documented=(fact?.status==='documented'&&Number(fact.document_id)>0)?fact:null;
  const related=docId=>Number(docId)>0&&!docs.some(d=>Number(d.id)===Number(docId));
  const referenced=documented&&related(documented.document_id)?api.documentLink(Number(documented.document_id),documented.page_ref,'Voir la pièce de la décision'):'';
  const participants=[e.actor,...(people?.inspectors||[]),...(people?.entities||[]).map(entity=>entity.name)].filter(Boolean).join(' · ');
  return `<div class="compactStepOccurrence" data-journey-date="${enc(e.event_date||'')}" data-journey-label="${enc(api.eventUiLabel(e))}" data-journey-phase="${enc(phaseName(e))}" data-process-id="${enc(matchPhase(e)?.id||'')}" data-stage-code="${enc(e.stage_code_canonical||e.stage_code||e.event_type||'')}" data-estimated="${synthetic}" tabindex="-1" data-step-occurrences="${enc(JSON.stringify(eventKeys([e])))}"><div class="compactStepDate">${enc(fmt(e.event_date))}</div><div class="compactStepDescription"><div class="timelineEvidenceRow">${proofBadges([e])}${documented?'<span class="timelineEvidence" data-evidence="document">Évolution documentée</span>':''}</div><p>${enc(documented?.note||summary||'Détail à compléter')}</p><small>${enc(participants||e.administration_display||e.source_administration||(synthetic?'Suivi opérationnel':'Intervenant à qualifier'))}${notes?' · '+notes+' source(s) similaires regroupées':''}</small>${people?.note?`<small>${enc(people.note)}</small>`:''}<div class="timelineWarnings">${warningHtml([e])}</div>${e.source_file&&evidenceTier(e).kind==='document'?`<small>Origine : ${enc(e.source_file)}</small>`:''}${docs.length||referenced?`<div class="compactStepDocuments">${docs.map(d=>`<div class="timelineDocumentSource"><span>${enc(d.filename||'Pièce')}</span><button type="button" class="textBtn" data-action="open-document-analysis" data-id="${Number(d.id)}">Analyser</button>${api.documentLink(d.id,Number(documented?.document_id)===Number(d.id)?documented.page_ref:d.pages||'','Voir le document')}</div>`).join('')}${referenced}</div>`:''}${sources?`<div class="timelineSourceActions">${sources}</div>`:!docs.length&&!referenced?'<small class="timelineMissingSource">Aucune pièce accessible liée à ce jalon · joindre une pièce pour vérifier.</small>':''}</div><div class="compactStepActions">${actions}</div></div>`;
 };
 const cards=groups.map((g,index)=>{
  const n=g.events.length,last=g.events[g.events.length-1];
  const latest=clean(last.summary_clean||last.summary);
  const period=g.firstDate===g.lastDate?fmt(g.firstDate):`${fmt(g.firstDate)} → ${fmt(g.lastDate)}`;
  return `<details class="compactStepGroup" data-path-events="${enc(JSON.stringify(eventKeys(g.events)))}" ${n===1&&groups.length===1?'open':''}>
   <summary><span class="compactStepMarker">${index+1}</span><div class="compactStepSummary"><div class="compactStepHeadline"><strong>${enc(g.label)}</strong>${n>1?`<span class="compactCount">${n} actions distinctes</span>`:''}</div><span class="compactStepPeriod">${enc(period)}</span><div class="timelineEvidenceRow">${proofBadges(g.events)}</div><div class="timelineWarnings">${warningHtml(g.events)}</div>${latest?`<p title="${enc(latest)}">${n>1?'Dernière action : ':''}${enc(excerpt(latest))}</p>`:''}</div><div class="compactStepTags">${marker(g.events)}</div><span class="compactExpandHint">Détails et sources <span aria-hidden="true">⌄</span></span></summary>
   <div class="compactStepOccurrences">${g.events.map(row).join('')}</div>
  </details>`;
 }).join('');
 const dated=seen.filter(e=>e.event_date).length,anchors=seen.filter(e=>e.synthetic_anchor).length;
 const documentaryMotifs=api.threadMotifHtml({...f,motifs:threadMotifs(f,allEvents),source_records:[]},t.years||[]);
 return `${documentaryMotifs}<section class="compactTimeline" aria-label="Chronologie synthétique du processus"><div class="compactTimelineIntro"><strong>${groups.length} étape${groups.length>1?'s':''} · ${seen.length} action${seen.length>1?'s':''} · ${dated} datée${dated>1?'s':''}${anchors?' · '+anchors+' repère(s) à confirmer':''}</strong><small>Ouvrir une étape pour consulter les sources, les dates divergentes et les rattachements fiscaux, corriger un commentaire ou joindre une pièce. L’origine d’un document ne vaut pas validation de son interprétation.</small></div>${cards||'<div class="empty compact">Aucun jalon sur ce processus.</div>'}</section>`;
}
function renderSourceRecord(source){
 return `<div class="eyebrow">Commentaire lié à l’étape</div><h2>${enc(source.company||'Dossier')}</h2><small>${enc(source.fiscal_years||'Exercices à préciser')}</small><p class="timelineSourceRecord" style="white-space:pre-line">${enc(source.comments_display??source.comments??'')}</p>${source.comments_display!==undefined&&source.comments_display!==source.comments?`<details><summary>Version précédente</summary><p>${enc(source.comments||'')}</p></details>`:''}${source.problematic?`<p><b>Motifs mentionnés :</b> ${enc(source.problematic)}</p>`:''}<button class="btn secondary" data-editor-action="edit-source-comment" data-source="${Number(source.id)}" data-fid="${enc(source.family_id||'')}">Corriger ce commentaire</button>`;
}

function knowledgeBrief(data){
 const items=[...(data?.items||[])].sort((a,b)=>(Number(b.final_families||0)*4+Number(b.primary_families||0)*2+Number(b.located_proof_families||0))-(Number(a.final_families||0)*4+Number(a.primary_families||0)*2+Number(a.located_proof_families||0)));
 const d=data?.diagnostics||{}, favorable=data?.favorable_positions||[],bundles=data?.cooccurrences||[], tracker=data?.tracker_signals||[];
 const status=x=>Number(x.final_families||0)>0?'Décision administrative documentée':Number(x.provisional_families||0)>0?'Objection provisoire':'À examiner';
 const sentence=x=>`${Number(x.support_families||0)} dossier(s) source · ${Number(x.final_families||0)} décision(s) finales défavorables · ${Number(x.located_proof_families||0)} dossier(s) avec preuve repérée`;
 const card=x=>{
  const evidence=(x.evidence||[]).map(e=>`<article class="compactKnowledgeSource"><button type="button" class="knowledgeEvidenceLink" data-action="open-family" data-id="${enc(e.family_id)}">${enc(e.company)} ↗</button><span>${enc(e.document_type||e.stage||'Pièce')} · ${enc(e.date||'Date à qualifier')}${e.page?' · p. '+enc(e.page):''}</span>${e.fact?`<p>${enc(e.fact)}</p>`:''}<small>${enc(e.source||'Document à identifier')}${e.proof_located?' · passage repéré':' · preuve à confirmer'}</small></article>`).join('');
  const gaps=(x.gaps||[]).map(g=>`<div class="compactKnowledgeGap"><b>${enc(g.label)}</b><span>${Number(g.count||0)} dossier(s)</span>${g.families?.[0]?`<button type="button" class="btn secondary small" data-action="open-family" data-id="${enc(g.families[0])}">Examiner</button>`:''}</div>`).join('');
  return `<article class="compactKnowledgeCard"><div class="compactKnowledgeCardTitle"><div><small>${enc(status(x))}</small><h3>${enc(x.theme)}</h3><p>${enc(sentence(x))}</p></div><strong>${Number(x.support_families||0)}</strong></div><details><summary>Voir les justifications, les dossiers et les limites</summary><div class="compactKnowledgeEvidence">${x.verdict?`<p><b>Lecture documentaire :</b> ${enc(x.verdict)}</p>`:''}${evidence||'<p>Aucune preuve localisée dans cette synthèse.</p>'}${gaps?`<h4>À compléter</h4>${gaps}`:''}${(x.proofs_to_check||[]).length?`<p><b>Vérifications :</b> ${enc((x.proofs_to_check||[]).join(' · '))}</p>`:''}</div></details></article>`;
 };
 const top=items.slice(0,3).map(card).join('');
 return `<section class="section knowledgeEngine compactKnowledgeEngine"><div class="sectionHead"><div><div class="eyebrow">Connaissances · faits documentés</div><h2>Ce qu’il faut retenir</h2><p>Une synthèse par thème. Les décisions finales, les objections provisoires et les motifs du suivi sont différenciés ; les sources restent accessibles au clic.</p></div></div><div class="compactKnowledgeStats"><span><b>${Number(d.documented_families||0)}</b> familles documentées</span><span><b>${Number(d.final_adverse_families||0)}</b> avec décision finale défavorable</span><span><b>${Number(items.length)}</b> thème(s) à examiner</span></div>${bundles.length?`<p class="compactKnowledgeCaution"><b>Motifs associés :</b> ${enc((bundles[0].themes||[]).join(' + '))} concernent ${Number(bundles[0].shared_families||0)} même(s) dossier(s) ; ne pas les interpréter comme des tendances indépendantes.</p>`:''}${top||'<div class="empty">Aucun fondement défavorable suffisamment documenté dans ce périmètre.</div>'}${tracker.length?`<details class="compactKnowledgeMore trackerEvidence"><summary>Motifs mentionnés dans les commentaires · ${tracker.length} thème(s), à vérifier</summary>${tracker.slice(0,6).map(x=>`<article class="compactKnowledgeSource"><b>${enc(x.theme)} · ${Number(x.families)} dossier(s)</b><small>${Number(x.rejection_context_families)} dossier(s) avec mention de rejet / refus dans le suivi — non confirmé par décision</small>${(x.examples||[]).map(e=>`<div class="trackerEvidenceExample"><button class="knowledgeEvidenceLink" data-action="open-family" data-id="${enc(e.family_id)}">${enc(e.company)} ↗</button><p>${enc(e.extract||'')}</p></div>`).join('')}</article>`).join('')}<small>Les commentaires du tracker peuvent signaler un argument utile, mais ne deviennent pas automatiquement des motifs de rejet.</small></details>`:''}${items.length>3?`<details class="compactKnowledgeMore"><summary>Voir ${items.length-3} autre(s) thème(s) et leurs preuves</summary>${items.slice(3).map(card).join('')}</details>`:''}${favorable.length?`<details class="compactKnowledgeMore"><summary>${favorable.length} position(s) favorables documentées — parcours distincts</summary>${favorable.map(e=>`<div class="compactFavorable"><button class="knowledgeEvidenceLink" data-action="open-family" data-id="${enc(e.family_id)}">${enc(e.company)} ↗</button><span>${enc(e.document_type||'Décision')} · ${enc(e.date||'')}</span></div>`).join('')}</details>`:''}<p class="compactKnowledgeDisclaimer">Lecture descriptive du corpus, sans probabilité de rejet ni extrapolation au comportement d’un SIE. Confirmation humaine requise avant publication.</p></section>`;
}
const exported={consolidateConsecutive,renderTimeline,evidenceTier,renderSourceRecord,knowledgeBrief,threadMotifs};
if(typeof module!=='undefined'&&module.exports)module.exports=exported;
root.IPBoxStageSummary=exported;
if(typeof root.document!=='undefined'){
 root.document.addEventListener?.('click',async event=>{
  const button=event.target.closest('[data-action="timeline-open-source"]');if(!button)return;
  const id=Number(button.dataset.id);if(!Number.isSafeInteger(id)||id<=0)return;
  try{const source=await root.API.call('/api/source-records/'+id,{cacheTtl:0});root.modal(renderSourceRecord(source),true);}
  catch(error){root.toast?.(error.detail||error.message||'Source indisponible');}
 });
 IPBox.extend('threadTimelineHtml',function(next,f,t){
  try{return renderTimeline(f,t,{threadProcesses:root.threadProcesses,uniqueYearEvents:root.uniqueYearEvents,eventUiLabel:root.eventUiLabel,processPhaseName:root.processPhaseName,processTypeTone:root.processTypeTone,yearTokens:root.yearTokens,badge:(typeof badge!=='undefined'?badge:root.badge),dateFr:root.dateFr,threadMotifHtml:root.threadMotifHtml,documentLink:root.documentLink});}
  catch(error){console.warn('Chronologie condensée indisponible, retour à la vue classique',error);return next(f,t)}
 },{id:'timeline_learning_clarity',mode:'around'});
 IPBox.extend('knowledgeSectionHtml',knowledgeBrief,{id:'timeline_learning_clarity',mode:'replace'});
 IPBox.extend('renderLearning',async function(next,...args){
  await next(...args);
  if(typeof state==='undefined'||state.view!=='learning')return;
  const host=root.document.querySelector('#content');if(!host)return;
  const extras=[...host.children].filter(element=>element.matches?.('section.section')&&(
    element.matches('.learningQualityGate')||[
     'Ce que le corpus permet réellement de retenir','Faisceaux d’objections','Signaux répétés, encore à confirmer',
     'Signaux insuffisants pour conclure','Ce que l’œil nu voit moins bien'
    ].some(label=>element.querySelector('.sectionHead h2')?.textContent?.trim()===label)
  ));
  if(extras.length){
   const wrapper=root.document.createElement('details');wrapper.className='compactLearningMore';
   const summary=root.document.createElement('summary');summary.textContent=`Analyses complémentaires et indicateurs de fiabilité · ${extras.length} rubriques`;
   wrapper.append(summary);const content=root.document.createElement('div');content.className='compactLearningMoreContent';
   extras.forEach(section=>content.append(section));wrapper.append(content);
   const primary=host.querySelector('.knowledgeEngine');if(primary)primary.after(wrapper);else host.append(wrapper);
  }
 },{id:'timeline_learning_clarity',mode:'around'});
}
})(typeof window!=='undefined'?window:globalThis);
