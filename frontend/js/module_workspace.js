/* Dossier modules: one home for each task, with links back to its evidence.
 * Existing nodes are moved, so their editors and asynchronous loads stay intact. */
(function(root){
 'use strict';
 const E=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
 const tabs=[['overview','Essentiel'],['case','Vue par parcours'],['decisions','Vue par année'],['documents','Déposer des documents'],['analysis','Analyse & motifs'],['quality','Notes et corrections']];
 const resolveTab=value=>value==='finance'?'decisions':value==='process'?'case':tabs.some(([key])=>key===value)?value:'overview';
 const yearList=years=>[...new Set((years||[]).map(String).filter(y=>/^(?:19|20)\d{2}$/.test(y)))].sort();
 const documentTarget=id=>/^\d+$/.test(String(id??''))&&Number.isSafeInteger(Number(id))&&Number(id)>0?'module-document-'+Number(id):'';
 const jump=(tab,label,attributes='')=>`<button type="button" class="btn secondary small moduleJump" data-action="family-tab" data-tab="${E(tab)}" ${attributes}>${E(label)}</button>`;
 function threadFinanceLinks(f,t){
  const years=yearList(t?.years);
  return `<div class="moduleThreadYears"><span>Décisions et enjeux par exercice</span>${years.length?years.map(y=>jump('decisions',y+' →',`data-module-year="${E(y)}"`)).join(''):jump('decisions','Ouvrir les exercices →')}</div>`;
 }
 function motifEvidenceLinks(f,m){
  const docs=m?.case_id?(f.documents||[]).filter(d=>String(d.case_id||'')===String(m.case_id)&&documentTarget(d.id)):[];
  return `<div class="moduleEvidenceLinks">${docs.length?docs.map(d=>jump('documents',d.filename||'Consulter la pièce source',`data-module-document="${Number(d.id)}"`)).join(''):jump('documents','Source à rapprocher →','data-module-target="module-source-records"')}</div>`;
 }
 function cfContext(f){
  const related=['CIR','CII'].filter(x=>(f.cf_related_devices||[]).includes(x));
  if(!related.length||!(f.journeys?.processes||[]).some(p=>p.type==='CF'))return '';
  const sources=[...new Set((f.cf_scope_sources||[]).map(x=>x.source_record_id).filter(id=>/^\d+$/.test(String(id))&&Number(id)>0))];
  return `<span class="badge blue moduleCfContext">CF couvrant également le ${E(related.join('/'))}</span><small class="moduleContextNote">Contexte du contrôle · aucun suivi autonome CIR/CII</small>${sources.map(id=>`<button type="button" class="textBtn" data-action="timeline-open-source" data-id="${Number(id)}">Source du périmètre CF #${Number(id)} →</button>`).join('')}`;
 }
 const exported={timelinePreview,resolveTab,documentTarget,threadFinanceLinks,motifEvidenceLinks,cfContext};
 if(typeof module!=='undefined'&&module.exports)module.exports=exported;
 if(!root.document||!root.IPBox)return;
 const document=root.document;
 let currentFamily=null,observer=null;
 const disclosureState=new Map();
 const section=(className,id)=>{const node=document.createElement('section');node.className=className;if(id)node.id=id;return node};
 const fold=(title,className='')=>{const node=document.createElement('details');node.className='dossierDetails moduleSupplement '+className;const summary=document.createElement('summary');summary.textContent=title;node.append(summary);return node};
 const mark=(node,id)=>{if(node){node.id=id;node.classList.add('moduleAnchor')}return node};
 const pane=(host,name)=>host.querySelector(`.consultantTabPane[data-pane="${name}"]`);
 function ensurePane(host,name){
  let node=pane(host,name);if(node)return node;
  node=section('consultantTabPane');node.dataset.pane=name;host.querySelector('.consultantTabContent')?.append(node);return node;
 }
 function selectTab(host,name){
  const tab=resolveTab(name);
  host.querySelectorAll('.consultantTabs button[data-tab]').forEach(button=>{const selected=button.dataset.tab===tab;button.classList.toggle('active',selected);button.setAttribute('aria-selected',String(selected));button.tabIndex=selected?0:-1});
  host.querySelectorAll('.consultantTabPane[data-pane]').forEach(node=>{const selected=node.dataset.pane===tab;node.classList.toggle('active',selected);node.hidden=!selected});
  return tab;
 }
 function configureTabs(host){
  const nav=host.querySelector('.consultantTabs');if(!nav)return;
  nav.setAttribute('role','tablist');nav.setAttribute('aria-label','Modules du dossier');
  for(const [key,label] of tabs){
   let button=nav.querySelector(`button[data-tab="${key}"]`);
   if(!button){button=document.createElement('button');button.type='button';button.dataset.action='family-tab';button.dataset.tab=key}
   const count=key==='documents'?(currentFamily.documents||[]).length:0;
   button.innerHTML=E(label)+(count?` <i>${count}</i>`:'');button.id='module-tab-'+key;button.setAttribute('role','tab');button.setAttribute('aria-controls','module-pane-'+key);nav.append(button);
   const node=ensurePane(host,key);node.id='module-pane-'+key;node.setAttribute('role','tabpanel');node.setAttribute('aria-labelledby',button.id);
  }
  const groups=[
   ['Consulter le dossier',['overview','case','decisions']],
   ['Examiner les preuves',['documents','analysis']],
   ['Suivre les corrections',['quality']]
  ];
  nav.classList.add('groupedDossierTabs');
  for(const [label,keys] of groups){
   const group=document.createElement('div');group.className='dossierTabGroup';group.setAttribute('role','presentation');
   const caption=document.createElement('small');caption.textContent=label;group.append(caption);
   keys.forEach(key=>group.append(nav.querySelector('[data-tab="'+key+'"]')));
   nav.append(group);
  }
 }
 function heading(node,title,description,links=[]){
  const head=section('modulePaneHeader');head.innerHTML=`<div><h2>${E(title)}</h2>${description?`<p>${E(description)}</p>`:''}</div>${links.length?`<nav class="moduleSectionNav" aria-label="Dans ce module">${links.map(([id,label])=>`<a href="#${E(id)}" data-module-anchor="${E(id)}">${E(label)}</a>`).join('')}</nav>`:''}`;node.prepend(head);return head;
 }
 function addBridge(node,html){if(!html)return;const bridge=section('moduleBridge');bridge.innerHTML=html;node.append(bridge)}
 function move(node,destination){if(node&&destination&&node.parentElement!==destination)destination.append(node)}
 function placeProcedureSupport(host){
  const proc=pane(host,'case'),index=proc?.querySelector('.moduleAnnualIndex');if(!proc||!index)return;
  const matrix=proc.querySelector('.ihAnnualMatrix');if(matrix)move(matrix,index);
  const trace=proc.querySelector('.fbProcedureTrace');if(trace){let detail=proc.querySelector('.moduleRounds');if(!detail){detail=fold('Rounds et typologie des demandes · DIC / CF / RPC','moduleRounds');mark(detail,'module-rounds');proc.append(detail)}move(trace,detail)}
 }
 function linkAnnualRows(host){
  const annual=host.querySelector('.annualTrustView');
  annual?.querySelectorAll('.annualDecisionCard').forEach(card=>{
   const year=card.dataset.annualYear;if(!yearList([year]).length)return;
   mark(card,'module-year-'+year);
   const procedure=card.querySelector('.annualDecisionProcedure');
   const matches=[...host.querySelectorAll('.processThreadCard')].filter(node=>node.dataset.moduleYears?.split(' ').includes(year));
   for(const node of matches){
    const label=node.querySelector('.processThreadHero h3')?.textContent||'Parcours';
    procedure?.insertAdjacentHTML('beforeend',jump('case','Voir '+label,`data-module-target="${E(node.id)}"`));
   }
   const sections=card.querySelectorAll('.annualDecisionEvidence>section');
   sections[0]?.insertAdjacentHTML('beforeend',jump('analysis','Examiner les motifs','data-module-target="module-motifs"'));
   sections[1]?.insertAdjacentHTML('beforeend',jump('documents','Consulter les sources','data-module-target="module-document-library"'));
  });
  annual?.querySelectorAll('tbody tr').forEach(row=>{
   const year=(row.querySelector('.annualYear')?.textContent||'').trim();if(!yearList([year]).length)return;
   mark(row,'module-year-'+year);
   const cells=row.querySelectorAll('td');
   if(cells[1]&&!cells[1].querySelector('.moduleJump'))cells[1].insertAdjacentHTML('beforeend',jump('case','Voir le parcours →','data-module-target="module-processes"'));
   if(cells[4]&&!cells[4].querySelector('.moduleJump'))cells[4].insertAdjacentHTML('beforeend',jump('analysis','Examiner les motifs →','data-module-target="module-motifs"'));
   if(cells[5]&&!cells[5].querySelector('.moduleJump'))cells[5].insertAdjacentHTML('beforeend',jump('documents','Toutes les sources →','data-module-target="module-document-library"'));
  });
 }
 function identifyDocuments(host){
  const sources=pane(host,'documents');if(!sources)return;
  sources.querySelectorAll('.documentLibraryCard').forEach(card=>{
   const button=card.querySelector('[data-action="open-document-analysis"]'),target=documentTarget(button?.dataset.id);if(target)mark(card,target);
  });
 }
 function linkMotifs(host,f){
  const analysis=pane(host,'analysis'),groups=analysis?.querySelectorAll('.dossierMotifGroup')||[];
  const intro=analysis?.querySelector('.consultantLearningIntro');mark(intro,'module-knowledge');
  const first=groups[0]||analysis?.querySelector('[data-action="add-motif"]')?.closest('.sectionHead');mark(first,'module-motifs');
  analysis?.querySelectorAll('.motifRow').forEach(row=>{
   const id=row.querySelector('[data-action="edit-motif"]')?.dataset.id,m=(f.motifs||[]).find(x=>String(x.id)===String(id));
   if(!m)return;mark(row,'module-motif-'+String(m.id).replace(/[^\w-]/g,''));
   const links=section('moduleMotifSources');links.innerHTML=motifEvidenceLinks(f,m);row.append(links);
  });
  // The previous location notice describes the old organization; replace it with an actual route.
  analysis?.querySelectorAll('.infoBanner.compact').forEach(node=>{if(node.textContent.includes('Suivi opérationnel déplacé')){node.textContent='';node.insertAdjacentHTML('beforeend',jump('documents','Consulter les lignes de suivi originales →','data-module-target="module-source-records"'))}});
 }
 function timelinePreview(phases, groupedByYear=false){
  const steps=new Map();
  for(const phase of phases)for(const event of phase.events||[]){
   const date=event.event_date;
   if(!/^\d{4}-\d{2}-\d{2}$/.test(date||''))continue;
   const label=root.eventUiLabel?.(event)||event.stage_label||phase.short_label||phase.label;
   if(!label)continue;
   const years=groupedByYear?yearList(String(event.fiscal_years||'').match(/\b(?:19|20)\d{2}\b/g)||phase.years):[];
   const marker={date,label,years,estimated:!!event.synthetic_anchor};
   steps.set(JSON.stringify([phase.id,date,label,marker.estimated,marker.years]),marker);
  }
  const ordered=[...steps.values()].sort((a,b)=>a.date.localeCompare(b.date));
  if(!ordered.length)return '';
  const markers=ordered.length>4?[ordered[0],null,...ordered.slice(-2)]:ordered;
  return `<ol class="journeyPreview" aria-label="Jalons datés du parcours">${markers.map(m=>m?`<li><time datetime="${E(m.date)}">${E(m.date.split('-').reverse().join('/'))}</time><span>${E(m.label)}${m.years.length?' · '+E(m.years.join(' / ')):''}${m.estimated?' · à confirmer':''}</span></li>`:`<li class="journeyPreviewMore"><span>+${ordered.length-3} jalons</span></li>`).join('')}</ol>`;
 }
 function identifyProcedures(host,f){
  const threads=typeof root.timelineThreads==='function'?root.timelineThreads(f):[];
  host.querySelectorAll('.processThreadCard').forEach((card,index)=>{
   mark(card,'module-process-'+index);
   const thread=threads[index],phases=thread&&typeof root.threadProcesses==='function'?root.threadProcesses(f,thread):[];
   const preview=timelinePreview(phases,thread?.grouped_by_year);
   if(preview)card.querySelector(':scope>.processThreadHero')?.insertAdjacentHTML('afterend',preview);
   card.dataset.moduleProcedures=[...new Set(phases.map(p=>p.type).filter(Boolean))].join(' ');
   card.dataset.moduleYears=yearList(thread?.years).join(' ');
   card.querySelectorAll('.yearMotifs').forEach(motifs=>{motifs.insertAdjacentHTML('beforeend',motifs.classList.contains('candidate')?jump('documents','Vérifier le suivi source →','data-module-target="module-source-records"'):jump('analysis','Ouvrir les motifs et leurs pièces →','data-module-target="module-motifs"'))});
  });
 }
 function compactProcedures(host){
  host.querySelectorAll('.processThreadCard').forEach((card,index)=>{
   const hero=card.querySelector(':scope>.processThreadHero');if(!hero)return;
   const detail=document.createElement('details');for(const attr of card.attributes)detail.setAttribute(attr.name,attr.value);
   detail.classList.add('moduleProcessDisclosure');detail.open=false;
   const summary=document.createElement('summary');summary.className='moduleProcessSummary';summary.append(hero);const preview=card.querySelector(':scope>.journeyPreview');if(preview)summary.append(preview);detail.append(summary);
   const years=(card.dataset.moduleYears||'').split(' ').filter(Boolean),paragraph=hero.querySelector('p');if(paragraph)paragraph.textContent=years.length?'Exercices '+years.join(' · '):'Exercice à préciser';
   const eyebrow=hero.querySelector('.eyebrow');if(eyebrow)eyebrow.textContent='Procédure '+(index+1);
   while(card.firstChild)detail.append(card.firstChild);card.replaceWith(detail);
   detail.querySelectorAll('.processThreadSectionTitle').forEach(node=>node.remove());
   detail.querySelectorAll('.yearMotifs').forEach(node=>{const supplement=fold('Motifs associés à cette procédure');node.before(supplement);supplement.append(node)});
   detail.querySelectorAll('.compactStepGroup').forEach(node=>node.open=false);
   const help=detail.querySelector('.compactTimelineIntro>small');
   if(help){if(index)help.remove();else{const explanation=fold('Comment lire les sources','moduleEvidenceHelp');help.before(explanation);explanation.append(help)}}
  });
 }
 function restoreDisclosures(host,fid){
  const key=node=>{
   const event=node.matches('.compactStepGroup')?node.querySelector('[data-action="edit-event"]')?.dataset.id:'';
   return fid+'|'+(node.closest('.moduleProcessDisclosure')?.id||'')+'|'+(event?'event:'+event:node.id||node.className+'|'+node.querySelector(':scope>summary')?.textContent.trim());
  };
  host.querySelectorAll('details').forEach(node=>{const id=key(node);node.dataset.disclosureKey=id;if(disclosureState.has(id))node.open=disclosureState.get(id)});
  host.addEventListener('toggle',event=>{const node=event.target;if(node.isConnected&&node.dataset?.disclosureKey)disclosureState.set(node.dataset.disclosureKey,node.open)},true);
 }
 function coverageHtml(coverage){
  if(!coverage?.length)return '';
  const count=coverage.filter(d=>d.covered).length;
  return `<details id="module-piece-coverage"><summary>Couverture documentaire · ${count} / ${coverage.length} pièces avec informations sourcées</summary><ul>${coverage.map(d=>`<li><button type="button" class="textBtn" data-action="open-document-analysis" data-id="${Number(d.document_id)}">${E(d.filename)}</button> · ${E(d.reason)}</li>`).join('')}</ul></details>`;
 }
 function factsHtml(f){
  if(!f.piece_facts?.length)return '';
  const groups=new Map(),files=new Map((f.documents||[]).map(d=>[Number(d.id),d.filename]));
  for(const fact of f.piece_facts){
   if(!groups.has(fact.topic))groups.set(fact.topic,[]);
   groups.get(fact.topic).push(fact);
  }
  const observation=x=>`<li><strong>${E([x.status,x.kind].filter(Boolean).join(' · '))}</strong>${x.summary?`<p>${E(x.summary)}</p>`:''}${x.quote&&x.quote!==x.summary?`<blockquote>${E(x.quote)}</blockquote>`:''}${root.documentLink(Number(x.document_id),x.page,files.get(Number(x.document_id))||'Voir la pièce')}</li>`;
  return `<section class="contextFacts"><h4>Observations des pièces du dossier</h4>${[...groups].map(([theme,facts])=>`<section><h5>${E(theme)}</h5><ul>${observation(facts[0])}</ul>${facts.length>1?`<details><summary>Autres observations (${facts.length-1})</summary><ul>${facts.slice(1).map(observation).join('')}</ul></details>`:''}</section>`).join('')}</section>`;

 }
 function reorganize(host,f,tab){
  configureTabs(host);
  const overview=pane(host,'overview'),proc=pane(host,'case'),decisions=pane(host,'decisions'),sources=pane(host,'documents'),analysis=pane(host,'analysis'),quality=pane(host,'quality');
  host.classList.add('moduleWorkspace');
  if(f.piece_coverage?.length||f.piece_facts?.length)analysis.querySelector('[data-context-observations]')?.insertAdjacentHTML('beforeend',factsHtml(f)+coverageHtml(f.piece_coverage));
  if(f.piece_coverage?.length){
   const count=f.piece_coverage.filter(d=>d.covered).length;
   overview.insertAdjacentHTML('afterbegin',jump('analysis',`Analyse des pièces · ${count}/${f.piece_coverage.length} avec informations sourcées`,'data-module-target="module-piece-coverage"'));
  }
  overview.insertAdjacentHTML('afterbegin',root.annualIsCards?.(f)||'');
  overview.insertAdjacentHTML('beforeend',root.SIEGateParticipants?.rosterHtml?.(f)||'');
  // Financial detail and qualification have one destination per exercise.
  move(mark(proc.querySelector('.annualTrustView'),'module-annual-decisions'),decisions);
  move(mark(proc.querySelector('.dossierFinanceBlock'),'module-finance'),decisions);
  const decisionButton=host.querySelector('.consultantHeaderActions [data-sg-open-family]');
  const decisionTools=section('moduleDecisionTools');decisionTools.innerHTML='<span class="moduleToolLabel">Arbitrage par exercice</span>';
  if(decisionButton){decisionButton.textContent='Consulter / qualifier les décisions';decisionTools.append(decisionButton)}
  // Keep identity/coverage corrections and comments together, including their existing controls.
  move(mark(proc.querySelector('.curatedQuality'),'module-quality-alerts'),quality);
  const coverage=proc.querySelector('.yearCoverageBoard');if(coverage){const detail=fold('Vérifier la couverture des exercices','moduleCoverage');detail.append(coverage);quality.append(detail)}
  move(mark(proc.querySelector('.caseCommentWorkspace'),'module-comments'),quality);
  const qualityActions=section('moduleQualityActions');qualityActions.innerHTML=`<div><h3>Corriger le dossier à la source</h3></div><div>${`<button type="button" class="btn secondary small" data-action="edit-family" data-id="${E(f.id)}">Corriger l’identité</button>`}${jump('documents','Affectation des pièces →','data-module-target="module-document-library"')}${jump('decisions','Décisions annuelles →','data-module-target="module-annual-decisions"')}</div>`;quality.prepend(qualityActions);
  // Raw follow-up rows and their structured interpretation live beside the source files.
  const sourceRecords=fold('Commentaires complémentaires','moduleSourceRecords');mark(sourceRecords,'module-source-records');sources.append(sourceRecords);
  const digest=proc.querySelector('.sourceDigest');move(digest,sourceRecords);
  
  const ops=proc.querySelector('.opsIntelCard');if(ops){const detail=fold('Lecture structurée des commentaires du suivi');detail.append(ops);sourceRecords.append(detail)}
  const history=proc.querySelector('.operationalHistory')?.closest('details');move(history,sourceRecords);
  // Remove only emptied structural shells left by the moves.
  proc.querySelectorAll(':scope > details').forEach(detail=>{if(detail.children.length===1&&detail.firstElementChild?.tagName==='SUMMARY')detail.remove()});
  mark(sources.querySelector('.consultantDocHeader'),'module-document-library');
  // Document readings and comparisons contribute to analysis; their PDF actions stay live.
  const curated=sources.querySelector('.curatedEvidence');if(curated){const detail=fold('Lectures documentées · constats et limites','moduleDocumentReadings');mark(detail,'module-document-readings');detail.append(curated);analysis.append(detail)}
  const actorNodes=[...sources.querySelectorAll('.relatedActors,.regionMini')];if(actorNodes.length){const detail=fold('Territoire et intervenants');actorNodes.forEach(node=>move(node,detail));analysis.append(detail)}
  const library=sources.querySelector('.documentLibrary');if(library)library.parentElement.insertBefore(sourceRecords,library.nextSibling);
  if(!digest&&!ops&&!history)sourceRecords.remove();
  // One chronology, indexed by the existing annual evidence matrix.
  const index=section('moduleAnnualIndex'),procedureMap=fold('Exercices et voies identifiées','moduleProcedureMap');mark(procedureMap,'module-procedure-index');procedureMap.append(index);proc.prepend(procedureMap);placeProcedureSupport(host);
  const primary=mark(proc.querySelector('.consolidatedProcessesPrimary'),'module-processes');
  if(primary){const title=primary.querySelector('h2'),text=primary.querySelector('.sectionHead p');if(title)title.textContent='Chronologie des procédures';if(text)text.textContent='Jalons et pièces de chaque voie.'}
  const procIntro=proc.querySelector(':scope > .sectionHead');if(procIntro){const title=procIntro.querySelector('h3'),text=procIntro.querySelector('p');if(title)title.textContent='Jalons et échanges';if(text)text.textContent='Ajoutez ou corrigez une étape dans son parcours ; les décisions et les enjeux restent individualisés par exercice.'}
  if(procIntro){procIntro.querySelectorAll('[data-editor-action="new-note"],[data-editor-action="new-year"]').forEach(button=>{if(button.dataset.editorAction==='new-note')qualityActions.lastElementChild.append(button);else decisionTools.append(button)})}
  if(decisionTools.querySelector('button'))decisions.prepend(decisionTools);
  if(procIntro){procIntro.querySelector(':scope>div:first-child')?.remove();procIntro.querySelector('[data-action="family-tab"][data-tab="documents"]')?.remove();}
  // Thread headings now describe navigation instead of a second financial grid.
  primary?.querySelectorAll('.processThreadSectionTitle:not(.timelineTitle)').forEach(node=>{const small=node.querySelector('small'),title=node.querySelector('b');if(small)small.textContent='Exercices concernés';if(title)title.textContent='Consulter les décisions et enjeux annuels'});
  const context=cfContext(f);if(context){const badge=section('moduleContext');badge.innerHTML=context;overview.prepend(badge)}
  const learningIntro=analysis.querySelector('.consultantLearningIntro');if(learningIntro){const detail=fold('Connaissances et propositions','moduleKnowledgeDetail'),next=learningIntro.nextElementSibling;detail.append(learningIntro);if(next?.matches('.learningPipelineList,.empty'))detail.append(next);analysis.append(detail)}
  const motiveBrief=overview.querySelector('.aiMotiveOverview');if(motiveBrief){const detail=fold('Motifs à examiner','moduleMotiveBrief');motiveBrief.before(detail);detail.append(motiveBrief)}
  heading(overview,'Essentiel','');
  const completed=[];
  const outcomes={favorable:'Favorable',defavorable:'Défavorable',favorable_partiel:'Partiellement favorable',mixte:'Issues mixtes'};
  if(f.snapshot?.lifecycle==='cloture')completed.push(['Dossier clôturé',outcomes[f.snapshot.outcome]||'Issue à préciser','Selon le suivi du dossier']);
  const processes=f.journeys?.processes||[];
  for(const control of processes.filter(p=>p.type==='CF')){
   const continuation=processes.find(p=>p.type==='CONTENTIEUX'&&p.origin_process_id===control.id);
   if(continuation)completed.push(['Contrôle fiscal clôturé','Passage au contentieux',(control.years||[]).join(' · ')]);
  }
  if(completed.length)proc.insertAdjacentHTML('afterbegin',`<section class="closedPath"><h3>Issues des éléments clôturés</h3><ul>${completed.map(([label,result,context])=>`<li>${E(label)} → <b>${E(result)}</b> <small>${E(context)}</small></li>`).join('')}</ul></section>`);
  // Start with the chronology. Keep the annual cross-reference after it.
  if(primary&&procedureMap)primary.after(procedureMap);
  heading(proc,'Vue par parcours','');
  heading(decisions,'Vue par année','');
  heading(sources,'Déposer des documents','');
  if(!sources.querySelector('[data-editor-action="import-here"]'))sources.querySelector('.modulePaneHeader').insertAdjacentHTML('beforeend',`<button class="btn" type="button" data-editor-action="import-here" data-fid="${E(f.id)}">Ajouter des pièces</button>`);
  heading(analysis,'Analyse & motifs','');
  heading(quality,'Notes et corrections','');
  identifyProcedures(host,f);linkAnnualRows(host);identifyDocuments(host);linkMotifs(host,f);
  compactProcedures(host);
  restoreDisclosures(host,f.id);
  addBridge(analysis,`<button type="button" class="btn secondary small" data-action="nav-view" data-view-link="learning">Connaissances partagées →</button>`);
  // Never offer a dead local anchor on dossiers without that type of content.
  host.querySelectorAll('.moduleSectionNav a').forEach(link=>{if(!document.getElementById(link.dataset.moduleAnchor))link.remove()});
  selectTab(host,tab);root.IPBoxFront?.enhance(host);
 }
 root.IPBox.extend('threadFinanceHtml',threadFinanceLinks,{id:'module_workspace',mode:'replace'});
 root.IPBox.extend('renderFamilyModal',function(next,f,tab){
  observer?.disconnect();currentFamily=f;
  const wanted=resolveTab(tab||'overview'),result=next(f,['decisions','quality'].includes(wanted)?'overview':wanted),host=document.querySelector('#content .familyWorkspace');
  if(!host||!f?.id)return result;
  reorganize(host,f,wanted);
  // A retried annual matrix is inserted by its owning module; keep it in its index.
  if(root.MutationObserver){observer=new root.MutationObserver(()=>{observer.disconnect();placeProcedureSupport(host);observer.observe(host,{childList:true,subtree:true})});observer.observe(host,{childList:true,subtree:true})}
  return result;
 },{id:'module_workspace',mode:'around'});
 function focusDestination(button){
  const host=document.querySelector('#content .familyWorkspace');if(!host)return;
  const active=resolveTab(button.dataset.tab);selectTab(host,active);
  const procedure=button.dataset.moduleProcedure,year=button.dataset.moduleYear;
  const process=procedure?[...host.querySelectorAll('.processThreadCard')].find(card=>(card.dataset.moduleProcedures||'').split(' ').includes(procedure)&&(!year||(card.dataset.moduleYears||'').split(' ').includes(year))):null;
  const id=process?.id||(procedure?'module-processes':button.dataset.moduleDocument?documentTarget(button.dataset.moduleDocument):year&&yearList([year]).length?'module-year-'+year:button.dataset.moduleTarget);
  let target=id?document.getElementById(id):null;
  if(target&&!host.contains(target))target=null;
  if(!target)target=pane(host,active)?.querySelector('.modulePaneHeader');
  if(!target)return;
  for(let node=target;node&&node!==host;node=node.parentElement)if(node.tagName==='DETAILS')node.open=true;
  target.tabIndex=-1;target.focus({preventScroll:true});target.scrollIntoView({block:'start',behavior:root.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
 }
 document.addEventListener('click',event=>{
  const anchor=event.target.closest('[data-module-anchor]');if(anchor){event.preventDefault();const target=document.getElementById(anchor.dataset.moduleAnchor);if(target){for(let node=target;node;node=node.parentElement)if(node.tagName==='DETAILS')node.open=true;target.tabIndex=-1;target.focus({preventScroll:true});target.scrollIntoView({block:'start',behavior:'smooth'})}return}
  const button=event.target.closest('[data-action="family-tab"]');if(!button)return;
  // Core switches panels and flow.js writes the address before this focus move.
  if(button.dataset.moduleTarget||button.dataset.moduleDocument||button.dataset.moduleYear)queueMicrotask(()=>focusDestination(button));
 });
 // Older qualification links still use the process/finance aliases.
 document.addEventListener('click',event=>{const button=event.target.closest('.familyWorkspace [data-action="family-tab"]');if(button&&['finance','process'].includes(button.dataset.tab))button.dataset.tab=resolveTab(button.dataset.tab)},true);
})(typeof window!=='undefined'?window:globalThis);
