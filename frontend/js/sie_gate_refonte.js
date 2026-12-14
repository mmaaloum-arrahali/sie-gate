/* SIE Gate : decisions par exercice, correction ciblée, rounds et analyse des sources.
   Ajout non destructif ; les API métier existantes restent disponibles. */
(()=>{'use strict';
 const E=x=>esc(String(x??''));
 const S={records:[],filtered:[],scope:'home',status:'all',query:'',region:'',year:'',device:'',matrix:null,page:1,request:0,familyRecords:[],loadedCount:0,totalCount:0,traceability:{},ready:false};
 let pendingAnnualMount=Promise.resolve();
 const D={accepte:'Remboursé / admis',refuse_redresse:'Refusé / redressé',en_cours:'En cours',a_qualifier:'À fiabiliser'};
 const opts=(items,sel)=>items.map(v=>`<option value="${E(v)}" ${String(sel)===String(v)?'selected':''}>${E(v)}</option>`).join('');
 const unique=items=>[...new Set(items.filter(Boolean))].sort((a,b)=>String(a).localeCompare(String(b),'fr'));
 const admin=()=>typeof API!=='undefined'&&API.profile?.().role==='admin';
 const sourceInfo=x=>admin()?`<div class="sgSources">${(x.source_rows||[]).map(s=>`<article><b>${E(s.file)}</b> <small>ligne ${Number(s.line||0)} · ${E(s.state)}</small>${s.problematic?`<p>${E(s.problematic)}</p>`:''}<button class="sgLink" data-action="sg-open-source" data-source-id="${Number(s.id)}">Consulter la ligne source →</button></article>`).join('')||'<p>Aucun fichier de suivi associé — rapprochement financier à vérifier.</p>'}</div>`:'';
 const record=x=>`<article class="sgRecord"><div class="sgRecordTop"><div><b>${E(x.company)}</b><small>${E(x.fiscal_year)} · ${E(x.device)} · ${E(x.region||'Région à qualifier')} · ${E((x.procedures||[]).join(' / ')||'Voie non qualifiée')}</small></div><span class="sgState ${x.decision_basis==='inference_recours_ta_a_confirmer'?'presumed':E(x.decision)}">${E(x.decision_basis==='inference_recours_ta_a_confirmer'?'Position avant recours · à confirmer':D[x.decision]||x.decision)}</span></div><p class="sgSub">${E(x.subtype||'Qualification en attente')}${x.litigation_history?' · Recours historique identifié':''}</p>${x.dominant_issue?`<p class="sgMotive"><b>Motif dominant :</b> ${E(x.dominant_issue.text)} <span>(${E(x.dominant_issue.source_kind==='suivi'?'suivi non documenté':'qualification')})</span></p>`:''}${x.discrepancies?.length?`<p class="sgWarning">${x.discrepancies.map(E).join(' · ')}</p>`:''}<div class="sgActions"><button class="btn small" data-sg-action="edit-decision" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}">Qualifier</button><button class="btn secondary small" data-sg-action="steps" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}">Rounds & questions</button><button class="btn secondary small" data-action="open-family" data-id="${E(x.family_id)}">Fiche dossier</button>${admin()?`<details class="sgSourceFold"><summary>${Number(x.source_count||0)} fichier(s) · Voir les valeurs originales</summary>${sourceInfo(x)}</details>`:''}</div></article>`;
 const dossierCard=g=>`<section class="sgDossierGroup"><header><div><h3>${E(g.company)}</h3><span>${g.records.length} exercice(s) / situation(s)</span></div><button type="button" class="btn secondary small" data-action="open-family" data-id="${E(g.family_id)}">Fiche dossier →</button></header><div class="sgAnnualRows">${g.records.map((x,i)=>`<details class="sgAnnualRow"${g.records.length===1?' open':''}><summary><b>${E(x.fiscal_year)}</b><span>${E((x.procedures||[]).join(' / ')||'Voie à qualifier')}</span><span class="sgState ${x.decision_basis==='inference_recours_ta_a_confirmer'?'presumed':E(x.decision)}">${E(x.decision_basis==='inference_recours_ta_a_confirmer'?'Position avant recours · à confirmer':D[x.decision]||x.decision)}</span><i aria-hidden="true">⌄</i></summary>${record(x)}</details>`).join('')}</div></section>`;
 const baseRows=()=>SIEGateModel.filter(S.records,S,null,true);
 const inferredCount=()=>baseRows().filter(x=>x.decision_basis==='inference_recours_ta_a_confirmer').length;
 const countFor=key=>baseRows().filter(x=>key==='all'||(key==='review'?x.needs_review:x.decision===key)).length;
 const controls=()=>`<div class="sgFilterRow"><label>Rechercher dans les décisions IP BOX<input type="search" data-sg-filter="query" value="${E(S.query)}" placeholder="Entreprise, motif ou exercice" /></label><span class="badge blue">Suivi IP BOX uniquement</span><button class="btn secondary small" data-sg-action="reset">Effacer ces critères</button></div>`;
 const top=()=>`<section class="sgHub" aria-label="SIE Gate · qualification et fiabilisation"><div class="sgHeading"><div><div class="eyebrow">SIE GATE · PILOTAGE FIABILISÉ</div><h2>Décisions IP BOX par exercice</h2><p>Un dossier, ses exercices et ses situations annuelles. Le périmètre commun reste celui affiché en haut ; la recherche et les catégories ci-dessous affinent uniquement les décisions.</p></div><div class="sgExports"><button class="btn secondary small" data-sg-action="export-visible">Exporter ces décisions (CSV)</button><details><summary>Rapports complets</summary><a href="/api/sie-gate/export.xlsx" download>Excel · portefeuille complet</a><a href="/api/sie-gate/export.html" target="_blank" rel="noopener">Rapport imprimable · portefeuille complet</a></details></div></div><div class="sgMetrics">${[['all','Périmètre'],['accepte','Remboursés / admis'],['refuse_redresse','Refus / positions à confirmer'],['en_cours','En instruction'],['review','À fiabiliser']].map(([k,l])=>`<button type="button" data-sg-action="bucket" data-sg-bucket="${k}" class="sgMetric ${S.status===k?'selected':''}"><b>${countFor(k)}</b><span>${l}</span></button>`).join('')}</div><p class="sgCaution" id="sgCaution">Dont <b>${inferredCount()}</b> situations présumées défavorables avant recours TA, à confirmer par les sources. Ce ne sont pas des rejets validés sur pièces.</p>${controls()}<div class="sgResults" id="sgResults" aria-live="polite"></div><details class="sgMethod"><summary>Définition des compteurs et traçabilité</summary><p>Compteurs par dossier × exercice IP BOX ; plusieurs lignes peuvent appartenir à une même entreprise. Les avis de suivi sont conservés à part des décisions attestées. Une PR n'est pas un redressement devenu définitif ; une DIC postérieure ne révoque pas mécaniquement une admission préalable. Toute contradiction est présentée pour revue.</p></details></section>`;
 const redraw=()=>{
  const root=document.querySelector('.sgHub');if(!root)return;
  const list=S.filtered=SIEGateModel.filter(S.records,S);
  const counts=root.querySelector('.sgMetrics');
  if(counts){const wrap=document.createElement('div');wrap.innerHTML=top();counts.replaceWith(wrap.querySelector('.sgMetrics'));}
  const denominator=baseRows().length;
  root.querySelectorAll('.sgMetric').forEach(button=>{
   const description=button.dataset.sgBucket==='all'?`${denominator} unités dossier × exercice × dispositif après les critères locaux. Clic : toutes les décisions.`:`Base commune : ${denominator} unités dossier × exercice × dispositif. Clic : filtrer cette catégorie sans changer les autres compteurs.`;
   button.title=description;
   const note=document.createElement('small');note.textContent=`Base : ${denominator} décisions · cliquer pour filtrer`;button.append(note);
  });
  const scopeNote=document.querySelector('#biLocalDecisionScope');
  const criteria=[S.query?`recherche : ${S.query}`:'',S.device?`dispositif : ${S.device}`:'',S.status!=='all'?`catégorie : ${S.status==='review'?'À fiabiliser':D[S.status]||S.status}`:''].filter(Boolean).join(' · ')||'aucun critère supplémentaire';
  if(scopeNote)scopeNote.textContent=`Décisions uniquement : ${criteria} · ${list.length} décisions / ${new Set(list.map(x=>x.family_id)).size} dossiers. Carte, montants et frises : périmètre commun inchangé.`;
  const caution=root.querySelector('#sgCaution');
  if(caution){caution.hidden=!inferredCount();caution.textContent=`${inferredCount()} position(s) défavorable(s) présumée(s) avant recours dans ce périmètre, à confirmer sur pièces.`;}
  const pages=Math.max(1,Math.ceil(SIEGateModel.group(list).length/15));S.page=Math.min(S.page,pages);
  const result=root.querySelector('#sgResults');
  if(result)result.innerHTML=`<div class="sgResultHead"><b>${list.length} décision(s) annuelle(s) · ${new Set(list.map(x=>x.family_id)).size} dossier(s)</b><span>À fiabiliser est un indicateur transversal, non une catégorie à additionner.</span></div><div class="sgRecordList">${SIEGateModel.group(list).slice((S.page-1)*15,S.page*15).map(dossierCard).join('')||'<div class="empty">Aucune décision pour ces critères. Modifiez les filtres ou effacez les critères annuels.</div>'}</div><nav class="sgPagination" aria-label="Pages des décisions"><button class="btn secondary small" data-sg-action="previous" ${S.page===1?'disabled':''}>Précédent</button><span>Page ${S.page} / ${pages}</span><button class="btn secondary small" data-sg-action="next" ${S.page===pages?'disabled':''}>Suivant</button></nav>`;
 };
 async function mount(view){
  if(view!=='bi'||state.biLens!=='decisions')return;
  const host=document.querySelector('#sgAnnualHost');if(!host)return;
  const request=++S.request;S.scope=view;S.ready=false;
  const bi=state.biData,year=state.biFilters?.year||'';
  try{
   const data=await API.call('/api/sie-gate/overview?limit=3000',{cacheTtl:0,timeout:30000});
   if(request!==S.request||state.view!==view||!host.isConnected)return;
   S.records=SIEGateModel.filter(data.records||[],{year},bi?.families||[]);
   S.loadedCount=(data.records||[]).length;S.totalCount=Number(data.summary?.couples??S.loadedCount);S.traceability=bi?.traceability||{filters:bi?.filters||{}};S.ready=true;
   S.familyRecords=[];S.page=1;host.innerHTML=top();redraw();if((data.summary?.couples||0)>(data.records||[]).length){const note=document.createElement('p');note.className='sgCaution';note.textContent='Le portefeuille dépasse 3 000 décisions : cette vue est partielle. Les compteurs affichés portent uniquement sur les lignes chargées.';host.prepend(note);}
  }catch(err){if(request===S.request&&host.isConnected)host.innerHTML=`<p role="alert">Décisions indisponibles : ${E(err.message)}</p><button class="btn secondary" data-sg-action="retry">Réessayer</button>`;}
 }
 const sel=(id,choices,value)=>`<select id="${id}">${choices.map(([v,l])=>`<option value="${E(v)}" ${value===v?'selected':''}>${E(l)}</option>`).join('')}</select>`;
 const decisionForm=x=>{
   modal(`<div class="eyebrow">Fiabilisation immédiate · ${E(x.fiscal_year)} / ${E(x.device)}</div><h2>${E(x.company)}</h2><p class="muted">Corriger uniquement cet exercice et ce dispositif. Les fichiers importés restent inchangés ; la correction est historisée et prioritaire dans le reporting.</p>${x.discrepancies.length?`<div class="warningBanner"><b>Écarts entre sources</b><p>${x.discrepancies.map(E).join(' · ')}</p></div>`:''}<div class="sgEditSources">${sourceInfo(x)}</div><div class="formGrid"><label class="field"><span>Décision retenue</span>${sel('sgDecision',Object.entries(D),x.decision)}</label><label class="field"><span>Qualification précise (libre)</span><input id="sgSubtype" value="${E(x.subtype)}" placeholder="Ex. Accepté après contrôle fiscal" /></label><label class="field span2"><span>Référence / pièce fondant la correction</span><input id="sgEvidence" value="${E(x.manual_evidence||'')}" placeholder="N° document, courrier, page, ligne source…" /></label><label class="field span2"><span>Justification de l’arbitrage (obligatoire)</span><textarea id="sgNote" rows="3">${E(x.manual_note||'')}</textarea></label></div><div class="formActions"><button class="btn" data-sg-action="save-decision" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}">Enregistrer et recalculer</button><button class="btn secondary" data-sg-action="steps" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}">Qualifier les rounds</button></div>`,true);
   document.querySelector('#sgDecision')?.focus();
 };
 const find=(id,year,device)=>[...S.familyRecords,...S.records].find(x=>x.family_id===id&&x.fiscal_year===year&&x.device===device) || (S.stepFamily?.family_id===id?{...S.stepFamily,fiscal_year:year,device}:null);
 async function refreshBI(){
  // renderBI refreshes the common scope; its extension also reloads annual rows.
  await renderBI();
  await pendingAnnualMount;
 }
 async function saveDecision(b){const x=find(b.dataset.sgId,b.dataset.sgYear,b.dataset.sgDevice);if(!x||b.disabled)return;
   const field=document.querySelector('#sgNote'),note=field.value.trim();
   if(note.length<8){
    const message='Ajoutez une justification d’au moins 8 caractères.';
    if(field.setCustomValidity){
     field.setCustomValidity(message);field.reportValidity();field.focus();
     field.addEventListener('input',()=>field.setCustomValidity(''),{once:true});
    }else toast(message);
    return;
   }
   b.disabled=true;
   try{await API.json('POST','/api/sie-gate/decisions',{family_id:x.family_id,fiscal_year:x.fiscal_year,device:x.device,decision:document.querySelector('#sgDecision').value,subtype:document.querySelector('#sgSubtype').value,evidence:document.querySelector('#sgEvidence').value,note});S.familyRecords=[];closeModal();if(state.view==='bi')await refreshBI();else if(state.view==='family')await openFamily(x.family_id,'decisions');toast('Correction enregistrée et indicateurs recalculés.');}
   catch(err){toast(err.detail||err.message||'Correction refusée');}
   finally{b.disabled=false;}
 }
 const stepForm=(x,step)=>`<div class="eyebrow">${step?'Corriger le round':'Ajouter une étape'} · ${E(x.company)} · ${E(x.fiscal_year)}</div><h2>Questions, réponses et orientation</h2><p class="muted">DIC et CF : chaque round et chaque question sont individualisés. Laissez le numéro vide pour commencer le round suivant. Pour compléter un échange, indiquez son numéro.</p><div class="formSections">
<fieldset class="formSection"><legend>Parcours et round</legend><div class="formGrid">
<label class="field"><span>Exercice concerné</span><input id="sgStepYear" type="number" min="2000" max="2099" value="${E(step?.fiscal_year||x.fiscal_year)}" required></label>
<label class="field"><span>Voie procédurale</span>${sel('sgStepType',['DIC','CF','RPC','RH1','RH2','MEDIATION','TA','CAA','PR','AUTRE'].map(y=>[y,y]),step?.procedure_type||(x.procedures||[]).find(p=>['DIC','CF','RPC','TA','CAA','PR'].includes(p))||'AUTRE')}</label>
<label class="field"><span>Numéro de round</span><input type="number" min="1" max="100" id="sgRound" placeholder="Round suivant" value="${E(step?.round_number??'')}" /></label>
<label class="field"><span>Date du jalon</span><input type="date" id="sgStepDate" value="${E(step?.date||'')}" /></label>
<label class="field"><span>État</span>${sel('sgStepState',[['non_qualifiee','À qualifier'],['ouverte','Ouvert'],['reponse','Réponse reçue'],['cloturee','Clôturé']],step?.state||'non_qualifiee')}</label>
</div></fieldset>
<fieldset class="formSection"><legend>Demande et réponse</legend><div class="formGrid">
<label class="field span2"><span>Nature de la demande</span>${sel('sgAxis',[['À qualifier','À qualifier'],['Technique','Technique'],['Financier','Financier'],['Procédural','Procédural']],step?.axis||'À qualifier')}</label>
<label class="field span2"><span>Intitulé du jalon</span><input id="sgStepLabel" value="${E(step?.label||'')}" placeholder="Ex. Première demande de justifications R&D" /></label>
<label class="field span2"><span>Question précise</span><textarea id="sgQuestion">${E(step?.question||'')}</textarea></label>
<label class="field span2"><span>Réponse / suite donnée</span><textarea id="sgResponse">${E(step?.response||'')}</textarea></label>
</div></fieldset>
<details class="formDisclosure"><summary>Sources et note</summary>
<div class="formGrid"><label class="field"><span>ID document associé</span><input type="number" min="1" id="sgDocId" value="${E(step?.document_id||'')}" placeholder="Document du dossier" /></label>
<label class="field"><span>ID ligne du suivi</span><input type="number" min="1" id="sgSourceId" value="${E(step?.source_record_id||'')}" placeholder="Ligne de suivi" /></label>
<label class="field span2"><span>Note / limite de lecture</span><textarea id="sgStepNote">${E(step?.note||'')}</textarea></label></div>
</details>
</div><div class="formActions"><button class="btn" data-sg-action="save-step" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}" data-sg-step="${Number(step?.id||0)}">Enregistrer ce round</button><button class="btn secondary" data-sg-action="steps" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}">← Rounds du dossier</button></div>`;
 async function showSteps(x){
  try{const [data,diag]=await Promise.all([API.call('/api/sie-gate/steps?family_id='+enc(x.family_id)+'&year='+enc(x.fiscal_year),{cacheTtl:0}),API.call('/api/procedures/diagnostic?family_id='+enc(x.family_id)+'&year='+enc(x.fiscal_year),{cacheTtl:0}).catch(()=>({processes:[]}))]);
   const steps=(data.steps||[]).filter(s=>s.device===x.device);
   const groups=new Map();
   const states={non_qualifiee:'À qualifier',ouverte:'Ouvert',reponse:'Réponse reçue',cloturee:'Clôturé'};
   for(const step of steps){
    const key=step.procedure_type+' · Round '+step.round_number;
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(step);
   }
   const roundsHtml=Array.from(groups,([title,items])=>`<details><summary>${E(title)} · ${items.length} étape${items.length>1?'s':''}</summary>${items.map(s=>`<article><div><b>${E(s.label)}</b><small>${E(s.date||'Sans date')} · ${E(s.axis)} · ${E(states[s.state]||s.state)}</small>${[s.question,s.response,s.note].map((v,i)=>v?`<p><strong>${['Question','Réponse','Note'][i]}</strong> · ${E(v)}</p>`:'').join('')}</div><button class="btn secondary small" data-sg-action="edit-step" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}" data-sg-step="${Number(s.id)}">Modifier</button><button class="btn secondary small" data-sg-action="delete-step" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}" data-sg-step="${Number(s.id)}">Supprimer</button></article>`).join('')}</details>`).join('');
   const inherited=(diag.processes||[]).filter(p=>['CF','DIC','RPC'].includes(p.type));
   modal(`<div class="eyebrow">Parcours individualisé · ${E(x.company)}</div><h2>${E(x.fiscal_year)} · ${E(x.device)} · ${E((x.procedures||[]).join(' / ')||'Parcours à qualifier')}</h2><p>Les séries de questions sont distinctes, avec leur état, leur thème et la source associée. L'absence de round enregistré ne vaut pas absence de demande.</p><div class="sgStepList">${roundsHtml||'<p class="muted">Aucun round saisi manuellement pour ce couple dossier/exercice. Les étapes héritées restent consultables dans la fiche.</p>'}</div><details class="sgInherited" ${steps.length?'':'open'}><summary>Parcours existant · ${inherited.length} voie(s) et leurs jalons</summary>${inherited.map(p=>`<section class="sgInheritedGroup"><h3>${E(p.type)} · ${E((p.years||[]).join(', '))} — ${Number(p.rounds||0)} jalon(s)</h3><p>${E(p.closure)} · ${E(p.request_theme)}</p>${(p.stage_occurrences||[]).map(t=>`<article><span><b>${E(t.date||'Sans date')}</b> · ${E(t.stage)} : ${E(t.label)}</span>${Number(t.event_id)>0?`<button class="btn secondary small" data-sg-action="edit-existing-step" data-sg-event="${Number(t.event_id)}" data-sg-id="${E(x.family_id)}">Corriger ce jalon</button>`:''}</article>`).join('')}</section>`).join('')||'<p>Pas de jalon historique structuré pour cet exercice.</p>'}</details><div class="formActions"><button class="btn" data-sg-action="new-step" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}">+ Nouveau round / question</button><button class="btn secondary" data-action="open-family" data-id="${E(x.family_id)}">Parcours historique complet</button></div>`,true);
  }catch(err){toast(err.message||'Rounds indisponibles');}
 }
 function participantForm(x,items=[]){return `<div class="eyebrow">Intervenants déclarés · ${E(x.company)}</div><h2>${E(x.fiscal_year)} · ${E(x.device)}</h2><p class="muted">Ajoutez autant d’inspecteurs, directions, SIE ou services que nécessaire pour cette procédure et cet exercice. Ces annotations ne modifient pas les sources.</p><div class="sgStepList">${items.map(p=>`<article><div><b>${E(p.role)} · ${E(p.name)}</b>${p.note?`<small>${E(p.note)}</small>`:''}</div><button class="btn secondary small" data-sg-action="delete-participant" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}" data-sg-participant="${Number(p.id)}">Supprimer</button></article>`).join('')||'<p class="muted">Aucun intervenant déclaré sur cette voie.</p>'}</div><div class="formGrid"><label class="field"><span>Procédure</span>${sel('sgParticipantProcedure',['DIC','CF','RPC','RH1','RH2','MEDIATION','TA','CAA','PR','AUTRE'].map(v=>[v,v]),(x.procedures||[])[0]||'CF')}</label><label class="field"><span>Rôle</span>${sel('sgParticipantRole',[['inspecteur','Inspecteur'],['direction','Direction'],['sie','SIE'],['tribunal','Tribunal / CAA'],['pole','Pôle'],['brigade','Brigade'],['service','Service']], 'inspecteur')}</label><label class="field span2"><span>Nom / libellé</span><input id="sgParticipantName" maxlength="200" placeholder="Ex. Mme Dupont ou DIRCOFI Est"></label><label class="field span2"><span>Note de provenance</span><textarea id="sgParticipantNote" maxlength="1000" placeholder="Source ou précision facultative"></textarea></label></div><div class="formActions"><button class="btn" data-sg-action="save-participant" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}">Ajouter l’intervenant</button><button class="btn secondary" data-sg-action="steps" data-sg-id="${E(x.family_id)}" data-sg-year="${E(x.fiscal_year)}" data-sg-device="${E(x.device)}">← Rounds du dossier</button></div>`}
 async function showParticipants(x){try{const data=await API.call('/api/sie-gate/participants?family_id='+enc(x.family_id)+'&year='+enc(x.fiscal_year),{cacheTtl:0});modal(participantForm(x,(data.participants||[]).filter(p=>p.device===x.device)),true)}catch(err){toast(err.message||'Intervenants indisponibles')}}
 async function saveParticipant(b){const x=find(b.dataset.sgId,b.dataset.sgYear,b.dataset.sgDevice);if(!x)return;const payload={family_id:x.family_id,fiscal_year:x.fiscal_year,device:x.device,procedure_type:document.querySelector('#sgParticipantProcedure').value,role:document.querySelector('#sgParticipantRole').value,name:document.querySelector('#sgParticipantName').value,note:document.querySelector('#sgParticipantNote').value};b.disabled=true;try{await API.json('POST','/api/sie-gate/participants',payload);toast('Intervenant ajouté.');await showParticipants(x)}catch(err){toast(err.detail||err.message||'Erreur de saisie')}finally{b.disabled=false}}
 async function saveStep(b){const x=find(b.dataset.sgId,b.dataset.sgYear,b.dataset.sgDevice);if(!x)return;
   const payload={id:Number(b.dataset.sgStep)||0,family_id:x.family_id,fiscal_year:document.querySelector('#sgStepYear').value,device:x.device,
     procedure_type:document.querySelector('#sgStepType').value,round_number:document.querySelector('#sgRound').value||null,
     label:document.querySelector('#sgStepLabel').value,date:document.querySelector('#sgStepDate').value,
     state:document.querySelector('#sgStepState').value,axis:document.querySelector('#sgAxis').value,
     question:document.querySelector('#sgQuestion').value,response:document.querySelector('#sgResponse').value,
     document_id:document.querySelector('#sgDocId').value||null,source_record_id:document.querySelector('#sgSourceId').value||null,
     note:document.querySelector('#sgStepNote').value};
   b.disabled=true;
   try{await API.json('POST','/api/sie-gate/steps',payload);if(state.view==='bi')await refreshBI();toast('Round enregistré.');await showSteps(find(x.family_id,payload.fiscal_year,x.device)||{...x,fiscal_year:payload.fiscal_year});}
   catch(err){toast(err.detail||err.message||'Erreur de saisie');}
   finally{b.disabled=false;}
 }
 function matrixPanel(data,kind){const vals=(data.cells||[]),regions=unique(vals.map(x=>x.region)),axes=['Technique','Financier','Procédural','À qualifier'];
  return `<div class="sgMatrixTable"><table><thead><tr><th>Région</th>${axes.map(a=>`<th>${E(a)}</th>`).join('')}</tr></thead><tbody>${regions.map(r=>`<tr><th>${E(r)}</th>${axes.map(a=>{const v=vals.find(x=>x.region===r&&x.axis===a),n=v?(kind==='document'?v.documented_count:v.total):0;return `<td><button class="sgCell ${n?'hasCases':''}" data-sg-action="matrix-cell" data-sg-region="${E(r)}" data-sg-axis="${E(a)}" data-sg-kind="${kind}" ${n?'':'disabled'}>${n||'—'}</button></td>`}).join('')}</tr>`).join('')}</tbody></table></div>`;
 }
 async function attachMatrix(){if(state.view!=='learning')return;
  const container=document.querySelector('#content');if(!container)return;
  const scope=window.RPCKnowledgeContext?.snapshot?.()||{},query=new URLSearchParams({region:scope.region||'',fiscal_year:scope.year||'',procedure:scope.procedure||''});
  const data=await API.call('/api/sie-gate/learning-matrix?'+query,{cacheTtl:0,timeout:20000});if(state.view!=='learning')return;S.matrix=data;
  container.querySelector('.sgLearning')?.remove();
  const wrap=document.createElement('section');wrap.className='sgLearning';wrap.innerHTML=`<details class="learningCompare"><summary><span><b>Comparer les motifs par région</b><small>Documents validés et suivi · deux niveaux de preuve distincts</small></span><i aria-hidden="true">+</i></summary><div class="learningCompareBody"><div class="sgHeading"><div><div class="eyebrow">MOTIFS ET DOSSIERS SOURCES</div><h2>Tous les motifs confirmés par région</h2><p>Chaque cellule ouvre les dossiers et toutes les observations confirmées. Un dossier ne compte qu’une fois par axe, même avec plusieurs motifs.</p></div></div><div class="sgMatrixTwin"><article><h3>Motifs confirmés sur documents</h3><p>Observations de pièces validées uniquement.</p>${matrixPanel(data,'document')}</article><article><h3>Vision consolidée documents + suivi</h3><p>Informations de suivi à rapprocher des pièces, hors motifs validés.</p>${matrixPanel(data,'all')}</article></div><p class="muted">${E(data.method)}</p></div></details>`;
  const root=container.querySelector('.ihHub')||container;root.append(wrap);
 }
 function showMatrixCell(region,axis,kind){const cell=S.matrix?.cells?.find(x=>x.region===region&&x.axis===axis);if(!cell)return;
  const motif=(m,fid)=>`<div class="ihEvidence"><b>${E(m.display_label||m.category)}</b>${m.display_label&&m.display_label!==m.category?`<small>Libellé source : ${E(m.category)}</small>`:''}${m.submotive?`<p>${E(m.submotive)}</p>`:''}${m.fact?`<p>${E(m.fact)}</p>`:''}${m.pages?`<small>Pages : ${E(m.pages)}</small>`:''}<div class="ihEvidenceActions">${Number.isSafeInteger(Number(m.id))&&Number(m.id)>0?`<button type="button" class="btn secondary small" data-action="edit-motif" data-id="${Number(m.id)}" data-family="${E(fid)}">Corriger ce motif</button>`:''}${(m.document_ids||[]).map(id=>`<button type="button" class="btn secondary small" data-action="view-document" data-id="${Number(id)}" data-page="${E(String(m.pages||'').match(/\d+/)?.[0]||'')}">Pièce source ↗</button>`).join('')}</div></div>`;
  const section=(label,items)=>`<h3>${E(label)} · ${items.length}</h3><div class="sgMatrixSources">${items.map(v=>`<article><div><b>${E(v.company)}</b><small>${E(v.year)} · ${E(v.device)} · ${E(v.source)}</small>${v.motifs?.length?v.motifs.map(m=>motif(m,v.family_id)).join(''):`<p>${E(v.motive)}</p>`}</div><button class="btn secondary small" data-action="open-family" data-id="${E(v.family_id)}">Dossier</button></article>`).join('')||'<p class="muted">Aucune pièce de ce type sur le périmètre.</p>'}</div>`;
  modal(`<div class="eyebrow">Motifs et pièces · ${E(region)} · ${E(axis)}</div><h2>${kind==='document'?'Apprentissages documentés':'Documents et suivi réunis'}</h2><p>Les dossiers ne sont pas regroupés sous un niveau de preuve artificiel.</p>${section('Documentés',(cell.documented||[]))}${kind==='all'?section('Informations à confirmer',(cell.tracking_only||[])):''}`,true);
 }
 function exportDisplayedDecisions(){
  if(!S.ready||!document.querySelector('.sgHub')){toast('Attendez le chargement des décisions avant de les exporter.');return}
  const csv=SIEGateAudit.annualCsv(S.filtered,{scope:S.traceability,localFilters:{query:S.query,device:S.device,status:S.status},loadedCount:S.loadedCount,totalCount:S.totalCount,labels:D});
  SIEGateAudit.download(csv,'SIE_Gate_decisions_filtrees.csv');
 }
 document.addEventListener('sie-gate-export-displayed',exportDisplayedDecisions);
 const addParticipantEntry=()=>{const list=document.querySelector('.modalPanel .sgStepList');if(!list||list.parentElement.querySelector('[data-sg-action="participants"]'))return;const x=list.parentElement.querySelector('[data-sg-action="new-step"]');if(!x)return;const button=document.createElement('button');button.className='btn secondary';button.dataset.sgAction='participants';button.dataset.sgId=x.dataset.sgId;button.dataset.sgYear=x.dataset.sgYear;button.dataset.sgDevice=x.dataset.sgDevice;button.textContent='Intervenants / directions';x.parentElement.append(button)};
 if(typeof MutationObserver!=='undefined'&&document.body)new MutationObserver(addParticipantEntry).observe(document.body,{childList:true,subtree:true});
 document.addEventListener('click',event=>{
  const b=event.target.closest('[data-sg-action]');if(!b)return;event.preventDefault();event.stopImmediatePropagation();
  const act=b.dataset.sgAction;
  if(act==='edit-source'){
    const sid=Number(b.dataset.source);if(!sid)return;
    void API.call('/api/sie-gate/source-brief?id='+sid,{cacheTtl:0}).then(o=>{
      modal(`<div class="eyebrow">Corriger un commentaire · suivi source</div><h2>${E(o.company)} · ligne ${Number(o.source_row||0)}</h2><p>Le commentaire initial reste dans le fichier source. La correction est enregistrée séparément, avec son historique.</p><label class="field"><span>Commentaire de référence (lecture seule)</span><textarea readonly rows="4">${E(o.comments||'')}</textarea></label><label class="field"><span>Commentaire corrigé</span><textarea id="sgSourceCorrected" rows="7" maxlength="5000">${E(o.corrected_comment||o.comments||'')}</textarea></label><div class="formActions"><button class="btn" data-sg-action="save-source" data-source="${sid}">Enregistrer le commentaire corrigé</button></div>`,true);
      document.querySelector('#sgSourceCorrected')?.focus();
    }).catch(e=>toast(e.message));return;
  }
  if(act==='save-source'){
    const sid=Number(b.dataset.source), corrected=document.querySelector('#sgSourceCorrected')?.value;
    if(!sid||corrected===undefined)return;
    void API.json('POST','/api/source-records/'+sid+'/comment-correction',{corrected_comment:corrected}).then(async()=>{closeModal();toast('Commentaire de suivi corrigé : original préservé.');if(state.view==='family'&&state.currentFamily)await openFamily(state.currentFamily,'quality');else if(state.view==='bi')await refreshBI();else if(state.view==='learning')await renderLearning();}).catch(e=>toast(e.detail||e.message));return;
  }
  if(act==='retry'){void mount('bi');return}
  if(act==='reset'){S.query='';S.device='';S.status='all';S.page=1;document.querySelectorAll('[data-sg-filter]').forEach(f=>f.value='');redraw();return}
  if(act==='previous'||act==='next'){S.page+=act==='next'?1:-1;redraw();document.querySelector('.sgHub')?.scrollIntoView({block:'start'});return}
  if(act==='export-visible'){
   exportDisplayedDecisions();return;
  }
  if(act==='bucket'){S.status=b.dataset.sgBucket;S.page=1;redraw();return}
  if(act==='matrix-cell'){showMatrixCell(b.dataset.sgRegion,b.dataset.sgAxis,b.dataset.sgKind);return}
  const x=find(b.dataset.sgId,b.dataset.sgYear,b.dataset.sgDevice);
  if(act==='edit-decision'&&x){decisionForm(x);return}
  if(act==='save-decision'){void saveDecision(b);return}
  if(act==='steps'&&x){void showSteps(x);return}
  if(act==='participants'&&x){void showParticipants(x);return}
  if(act==='new-step'&&x){modal(stepForm(x,null),true);return}
  if(act==='edit-step'&&x){void API.call('/api/sie-gate/steps?family_id='+enc(x.family_id)+'&year='+enc(x.fiscal_year),{cacheTtl:0}).then(d=>{const s=d.steps?.find(z=>Number(z.id)===Number(b.dataset.sgStep));if(s)modal(stepForm(x,s),true)}).catch(e=>toast(e.message));return}
  if(act==='edit-existing-step'){void editEvent(Number(b.dataset.sgEvent),b.dataset.sgId);return}
  if(act==='delete-step'&&x){
   if(!window.confirm('Supprimer ce jalon saisi manuellement ?'))return;
   b.disabled=true;
   void API.json('POST','/api/sie-gate/steps/'+Number(b.dataset.sgStep)+'/delete',{}).then(async()=>{
    if(state.view==='bi')await refreshBI();
    await showSteps(x);
   }).catch(err=>toast(err.detail||err.message)).finally(()=>{b.disabled=false});
   return;
  }
  if(act==='save-participant'){void saveParticipant(b);return}
  if(act==='delete-participant'&&x){if(!window.confirm('Supprimer cet intervenant déclaré ?'))return;b.disabled=true;void API.json('POST','/api/sie-gate/participants/'+Number(b.dataset.sgParticipant)+'/delete',{}).then(()=>showParticipants(x)).catch(err=>toast(err.detail||err.message)).finally(()=>{b.disabled=false});return}
  if(act==='save-step'){void saveStep(b);return}
 },true);
 document.addEventListener('change',e=>{const f=e.target.closest('[data-sg-filter]');if(!f||f.dataset.sgFilter==='query')return;S[f.dataset.sgFilter]=f.value;S.page=1;redraw();},true);
 document.addEventListener('input',e=>{const f=e.target.closest('[data-sg-filter="query"]');if(!f)return;S.query=f.value;S.page=1;redraw();document.querySelector('[data-sg-filter="query"]')?.focus();},true);
 document.addEventListener('click',e=>{const b=e.target.closest('[data-action="sg-open-source"]');if(!b)return;e.preventDefault();e.stopImmediatePropagation();const sid=Number(b.dataset.sourceId);if(!sid)return;void API.call('/api/sie-gate/source-brief?id='+sid,{cacheTtl:0}).then(o=>modal(`<div class="eyebrow">Fichier de suivi · ${E(o.source_name)}</div><h2>${E(o.company)} · ${E(o.fiscal_years)}</h2><p>${E(o.source_sheet)} · ligne ${Number(o.source_row||0)} · ${E(o.procedure_type||'Voie à confirmer')}</p><div class="sgSourceSummary"><article><small>Statut communiqué</small><b>${E(o.status||'Absent')}</b></article><article><small>Issue retenue</small><b>${E(o.issue_outcome||'À rapprocher')}</b></article><article><small>Motif principal de suivi</small><b>${E(o.problematic||'À qualifier')}</b></article></div><h3>Faits extraits et organisés</h3><div class="sgStepList">${(o.facts||[]).map(f=>`<article><div><b>${E(f.label||f.fact_kind)} · ${E(f.event_date||'Sans date')}</b><small>${E(f.action_state)} · ${E(f.quality_flag)}</small><p>${E(f.excerpt)}</p></div></article>`).join('')||'<p>Aucun fait structuré dans ce commentaire.</p>'}</div><details class="sgMethod"><summary>Commentaire original · seulement pour vérification</summary><p>${E(o.comments)}</p></details><button class="btn secondary" data-sg-action="edit-source" data-source="${Number(o.id)}">Corriger le commentaire sans écraser la source</button>`,true)).catch(e=>toast(e.message));},true);
 // The home workspace owns daily actions; annual analysis lives only in BI.
 IPBox.extend('renderBIBody',function(next,...args){if(!state.biLens)state.biLens='territories';const out=next(...args);if(state.view==='bi')pendingAnnualMount=mount('bi');return out},{id:'sie_gate_bi',mode:'around'});
 IPBox.extend('renderLearning',async function(next,...args){const out=await next(...args);if(state.view==='learning')await attachMatrix();return out},{id:'sie_gate_learning',mode:'around'});
 // User-intent-specific editor: use the new targeted correction rather than the generic full-family form.
 IPBox.extend('renderFamilyModal',function(next,f,tab){const out=next(f,tab);const head=document.querySelector('#content .familyWorkspace .consultantHeaderActions');if(head){const b=document.createElement('button');b.className='btn secondary small';b.dataset.sgOpenFamily=f.id;b.textContent='Décisions / anomalies par exercice';head.append(b)}return out},{id:'sie_gate_family',mode:'around'});
 document.addEventListener('click',e=>{const b=e.target.closest('[data-sg-open-family]');if(!b)return;e.preventDefault();e.stopImmediatePropagation();void API.call('/api/sie-gate/overview?family_id='+enc(b.dataset.sgOpenFamily),{cacheTtl:0}).then(d=>{S.familyRecords=d.records||[];S.stepFamily={family_id:b.dataset.sgOpenFamily,company:S.familyRecords[0]?.company||'Dossier'};
 modal(`<h2>Décisions · ${E(S.stepFamily.company)}</h2><div class="formActions"><button class="btn" data-sg-action="new-step" data-sg-id="${E(S.stepFamily.family_id)}" data-sg-year="" data-sg-device="IP BOX">Ajouter un jalon ou un exercice</button></div><div class="sgRecordList">${S.familyRecords.map(record).join('')}</div>`,true)}).catch(e=>toast(e.message));},true);
})();
