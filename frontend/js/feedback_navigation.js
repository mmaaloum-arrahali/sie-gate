/* Guided, auditable exploration of figures / procedural rounds.
 * All source data comes from existing BI or read-only diagnostic APIs. */
(()=>{
 'use strict';
 const E=x=>esc(String(x??''));
 const list=(items,subtitle,empty='Aucun dossier dans ce périmètre.')=>`<div class="fbModalHead"><p>${E(subtitle)}</p><small>${items.length} dossier(s) distinct(s)</small></div><div class="fbFamilyList">${items.map(x=>`<article class="fbFamilyCard"><div><strong>${E(x.company||x.company_display||'Dossier')}</strong><small>${E(x.region||'')} · ${E((x.years||[]).join(', ')||'Exercice à confirmer')} · ${E(x.current_stage||'')}</small></div><div class="fbFamilyActions"><button type="button" class="btn small" data-action="open-family" data-id="${E(x.family_id)}">Dossier ↗</button><button type="button" class="btn secondary small" data-action="open-family-tab" data-id="${E(x.family_id)}" data-tab="case">Procédures</button></div></article>`).join('')||`<div class="empty">${E(empty)}</div>`}</div>`;
 const interpret={
   ta:'Le recours TA/CAA implique un différend administratif préalable ; le rejet antérieur est à confirmer dans les pièces, sans lui attribuer automatiquement une motivation ou une date.',
   pr:'La PR matérialise une rectification proposée ; le montant proposé, le caractère partiel/total et la suite contradictoire restent à documenter.',
   rpc:'Une réclamation est en préparation ou déposée sur son parcours propre ; elle ne fait pas partie de la DIC.',
   dic:'Une demande complémentaire constitue sa propre procédure ; les rounds et leurs objets sont à consulter dans chaque dossier.',
   cf:'Un contrôle fiscal comprend potentiellement plusieurs séries de questions, réponses et recours. Une PR n’est pas automatiquement un redressement devenu définitif.',
   multi_process:'Plusieurs voies distinctes peuvent concerner un seul dossier ou plusieurs exercices. Les totaux de voies ne s’additionnent pas.'
 };
 const openFromBI=(key,home=false)=>{
   const d=home?state.homeBI:state.biData;
   if(!d?.families){toast('Le détail n’est pas encore disponible.');return;}
   const ids=new Set(d.procedure_indicators?.family_ids?.[key]||[]);
   const matching=(d.families||[]).filter(x=>ids.has(x.family_id));
   modal(`<div class="eyebrow">Traçabilité · procédures</div><h2>${E({ta:'Contentieux TA / CAA',pr:'Propositions de rectification',rpc:'Réclamations RPC',dic:'Demandes complémentaires DIC',cf:'Contrôles fiscaux',multi_process:'Dossiers à plusieurs voies'}[key]||'Dossiers')}</h2><div class="infoBanner">${E(interpret[key]||'Source procédurale à vérifier.')}</div>`+list(matching,'Dossiers du périmètre affiché · clic vers la fiche et les exercices.'),true);
 };
 const openIssue=(key)=>{
   const d=state.homeBI;if(!d?.families)return toast('Détail indisponible.');
   const matching=(d.families||[]).filter(x=>key==='all'||(key==='favorable'?['favorable','favorable_partiel'].includes(x.outcome):key==='active'?x.outcome==='en_cours':x.outcome===key));
   modal(`<div class="eyebrow">Portefeuille · dossiers constituants</div><h2>${E(key==='defavorable'?'Issue actuelle défavorable':key==='favorable'?'Admission / issue favorable':key==='active'?'En instruction hors TA':'Portefeuille complet')}</h2>`+list(matching,'Un dossier unique par ligne. Les rejets administratifs antérieurs aux recours figurent dans le parcours, séparément de l’issue actuelle.'),true);
 };
 const financeSlice=(key,requested)=>{
   const {d}=state.lastFinanceDetail||{};if(!d)return toast('Rouvrez le détail financier.');
   const map={year:'fiscal_year',region:'region',sie:'sie',stage:'current_stage',outcome:'issue_outcome',source:'source_quality_label',procedure:'procedure_type'};
   const code=String(requested||'');const vals={'reclamation_contentieuse':'RPC · réclamation','dic':'DIC · demande complémentaire','demande_information':'DIC · demande complémentaire','controle_fiscal':'CF · contrôle fiscal','contentieux':'Contentieux TA/CAA','contentieux_ta':'Contentieux TA/CAA','rescrit':'Rescrit'};
   const matches=(d.lines||[]).filter(x=>{
     const got=String(x[map[key]]||'');return key==='procedure'?(vals[got]||got)===code:(got||{year:'Non précisé',region:'Non localisé',sie:'SIE non précisé',stage:'Stade non précisé',outcome:'Issue non qualifiée',source:'Autre'}[key])===code;
   });
   const total=matches.reduce((a,x)=>a+Number(x.metric_amount||0),0);
   modal(`<div class="eyebrow">Composition du chiffre</div><h2>${E(code)} · ${money(total)}</h2><p class="muted">${matches.length} ligne(s) dossier–exercice. Cliquez pour consulter le dossier et la pièce source ; les montants sont ceux du détail précédent.</p><div class="fbFamilyList">${matches.map(x=>`<article class="fbFamilyCard"><div><strong>${E(x.company_display)} · ${E(x.fiscal_year||'Exercice à confirmer')}</strong><small>${E(x.source_label||x.amount_note||'Source non qualifiée')} · ${E(x.current_stage||'')}</small></div><div class="fbFamilyActions"><b>${money(x.metric_amount)}</b><button class="btn secondary small" data-action="open-family" data-id="${E(x.family_id)}">Dossier ↗</button></div></article>`).join('')||'<div class="empty">Aucune ligne documentée.</div>'}</div><button class="btn secondary small" type="button" data-action="fb-return-finance">← Retour à la ventilation</button>`,true);
 };
 document.addEventListener('click',ev=>{
   const b=ev.target.closest('[data-action]');if(!b)return;
   const act=b.dataset.action;
   if(!['bi-show-procedure','home-proc-list','home-issue-list','home-finance-list','finance-slice','fb-return-finance'].includes(act))return;
   ev.preventDefault();ev.stopImmediatePropagation();
   if(act==='bi-show-procedure'||act==='home-proc-list')return openFromBI(b.dataset.procKey,act==='home-proc-list');
   if(act==='home-issue-list')return openIssue(b.dataset.outcome||'all');
   if(act==='home-finance-list'){
     const families=state.homeBI?.families||[],ids=families.map(x=>x.family_id).filter(Boolean);
     void openFinanceKpi(b.dataset.metric||'tracked','',{active:true,label:'Portefeuille complet',family_ids:ids}).catch(e=>toast(e.message||e));return;
   }
   if(act==='finance-slice')return financeSlice(b.dataset.key,b.dataset.value);
   if(act==='fb-return-finance'){
     const x=state.lastFinanceDetail||{};void openFinanceKpi(x.metric,x.region,x.scope).catch(e=>toast(e.message||e));
   }
 },true);
 // On-demand readout, additive to annual matrix and never mutating a dossier.
 let token=0;
 IPBox.extend('renderFamilyModal',function(next,f,tab){
   const result=next(f,tab),n=++token,where=document.querySelector('#content .familyWorkspace .consultantTabPane[data-pane="case"]');
   if(!where||!f?.id)return result;
   const host=document.createElement('section');host.className='fbProcedureTrace';
   host.innerHTML='<h3>Rounds DIC / CF et réclamations RPC</h3><p>Vérification des étapes propres à chaque voie…</p>';
   const lead=where.querySelector('.ihAnnualMatrix');if(lead)lead.insertAdjacentElement('afterend',host);else {const primary=where.querySelector('.consolidatedProcessesPrimary');if(primary)primary.insertAdjacentElement('afterend',host);else where.append(host);}
   API.call('/api/procedures/diagnostic?family_id='+enc(f.id),{cacheTtl:0,timeout:25000}).then(d=>{
     if(n!==token||!host.isConnected||state.currentFamily!==f.id)return;
     const pp=(d.processes||[]).filter(x=>['DIC','CF','RPC'].includes(x.type));
     host.innerHTML=`<div class="sectionHead mini"><div><h3>DIC · CF · RPC : rounds et typologie des demandes</h3><p>Les jalons retracent les actes du parcours. Chaque round saisi regroupe les échanges du même exercice.</p></div></div><div class="fbTraceGrid">${pp.map(x=>`<details class="fbTraceCard"><summary><b>${E(x.type)} · ${E(x.years.join(', ')||'Exercice à préciser')}</b><small>${Number(x.stage_count??x.rounds)} jalon(s) individualisé(s) · ${Number(x.documents?.length||0)} pièce(s) validée(s)</small></summary><div>${(x.numbered_rounds||[]).map(r=>`<details><summary>Round ${E(r.number)} · ${E(r.fiscal_year)} · ${E(r.device)}</summary>${r.entries.map(e=>`<p><b>${E(e.label)}</b>${e.question?' · '+E(e.question):''}${e.response?' → '+E(e.response):''}</p>`).join('')}</details>`).join('')}<p>${E(x.closure)}</p>${x.pr?`<p class="fbPrAlert"><b>PR :</b> ${E(x.pr_nature)}</p>`:''}<p><b>Orientation des demandes :</b> ${E(x.request_theme)}</p>${Object.keys(x.unreviewed_request_themes||{}).length?`<p>Thèmes détectés, <b>non validés</b> : ${E(Object.entries(x.unreviewed_request_themes||{}).map(([k,v])=>k+' ('+v+')').join(' · '))}</p>`:'<p>Demandes techniques ou financières : à qualifier sur les pièces ; aucun thème inventé.</p>'}<div class="fbStages">${(x.stage_occurrences||[]).map(t=>`<div><small>${E(t.date||'Sans date')} · ${E(t.stage)}</small><span>${E(t.label)}</span></div>`).join('')||'<small>Aucun jalon individuel suffisamment documenté.</small>'}</div><button class="btn secondary small" data-action="family-tab" data-tab="documents">Examiner les pièces et demandes ↗</button></div></details>`).join('')||'<div class="empty">Aucun parcours DIC/CF/RPC structuré dans ce dossier.</div>'}</div>${(d.unassigned_rounds?.length||d.unassigned_documents?.length)?`<details><summary>Rattachements à vérifier</summary>${(d.unassigned_rounds||[]).map(r=>`<p>${E(r.procedure_type)} · ${E(r.fiscal_year)} · Round ${E(r.number)}</p>`).join('')}${(d.unassigned_documents||[]).map(name=>`<p>${E(name)}</p>`).join('')}</details>`:''}<p class="muted tiny">${E(d.method||'')}</p>`;
   }).catch(e=>{if(host.isConnected)host.innerHTML='<h3>Rounds DIC / CF / RPC</h3><p role="alert">Détail indisponible : '+E(e.message||e)+'</p>'});
   return result;
 },{id:'feedback_navigation',mode:'around'});
})();
