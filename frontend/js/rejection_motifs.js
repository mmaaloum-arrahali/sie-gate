/* All documented rejection grounds, without splitting observations or amounts. */
(function(root){
 'use strict';
 const AXES=['Technique','Financier','Procédural','À qualifier'];
 const classes=['technical','financial','procedural','unqualified'];
 const list=value=>Array.isArray(value)?value:[];
 const E=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const id=value=>typeof value!=='boolean'&&/^\d+$/.test(String(value))&&Number.isSafeInteger(Number(value))&&Number(value)>0?Number(value):null;
 const plural=(n,singular,multiple)=>`${n} ${n===1?singular:multiple}`;
 function model(value){
  const input=value&&typeof value==='object'?value:{},payload=input.rejection_motifs||input;
  const byId=new Map(),knownDocs=new Map(list(input.documents).map(d=>[id(d.id),d]));
  for(const raw of list(payload.observations)){
   if(!raw||typeof raw!=='object')continue;
   const mid=id(raw.id??raw.motive_id);
   if(!mid||byId.has(mid)||(Object.hasOwn(raw,'human_status')&&raw.human_status!=='confirmed'))continue;
   const axis=AXES.includes(raw.rejection_axis)?raw.rejection_axis:AXES.includes(raw.rejection_classification?.axis)?raw.rejection_classification.axis:'À qualifier';
   const documents=new Map();
   for(const d of list(raw.documents))if(d&&id(d.id))documents.set(id(d.id),{...d,id:id(d.id),role:d.role==='context'||raw.document_link_basis==='case_context'?'context':'evidence'});
   for(const did of list(raw.document_ids))if(id(did)&&!documents.has(id(did)))documents.set(id(did),{...knownDocs.get(id(did)),id:id(did),role:raw.document_link_basis==='case_context'?'context':'evidence'});
   const context=list(raw.context_documents).filter(d=>d&&id(d.id)).map(d=>({...d,id:id(d.id),role:'context'}));
   byId.set(mid,{...raw,id:mid,rejection_axis:axis,documents:[...documents.values()],context_documents:context});
  }
  const observations=[...byId.values()].sort((a,b)=>a.id-b.id),sourceIds=new Set(),contextIds=new Set(),caseIds=new Set(),groups=new Map();
  const axes=AXES.map(axis=>({axis,observation_ids:[],observations:[]}));
  for(const observation of observations){
   const axis=axes[AXES.indexOf(observation.rejection_axis)];axis.observation_ids.push(observation.id);axis.observations.push(observation);
   const label=observation.navigation?.group||observation.source_category||observation.category||'Motif à qualifier';
   if(!groups.has(label))groups.set(label,{label,observation_ids:[]});groups.get(label).observation_ids.push(observation.id);
   if(observation.case_id)caseIds.add(String(observation.case_id));
   for(const d of [...observation.documents,...observation.context_documents])(d.role==='context'?contextIds:sourceIds).add(d.id);
  }
  return {observations,observation_ids:observations.map(m=>m.id),observation_count:observations.length,
   axis_count:axes.filter(a=>a.axis!=='À qualifier'&&a.observation_ids.length).length,
   unqualified_count:axes[3].observation_ids.length,
   axes:axes.filter(a=>a.observation_ids.length).map(a=>({...a,observation_count:a.observation_ids.length})),
   groups:[...groups.values()].map(g=>({...g,observation_count:g.observation_ids.length})),group_count:groups.size,
   source_count:sourceIds.size,source_document_ids:[...sourceIds].sort((a,b)=>a-b),
   context_document_count:contextIds.size,context_document_ids:[...contextIds].sort((a,b)=>a-b),
   source_case_ids:[...caseIds].sort(),family_id:input.family_id??input.id??'',method:payload.method||''};
 }
 function stats(m){
  return `<span class="rejectionMotifsCounts"><b>${E(plural(m.observation_count,'observation','observations'))}</b><span>${E(plural(m.axis_count,'axe qualifié','axes qualifiés'))}${m.unqualified_count?` · ${m.unqualified_count} à qualifier`:''}</span><span>${E(plural(m.source_count,'pièce source rattachée','pièces sources rattachées'))}${m.context_document_count?` · ${E(plural(m.context_document_count,'pièce de contexte','pièces de contexte'))}`:''}</span></span>`;
 }
 function badges(m){
  return `<span class="rejectionMotifsAxes">${m.axes.map(a=>`<span class="rejectionMotifsAxis ${classes[AXES.indexOf(a.axis)]}">${E(a.axis)} <b>${a.observation_count}</b></span>`).join('')}</span>`;
 }
 function sourceLink(d){
  return `<a href="/api/documents/${d.id}/file" target="_blank" rel="noopener noreferrer">${d.role==='context'?'Contexte · ':''}${E(d.filename||`Pièce #${d.id}`)} ↗</a>`;
 }
 function observationHTML(m,familyId){
  const label=m.source_category||m.category||'Motif à qualifier',reading=m.navigation?.group;
  const documents=new Map();
  for(const d of [...m.documents,...m.context_documents])if(!documents.has(d.id))documents.set(d.id,d);
  return `<article class="rejectionMotifObservation" data-rejection-motif-id="${m.id}"><header><strong>${E(label)}</strong><small>Observation #${m.id}${id(m.evidence_id)?` · proposition #${id(m.evidence_id)}`:''}</small></header>${reading&&reading!==label?`<small class="rejectionMotifReading">Lecture : ${E(reading)}</small>`:''}${m.submotive?`<p class="rejectionMotifSubject">${E(m.submotive)}</p>`:''}${m.fact?`<p class="rejectionMotifFact">${E(m.fact)}</p>`:'<p class="rejectionMotifMissing">Fait source non renseigné.</p>'}<div class="rejectionMotifReferences">${m.pages?`<span>Pages : ${E(m.pages)}</span>`:''}${m.case_id?`<span>Pièce dossier : ${E(m.case_id)}</span>`:''}${m.classification_reason||m.rejection_classification?.reason?`<span>${E(m.classification_reason||m.rejection_classification.reason)}</span>`:''}</div><div class="rejectionMotifActions">${[...documents.values()].map(sourceLink).join('')}${familyId!==''?`<button type="button" data-action="edit-motif" data-id="${m.id}" data-family="${E(familyId)}">Corriger le motif</button>`:''}</div></article>`;
 }
 function body(m,options){
  const fid=options.familyId??m.family_id;
  return `<div class="rejectionMotifsBody">${m.axes.map(a=>`<section class="rejectionMotifsGroup ${classes[AXES.indexOf(a.axis)]}"><h4>${E(a.axis)} <span>${E(plural(a.observation_count,'observation','observations'))}</span></h4>${a.observations.map(item=>observationHTML(item,fid)).join('')}</section>`).join('')}<p class="rejectionMotifsMethod">Une observation appartient à un seul axe. Plusieurs motifs peuvent concerner le même dossier et le même axe. Les pièces de contexte ne constituent pas un rattachement précis à la preuve.</p></div>`;
 }
 function compactHTML(value,options){
  const m=model(value),o=options||{};
  if(!m.observation_count)return `<span class="rejectionMotifsEmpty">${E(o.emptyLabel||'Aucun motif adverse confirmé sur pièce.')}</span>`;
  return `<details class="rejectionMotifsCompact"><summary>${stats(m)}${badges(m)}<span class="rejectionMotifsExpand">Voir tous les motifs <i aria-hidden="true">⌄</i></span></summary>${body(m,o)}</details>`;
 }
 function detailsHTML(value,options){
  const m=model(value),o=options||{};
  if(!m.observation_count)return `<div class="rejectionMotifsEmpty">${E(o.emptyLabel||'Aucun motif adverse confirmé sur pièce.')}</div>`;
  return `<section class="rejectionMotifsDetails" aria-label="Tous les motifs de rejet documentés"><div class="rejectionMotifsHeader">${stats(m)}${badges(m)}</div>${body(m,o)}</section>`;
 }
 const api={model,compactHTML,detailsHTML};root.SIEGateRejectionMotifs=api;
 if(typeof module==='object'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
