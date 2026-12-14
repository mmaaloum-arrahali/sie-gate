(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fold=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
 const strings=v=>Array.isArray(v)?v.filter(Boolean).map(String):String(v||'').match(/\b20\d{2}\b/g)||[];
 const unique=a=>[...new Set(a)];
 const arr=a=>Array.isArray(a)?a:[];
 const procedureNames={CF:'Contrôle fiscal',DIC:'DIC',RPC:'RPC',RESCRIT:'Rescrit',CONTENTIEUX:'Contentieux TA / CAA'};
 const criterionNames={region:'Région',city:'Ville',sie:'SIE',sector:'Secteur',activity:'Sous-activité',procedure:'Procédure',year:'Exercice'};
 function availableYears(context={},options={},families=[],selected=''){return unique([...(context.years||[]),...(options.years||[]),...families.flatMap(f=>strings(f.years)),selected].map(String).filter(v=>/^20\d{2}$/.test(v))).sort().reverse()}
 function model(data={}){
  const filters={...(data.filters||{}),procedure:data.procedure||'',year:data.year||''};
  if(['region','city','sie','sector','activity'].includes(data.scope_type))filters[data.scope_type]=data.scope_value||'';
  const territory=['region','city','sie'].some(k=>filters[k]),activity=Boolean(filters.sector||filters.activity);
  const seen=new Set(),cases=[];
  for(const item of arr(data.cases)){
   if(!item?.family_id||seen.has(item.family_id))continue;seen.add(item.family_id);
   const documents=[...new Map(arr(item.documents).filter(d=>d&&Number.isSafeInteger(Number(d.id))&&Number(d.id)>0).map(d=>[Number(d.id),{...d,id:Number(d.id),validated:d.validated===true||Number(d.validated)===1}])).values()];
   const reviewed=new Set(documents.filter(d=>d.validated).map(d=>d.id));
   const motifIds=new Set(),motifs=arr(item.motifs).filter(m=>{if(!m||!arr(m.document_ids).some(id=>reviewed.has(Number(id))))return false;if(m.id){if(motifIds.has(m.id))return false;motifIds.add(m.id)}return true});
   const matches=[];
   if(filters.region&&fold(item.region)===fold(filters.region))matches.push('Même région');
   if(filters.city&&arr(item.cities).some(c=>fold(c)===fold(filters.city)))matches.push('Même ville');
   if(filters.sie&&fold(item.sie).replace(/^sie /,'')===fold(filters.sie).replace(/^sie /,''))matches.push('Même SIE');
   const a=item.activity;
   if(filters.activity&&a&&filters.activity===a.version+':'+a.code)matches.push('Même sous-activité');
   else if(filters.sector&&a&&filters.sector===a.version+':'+a.division)matches.push('Même secteur');
   cases.push({...item,cities:arr(item.cities),documents,motifs,matches,validatedDocumentCount:reviewed.size,motifCount:motifs.length,
    matchingYears:unique(strings(item.matching_years)),portfolioYears:unique(strings(item.years))});
  }
  return {filters,axis:territory&&activity?'cross':activity?'sector':'territory',cases,total:Math.max(cases.length,Number.isSafeInteger(Number(data.total))?Number(data.total):0),loaded:cases.length,
   withValidatedDocuments:cases.filter(c=>c.validatedDocumentCount>0).length,withMotifs:cases.filter(c=>c.motifCount>0).length};
 }
 function card(item,m,{guided=false}={}){
  const city=unique(item.cities||[]).join(', '),location=[item.region,city,item.sie].filter(Boolean).join(' · ')||'Localisation à préciser';
  const a=item.activity,activity=a?[a.code,a.label].filter(Boolean).join(' · '):'Activité à renseigner';
  const sector=a?.sector||a?.division||'';
  const contextTags=[item.inspector?`Inspecteur / contrôleur · ${E(item.inspector)}`:'',sector?`Secteur · ${E(sector)}`:''].filter(Boolean).map(value=>`<span>${value}</span>`).join('');
  const identity=`<div class="comparableLocation"><small>Territoire</small><b>${E(location)}</b>${contextTags}</div><div class="comparableActivity"><small>Activité</small><b>${E(activity)}</b></div>`;
  const state=item.validatedDocumentCount?'reviewed':item.documents.length?'pending':'missing';
  const stateLabel=state==='reviewed'?'Pièces relues':state==='pending'?'Pièces à relire':'Pièces à compléter';
  const yearText=item.matchingYears.length?'Exercices du parcours : '+item.matchingYears.join(', '):m.filters.year?'Exercice recherché : '+m.filters.year:'Exercices du dossier : '+(item.portfolioYears.join(', ')||'à préciser');
  const membership=item.annual_membership?.status;
  const criteria=item.relevance?.criteria||[];
  const ordered=['city','sie','activity','sector','region','procedure','year'].map(key=>criteria.find(c=>c.key===key&&c.state==='matched')).filter(Boolean);
  const common=ordered.map(c=>`<span>${E(c.label)} · <b>${E(c.key==='activity'?a?.code:c.key==='sector'?a?.division:c.requested)}</b></span>`).join('');
  const avatar=String(item.company||'?').split(/\s+/).filter(Boolean).slice(0,2).map(s=>s[0]).join('');
  return `<article class="localComparable comparableCard" data-comparable-family="${E(item.family_id)}"><div class="comparableCardHead"><span class="comparableAvatar" aria-hidden="true">${E(avatar)}</span><div><button type="button" class="localEvidenceLink comparableCompany" data-action="open-family-tab" data-id="${E(item.family_id)}" data-tab="case">${E(item.company||item.family_id)}</button>${item.consultant_in_charge?`<small>Consultant : ${E(item.consultant_in_charge)}</small>`:''}</div>${m.filters.procedure?`<span class="comparableBadge">${E(procedureNames[m.filters.procedure]||m.filters.procedure)}</span>`:''}</div>${common?`<div class="comparableMatches" aria-label="Critères communs">${common}</div>`:''}${root.SIEGateMissionComparisons?.affinityHTML(item.relevance)||''}<div class="comparableYears">${E(yearText)} · ${E(item.current_stage||'Étape à préciser')}</div><details class="comparableDetails"><summary>Localisation, activité et intervenants</summary><div class="comparableIdentity">${identity}</div></details>${root.SIEGateMissionComparisons?.relevanceHTML(item.relevance)||''}${root.SIEGateRejectionMotifs?.compactHTML(item,{familyId:item.family_id})||''}${item.matches.length&&!item.relevance?.activity_match&&!item.relevance?.territory_match?`<div class="comparableMatches" aria-label="Points communs">${item.matches.map(s=>`<span>✓ ${s}</span>`).join('')}</div>`:''}<div class="comparableYears">${m.filters.year&&membership==='inferred'?'<span class="comparableBadge">Rattachement annuel à confirmer</span>':''}</div><div class="comparableEvidence"><span class="comparableEvidenceState" data-state="${state}">${stateLabel}</span><div class="comparableMiniCounts"><span><b>${item.documents.length}</b> pièce(s), dont ${item.validatedDocumentCount} relue(s)</span><span><b>${item.motifCount}</b> motif(s) documenté(s)</span></div></div>${item.documents.length||item.motifs.length?`<details class="comparableDetails"><summary>${root.SIEGateRejectionMotifs?'Voir les pièces':'Voir les pièces et les motifs'} <span aria-hidden="true">⌄</span></summary><div class="comparableDocuments">${item.documents.map(d=>`<div><button type="button" class="localEvidenceLink" data-action="view-document" data-id="${d.id}">${E(d.filename||'Pièce #'+d.id)} ↗</button><small>${d.validated?'Pièce relue':'À relire'}${strings(d.years).length?' · '+E(strings(d.years).join(', ')):''}</small></div>`).join('')}</div>${item.motifs.length&&!root.SIEGateRejectionMotifs?`<div class="comparableMotifs">${item.motifs.map(motif=>`<div><b>${E(motif.category||'Motif documenté')}</b>${motif.submotive?`<small>${E(motif.submotive)}</small>`:''}${motif.fact?`<p>${E(motif.fact)}</p>`:''}${motif.pages?`<small>Pages : ${E(motif.pages)}</small>`:''}${Number.isSafeInteger(Number(motif.id))&&Number(motif.id)>0?`<button type="button" class="localEvidenceLink" data-action="edit-motif" data-id="${Number(motif.id)}" data-family="${E(item.family_id)}">Corriger ce motif</button>`:''}</div>`).join('')}</div>`:''}</details>`:''}<div class="comparableCardActions"><button type="button" class="btn secondary small" data-action="open-family-tab" data-id="${E(item.family_id)}" data-tab="case">Voir le dossier ↗</button>${guided?`<button type="button" class="btn small" data-exploration-family="${E(item.family_id)}">Choisir ce dossier →</button>`:''}</div></article>`;
 }
 function html(data={},options={}){
  const m=model(data),label=options.activityLabel||String;
  const criteria=Object.entries(m.filters).filter(([k,v])=>v&&Object.hasOwn(criterionNames,k)&&!(k==='sector'&&m.filters.activity));
  const labelValue=(k,v)=>['sector','activity'].includes(k)?label(v):k==='procedure'?procedureNames[v]||v:v;
  const caption=[data.scope_type==='activity'?'Sous-activité':criterionNames[data.scope_type]||'Critères',labelValue(data.scope_type,data.scope_value||''),m.filters.procedure].filter(Boolean).join(' · ');
  const metric=(n,text)=>`<div class="comparableMetric"><b>${n}</b><span>${text}</span><small>sur ${m.loaded} dossier(s) chargé(s)</small></div>`;
  const first=m.cases.slice(0,3),more=m.cases.slice(3);
  return `<section class="localComparables comparableExplorer" data-comparison-axis="${m.axis}"><header class="comparableHeader"><div><span class="comparableEyebrow">${m.axis==='cross'?'Territoire et activité':m.axis==='sector'?'Comparaison par activité':'Comparaison par territoire'}</span><h3>${m.total} dossier(s) comparable(s)</h3><p>${E(caption)}</p></div><button type="button" class="btn secondary small" data-local-digibot${m.loaded?'':' disabled'}>✧ Résumer ces cas avec DigiBot</button></header><div class="comparableFilterChips" aria-label="Critères des comparables">${criteria.map(([k,v])=>`<span><small>${criterionNames[k]}</small><b>${E(labelValue(k,v))}</b></span>`).join('')}</div>${m.loaded?`<div class="comparableMetrics">${metric(m.loaded,'Dossiers chargés')}${metric(m.withValidatedDocuments,'Avec pièces relues')}${metric(m.withMotifs,'Avec motifs documentés')}</div><div class="comparableGrid">${first.map(c=>card(c,m,options)).join('')}</div>${more.length?`<details class="comparableMore"><summary>Voir les ${more.length} autre(s) dossier(s) chargé(s) <span aria-hidden="true">⌄</span></summary><div class="comparableGrid">${more.map(c=>card(c,m,options)).join('')}</div></details>`:''}<div class="comparableLimit"><span>${m.loaded} dossier(s) chargé(s) sur ${m.total} correspondant(s).</span>${m.total>m.loaded&&m.loaded<50?'<button type="button" class="btn secondary small" data-comparables-limit="50">Charger jusqu’à 50 dossiers</button>':m.total>m.loaded?'<button type="button" class="btn secondary small" data-comparables-refine>Affiner la recherche</button>':''}</div>`:`<div class="comparableEmpty"><b>Aucun dossier dans cette sélection.</b><p>${data.axis==='cross'?'Consultez « Sur le territoire » pour retrouver les dossiers locaux, ou « Dans l’activité » pour élargir la recherche géographique.':'Modifiez un critère pour élargir la recherche.'}</p><button type="button" class="btn secondary small" data-comparables-refine>Modifier les critères</button></div>`}</section>`;
 }
 const api={model,html,availableYears};if(typeof module!=='undefined'&&module.exports)module.exports=api;root.SIEGateComparables=api;
})(typeof window!=='undefined'?window:globalThis);
