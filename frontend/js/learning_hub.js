/* Intelligence métier : parcours principal. Les anciennes analyses restent accessibles.
 * Source UNIQUE pour les motifs probants : /api/learning/insights (lecture seule).
 * Aucun calcul de taux de rejet / de classement individuel sur ce petit échantillon. */
(()=>{
 'use strict';
 const legacyLearning=window.renderLearning;
 const L={ready:false,global:null,data:null,region:'',city:'',sie:'',sector:'',activity:'',actor:'',actorRole:'inspecteur_documenté',
          year:'',procedure:'',theme:'',family:'',mode:'regions',classic:false,sequence:0};
 const E=x=>esc(String(x??''));
 const N=x=>Number(x)||0;
 const roles={inspecteur_documenté:'Inspecteur identifié dans une pièce',correspondant_documenté:'Correspondant / interlocuteur',fonction_non_établie:'Fonction non établie'};
 const procedures={CF:'Contrôle fiscal',RPC:'RPC',DIC:'DIC',CONTENTIEUX:'Contentieux / TA / CAA',RESCRIT:'Rescrit'};
 const badgeRole=role=>roles[role]||'Fonction à vérifier';
 const arr=a=>Array.isArray(a)?a:[];
 const select=(key,value,options,placeholder)=>`<label class="ihField"><span>${E(placeholder)}</span><select data-ih-filter="${key}" aria-label="${E(placeholder)}"><option value="">${key==='year'?'Tous les exercices':key==='procedure'?'Toutes les voies':key==='theme'?'Tous les motifs':'Tous'}</option>${options.map(o=>`<option value="${E(o.value)}"${String(o.value)===String(value)?' selected':''}>${E(o.label)}</option>`).join('')}</select></label>`;
 const opts=values=>values.map(x=>({value:x,label:x}));
 const regionOpts=()=>opts(arr(L.global?.region_profiles).map(x=>x.region));
 const availableYears=()=>[...new Set(arr(L.global?.insights).flatMap(x=>arr(x.evidence).flatMap(e=>arr(e.fiscal_years))))].sort().reverse();
 const availableProcedures=()=>[...new Set(arr(L.global?.insights).flatMap(x=>arr(x.evidence).map(e=>e.procedure)))].filter(p=>procedures[p]);
 const availableThemes=()=>arr(L.global?.insights).map(x=>x.theme);
 const scopeQuery=()=>{
   const type=L.actor?'inspector':L.sie?'sie':L.city?'city':L.region?'region':'global';
   const value=type==='inspector'?L.actor:type==='sie'?L.sie:type==='city'?L.city:type==='region'?L.region:'';
   const args={scope_type:type,scope_value:value,region:L.region,city:L.city,sie:L.sie,sector:L.sector,activity:L.activity,role:L.actorRole,
               fiscal_year:L.year,procedure:L.procedure,theme:L.theme,limit:'100'};
   return new URLSearchParams(args).toString();
 };
  const subtitle=()=>L.actor?`${L.actor} · ${badgeRole(L.actorRole)}`:[L.region,L.city,L.sie,window.SIEGateLocalLearning?.activityLabel(L.activity||L.sector)||L.activity||L.sector].filter(Boolean).join(' · ')||'Toutes les régions documentées';
 const masthead=()=>`<div class="ihHero"><div><div class="ihEyebrow">INTELLIGENCE MÉTIER · PREUVES & APPRENTISSAGES</div><h1>Comprendre les pratiques observées</h1><p>Retrouver les motifs et leurs pièces, par territoire ou intervenant.</p></div><button class="ihLegacy" data-ih-action="classic">Analyses avancées <span aria-hidden="true">↗</span></button></div>`;
 const path=()=>`<nav class="ihPath" aria-label="Périmètre sélectionné"><button data-ih-action="reset">Corpus documenté</button>${L.region?`<span>›</span><button data-ih-action="clear-region">${E(L.region)}</button>`:''}${L.sie?`<span>›</span><button data-ih-action="clear-sie">${E(L.sie)}</button>`:''}${L.actor?`<span>›</span><button data-ih-action="clear-actor">${E(L.actor)} <small>${E(L.actorRole.replace('_documenté',''))}</small></button>`:''}</nav>`;
 const headerControls=()=>{
   const yearOpts=availableYears().map(x=>({value:x,label:'Exercice '+x}));
   const procOpts=availableProcedures().map(x=>({value:x,label:procedures[x]}));
   const themeOpts=opts(availableThemes());
   return `<div class="ihFilters" aria-label="Filtres des apprentissages">${select('year',L.year,yearOpts,'Exercice fiscal')}${select('procedure',L.procedure,procOpts,'Procédure documentée')}${select('theme',L.theme,themeOpts,'Nature du motif')}<button data-ih-action="clear-filters" class="ihClear">Effacer les filtres</button></div>`;
 };
 const stats=d=>{const s=d.summary||{};return `<div class="ihStats">
  <article><b>${N(s.adverse_documented_families)}</b><span>Dossiers avec motifs confirmés</span></article>
  <article><b>${N(s.distinct_themes)}</b><span>Motifs documentés</span></article>
  <article><b>${N(s.favorable_documented_families_separate)}</b><span>Dossiers favorables documentés</span></article>
  <article><b>${arr(d.manager_validated_cards).length}</b><span>Connaissances approuvées</span></article></div>`;};
 const tabs=()=>`<div class="ihModes" role="tablist" aria-label="Explorer les apprentissages">${[['regions','Territoires et SIE'],['inspectors','Inspecteurs et interlocuteurs'],['motifs','Motifs et preuves']].map(([k,v])=>`<button role="tab" aria-selected="${L.mode===k?'true':'false'}" data-ih-action="mode" data-ih-value="${k}" class="${L.mode===k?'active':''}">${v}</button>`).join('')}</div>`;
 const subhead=(title,small)=>`<div class="ihSubhead"><h2>${E(title)}</h2><p>${E(small)}</p></div>`;
 const areas=d=>{
   const global=!L.region&&!L.sie&&!L.actor;
   const regions=arr(d.region_profiles),sies=arr(d.sie_profiles),actors=arr(d.actor_profiles);
   return `<div class="ihArea">
    ${global?`${subhead('Régions documentées','Chaque compteur correspond à des familles défavorables distinctes, pas à une fréquence nationale de rejet.')}<div class="ihAreaGrid">${regions.map(r=>`<button class="ihAreaCard" data-ih-action="region" data-ih-value="${E(r.region)}"><span class="ihCardEyebrow">RÉGION</span><strong>${E(r.region)}</strong><span>${N(r.families)} famille(s) · ${arr(r.themes).length} thème(s)</span><em>Explorer le territoire →</em></button>`).join('')||'<div class="ihEmpty">Aucune région soutenue par une pièce validée.</div>'}</div>`:''}
    ${L.region?`${subhead('Services du périmètre','Choisissez un SIE pour restreindre les motifs aux seules pièces rattachées à ce service.')}<div class="ihActorRows">${sies.map(x=>`<button data-ih-action="sie" data-ih-value="${E(x.sie)}" class="ihActorRow ${x.sie===L.sie?'selected':''}"><span><strong>${E(x.sie)}</strong><small>${arr(x.themes).length} thèmes documentés</small></span><span>${N(x.families)} famille(s) <b aria-hidden="true">→</b></span></button>`).join('')||'<p class="ihEmpty">Aucun SIE documenté pour cette sélection.</p>'}</div>`:''}
    ${L.region?`${subhead('Personnes mentionnées dans les pièces','La fonction est contrôlée document par document ; inspecteur et correspondant ne sont pas confondus.')}<div class="ihActorRows">${actors.map(x=>`<button data-ih-action="actor" data-ih-value="${E(x.actor)}" data-ih-role="${E(x.role)}" class="ihActorRow"><span><strong>${E(x.actor)}</strong><small>${E(badgeRole(x.role))}</small></span><span>${N(x.families)} famille(s) <b aria-hidden="true">→</b></span></button>`).join('')||'<p class="ihEmpty">Aucune personne qualifiée pour ce périmètre.</p>'}</div>`:''}
    ${!global&&!L.region?`<div class="ihScopeHint"><strong>${E(subtitle())}</strong><p>Utilisez « Motifs et preuves » pour consulter les observations de ce périmètre et leurs pièces.</p><button data-ih-action="mode" data-ih-value="motifs">Voir les preuves →</button></div>`:''}
   </div>`;
 };
 const actorView=d=>{
  const actors=arr(d.actor_profiles);
  return `${subhead('Personnes et rôles attestés','Un même nom peut être présent sous plusieurs fonctions : les observations ne sont pas fusionnées.')}<div class="ihActorToolbar"><label class="ihField"><span>Afficher les fonctions</span><select data-ih-filter="actorViewRole"><option value="all"${!L.viewRole||L.viewRole==='all'?' selected':''}>Toutes les fonctions</option>${Object.entries(roles).map(([value,label])=>`<option value="${E(value)}"${(L.viewRole||'all')===value?' selected':''}>${E(label)}</option>`).join('')}</select></label><small>Ouvrez un profil pour consulter les seuls dossiers où cette fonction est documentée.</small></div><div class="ihActorRows">
  ${actors.filter(x=>L.viewRole==='all'||!L.viewRole||x.role===L.viewRole).map(x=>`<button class="ihActorRow ${L.actor===x.actor&&L.actorRole===x.role?'selected':''}" data-ih-action="actor" data-ih-value="${E(x.actor)}" data-ih-role="${E(x.role)}"><span><strong>${E(x.actor)}</strong><small>${E(badgeRole(x.role))} · ${arr(x.themes).slice(0,3).map(E).join(' · ')}</small></span><span>${N(x.families)} famille(s) <b aria-hidden="true">→</b></span></button>`).join('')||'<div class="ihEmpty">Aucun profil documenté pour ces filtres. Effacez les filtres pour élargir le périmètre.</div>'}
  </div>${L.actor?`<div class="ihScopeHint"><strong>Profil sélectionné : ${E(L.actor)} — ${E(badgeRole(L.actorRole))}</strong><p>Uniquement les motifs de dossiers dont la pièce attribue précisément cette fonction.</p><button data-ih-action="mode" data-ih-value="motifs">Voir les observations et leurs sources →</button></div>`:''}`;
 };
 const sourceRow=e=>{
  const docs=arr(e.documents).filter(x=>Number.isInteger(Number(x.id))&&Number(x.id)>0),years=arr(e.fiscal_years).join(', ');
  return `<article class="ihEvidence"><div class="ihEvidenceTop"><div><b>${E(e.company||'Entreprise à qualifier')}</b><small>${E(e.region||'Région non précisée')} · ${E(e.sie||'Service non précisé')} · ${E(procedures[e.procedure]||e.procedure||'Procédure non qualifiée')} · ${E(years||'Exercice à vérifier')}</small></div><span class="ihProofState ${docs.length?'attached':'referenced'}">${docs.length?'Pièce jointe':'Référence à vérifier'}</span></div>
   ${e.actor?`<p class="ihEvidenceActor">${E(e.actor)} · ${E(badgeRole(e.actor_role))} ${e.actor_function_source?`(${E(e.actor_function_source)})`:''}</p>`:''}
   ${e.display_label?`<p><b>${E(e.display_label)}</b></p>`:''}${e.source_category?`<p class="tiny muted">Libellé source : ${E(e.source_category)}</p>`:''}${e.submotive?`<p><b>Sous-motif :</b> ${E(e.submotive)}</p>`:''}${e.fact?`<p class="ihFact">${E(e.fact)}</p>`:''}
   <div class="ihEvidenceActions"><button class="ihTextAction" data-action="open-family-tab" data-id="${E(e.family_id)}" data-tab="analysis">Ouvrir l’analyse du dossier →</button>${Number.isSafeInteger(Number(e.motive_id))&&Number(e.motive_id)>0?`<button class="ihTextAction ihCorrection" data-action="edit-motif" data-id="${Number(e.motive_id)}" data-family="${E(e.family_id)}">Corriger ce motif</button>`:''}${docs.map(x=>`<a href="/api/documents/${Number(x.id)}/file" target="_blank" rel="noopener noreferrer" class="ihTextAction">${E(x.filename||'Pièce')} ↗</a>`).join('')}${!docs.length&&e.source_filename?`<small>Référence : ${E(e.source_filename)}</small>`:''}${e.pages?`<small>Pages : ${E(e.pages)}</small>`:''}</div></article>`;
 };
 const motives=d=>{
  const insights=arr(d.insights),main=['Technique','Financier','Procédural'];
   if(!insights.length)return '<div class="ihEmpty"><strong>Aucun motif documenté dans cette sélection.</strong><p>Vous pouvez élargir les critères ou compléter les pièces du dossier.</p></div>';
  const navigation=main.map(family=>arr(d.navigation_families).find(x=>x.family===family)||{family,support_families:0,groups:[]});
  const assigned=new Set(navigation.flatMap(x=>arr(x.groups).map(g=>g.theme)));
  const pending=arr(d.navigation_families).find(x=>x.family==='À qualifier')||{family:'À qualifier',groups:insights.filter(x=>!assigned.has(x.theme))};
  if(arr(pending.groups).length)navigation.push(pending);
  const groupHtml=(item,i)=>`<details class="ihMotive" ${i===0?'open':''}><summary><span><small>${N(item.support_families)} dossier(s) · ${N(item.observations)} observation(s)</small><strong>${E(item.theme)}</strong><em>${E(item.strength==='cas_documenté_isolé'?'Cas isolé · non généralisable':'Plusieurs familles · à confirmer')}</em></span><span class="ihChevron" aria-hidden="true">⌄</span></summary><div class="ihMotiveBody"><p class="ihInterpretation">${E(item.interpretation)}</p><div class="ihMotifMetrics"><span>Motif principal : <b>${N(item.principal_families)} dossier(s)</b></span><span>Services distincts : <b>${N(item.service_diversity)}</b></span><span>Pièces jointes : <b>${N(item.evidence_coverage_cases)} dossier(s)</b></span></div>
  ${arr(item.preparation_checklist).length?`<div class="ihChecklist"><b>Vérifications utiles à préparer</b><ul>${arr(item.preparation_checklist).slice(0,6).map(c=>`<li>${E(c)}</li>`).join('')}</ul></div>`:''}
  <h3>Cas et preuves (${arr(item.evidence).length})</h3>${arr(item.evidence).map(sourceRow).join('')}
  <p class="ihMethodText">${E(item.caution||'La fréquence observée n’est pas un taux de rejet.')}</p></div></details>`;
  return `${subhead('Trois familles de motifs',`Périmètre : ${subtitle()}. Chaque dossier compte une seule fois par sujet. Les faits transversaux peuvent relever de plusieurs familles.`)}<div class="ihAreaGrid">${navigation.filter(x=>main.includes(x.family)).map(item=>`<button type="button" class="ihAreaCard" data-motif-family="${E(item.family)}" data-ih-action="family" data-ih-value="${E(item.family)}" aria-pressed="${L.family===item.family}"><span class="ihCardEyebrow">FAMILLE DE MOTIFS</span><strong>${E(item.family)}</strong><span>${N(item.support_families)} dossier(s) · ${arr(item.groups).length} sujet(s)</span><em>${L.family===item.family?'Afficher toutes les familles':'Voir les motifs et preuves →'}</em></button>`).join('')}</div><p class="ihMethodText">R&D et lien dépenses-actif forment un même sujet de navigation. Les justificatifs précisent le point à démontrer ; leur seule absence ne constitue pas un motif procédural.</p>${navigation.filter(x=>!L.family||x.family===L.family||x.family==='À qualifier').map(item=>`<section class="section"><div class="ihSubhead"><h2>${E(item.family==='À qualifier'?'Objet à préciser sur pièce':item.family)}</h2></div><div class="ihEvidenceList">${arr(item.groups).map(groupHtml).join('')||'<div class="ihEmpty">Aucune objection confirmée sur pièce dans cette famille.</div>'}</div></section>`).join('')}${!insights.length?'<div class="ihEmpty"><strong>Aucune objection confirmée dans cette sélection.</strong><p>Élargissez le périmètre ou consultez les analyses historiques. L’absence de motif documenté n’équivaut pas à une acceptation.</p></div>':''}`;
 };
 const reviseCard=id=>{
  const card=typeof id==='object'?id:arr((L.data||L.global)?.manager_validated_cards).find(x=>String(x.id)===String(id));
  if(!card)return toast('Fiche introuvable. Rechargez les apprentissages.');
  modal(`<div class="eyebrow">Correction d’une connaissance</div><h2>${E(card.title)}</h2><p>Votre correction sera enregistrée comme proposition pour relecture.</p><label class="field"><span>Observation corrigée</span><textarea id="ihRevisionObservation">${E(card.observation)}</textarea></label><label class="field"><span>Recommandation corrigée</span><textarea id="ihRevisionRecommendation">${E(card.recommendation)}</textarea></label><label class="field"><span>Justification et limites</span><textarea id="ihRevisionReason"></textarea></label><div class="formActions"><button class="btn" id="ihSaveRevision">Enregistrer la proposition</button><button class="btn secondary" data-action="close-modal">Annuler</button></div>`);
  const save=document.querySelector('#ihSaveRevision');save.onclick=async()=>{
   const statement=document.querySelector('#ihRevisionObservation').value.trim(),reason=document.querySelector('#ihRevisionReason').value.trim();
   if(!statement||!reason)return toast('Renseignez l’observation et la justification de votre correction.');
   save.disabled=true;
   try{
    const draft=await API.json('POST','/api/learning/propose',{scope_type:card.scope_type||'global',scope_value:card.scope_value||'',theme:card.theme||card.title,submotive:card.submotive||'',candidate_type:'human_revision',statement,action:document.querySelector('#ihRevisionRecommendation').value.trim(),why_it_matters:reason,support_case_ids:card.source_case_ids||'',support_family_ids:card.source_family_ids||'',review_note:`Correction proposée de la fiche #${card.id}. ${reason}`});
    toast('Proposition de correction enregistrée');openLearningReview(draft.id);
   }catch(err){save.disabled=false;toast(err.message||'Enregistrement impossible');}
  };
 };
 const governance=d=>{const cards=arr(d.manager_validated_cards),cand=arr(d.learning_candidates);
   return `<details class="ihGovernance"><summary>Fiches approuvées et propositions en attente <b>${cards.length} approuvée(s) · ${cand.length} proposition(s)</b></summary><div class="ihGovernanceBody">${cards.length?`<h3>Connaissances approuvées</h3>${cards.map(x=>`<article><b>${E(x.title)}</b><p>${E(x.observation)}</p><p>${E(x.recommendation)}</p><button class="ihTextAction ihCorrection" data-ih-action="revise-card" data-ih-value="${E(x.id)}">Proposer une correction</button></article>`).join('')}`:''}${cand.length?`<h3>Propositions non assimilées à des règles validées</h3>${cand.map(x=>`<article><b>${E(x.theme||'Thème à qualifier')}</b> <small>${E(x.status)}</small><p>${E(x.statement)}</p><button class="ihTextAction" data-action="review-learning" data-id="${E(x.id)}">Relire / corriger</button></article>`).join('')}`:''}${!cards.length&&!cand.length?'<p>Aucune fiche approuvée ni proposition sur ce périmètre.</p>':''}</div></details>`;
 };
 const render=(d,{keepHeader=false}={})=>{
  const root=document.querySelector('#content');if(!root||state.view!=='learning')return;
  const area=L.mode==='regions'?areas(d):L.mode==='inspectors'?actorView(d):motives(d);
   const html=`<main class="ihHub">${window.WorkspaceMissions?.rpcHeader()||masthead()}${path()}${headerControls()}${stats(d)}${tabs()}<section class="ihSection" id="ihResults" aria-live="polite">${area}</section>${governance(d)}<p class="ihDisclosure">Les apprentissages s’appuient sur les pièces validées et les motifs confirmés. Toute nouvelle connaissance reste soumise à une revue humaine.</p></main>`;
  const preserved=keepHeader?root.querySelector('.rpcPreparation'):null,hub=preserved?.parentElement;
  if(preserved&&hub?.classList.contains('ihHub')){
   const wrapper=document.createElement('div');wrapper.innerHTML=html;
   for(const child of [...hub.children])if(child!==preserved)child.remove();
   let afterHeader=false;
   for(const child of [...wrapper.querySelector('.ihHub').children]){
    if(child.classList.contains('rpcPreparation')){afterHeader=true;continue}
    if(afterHeader)hub.append(child);else hub.insertBefore(child,preserved);
   }
  }else root.innerHTML=html;
  window.IPBoxFront?.enhance(root);
 };
 const load=async({keepHeader=false}={})=>{
  const n=++L.sequence;
  if(state.view!=='learning'||L.classic)return;
   L.data=null;L.suspended=false;
  const host=document.querySelector('#content');if(keepHeader&&host){const results=host.querySelector('#ihResults');if(results){results.setAttribute('aria-busy','true');results.innerHTML='<p role="status">Actualisation des informations pour les critères sélectionnés…</p>'}host.querySelectorAll('.ihStats,.ihGovernance').forEach(e=>e.hidden=true)}if(host&&!keepHeader){host.innerHTML=`<div class="ihLoading" role="status">Chargement des preuves et des apprentissages…</div>`;}
  try{
   if(!L.global){
    const global=await API.call('/api/learning/insights?scope_type=global&limit=100',{cacheTtl:30000,timeout:25000});
    if(n!==L.sequence||state.view!=='learning'||L.classic)return;
    L.global=global;
   }
   if(n!==L.sequence||state.view!=='learning'||L.classic)return;
   const query=scopeQuery();
   const data=(L.region||L.city||L.sie||L.sector||L.activity||L.actor||L.year||L.procedure||L.theme)?await API.call('/api/learning/insights?'+query,{cacheTtl:12000,timeout:25000}):L.global;
   if(n!==L.sequence||state.view!=='learning'||L.classic)return;
   if(['city','sector','activity'].some(k=>L[k]&&data.scope?.cross_filters?.[k]!==L[k]))throw Error('Relancez la solution pour activer ces nouveaux filtres.');
   L.data=data;render(data,{keepHeader});
  }catch(err){if(n!==L.sequence||state.view!=='learning')return;
   const failure=`<div class="ihFailure" role="alert"><h2>Les apprentissages n'ont pas pu être chargés</h2><p>${E(err?.message||'Erreur du serveur')}</p><button data-ih-action="retry" class="btn">Réessayer</button><button data-ih-action="classic" class="btn secondary">Consulter les analyses existantes</button></div>`;
   const results=keepHeader?host.querySelector('#ihResults'):null;if(results)results.innerHTML=failure;else host.innerHTML=failure;
  }
 };
 const drawClassic=async()=>{
  ++L.sequence;await legacyLearning();if(state.view!=='learning')return;
  const root=document.querySelector('#content');if(!root)return;
  const bar=document.createElement('div');bar.className='ihBackToHub';bar.innerHTML='<button class="btn" data-ih-action="modern">← Retour aux apprentissages par territoire / inspecteur</button><p>Vue historique : analyses globales, acceptations, qualification financière et gouvernance.</p>';
  root.prepend(bar);
 };
 IPBox.extend('renderLearning',async function(){
  if(!L.ready){const gf=state.globalFilters||{};L.region=gf.region||'';L.ready=true;}
  return L.classic?drawClassic():load();
 },{id:'learning_hub',mode:'replace'});
  window.RPCKnowledgeContext={revise:reviseCard,suspend(){++L.sequence;L.data=null;L.suspended=true},snapshot:()=>({suspended:!!L.suspended,region:L.region,city:L.city,sie:L.sie,sector:L.sector,activity:L.activity,year:L.year,procedure:L.procedure}),async apply(context){
  L.classic=false;L.ready=true;L.year=context.year||'';L.region=context.region||'';L.city=context.city||'';L.sie=context.sie||'';L.sector=context.sector||'';L.activity=context.activity||'';L.procedure=Object.hasOwn(context,'procedure')?context.procedure||'':'RPC';L.actor='';L.mode=L.sie||L.city||L.sector?'motifs':'regions';return load({keepHeader:!!context.keepHeader});
 }};
  const loadFromControls=()=>{window.dispatchEvent?.(new CustomEvent('sie:knowledge-filter-change',{detail:{region:L.region,city:L.city,sie:L.sie,sector:L.sector,activity:L.activity,year:L.year,procedure:L.procedure}}));const search=window.SIEGateLocalLearning?.searchState(document.querySelector('[data-rpc-context=family_id]')?.value||'');if(search?.ready===false){window.RPCKnowledgeContext.suspend();return Promise.resolve()}return load({keepHeader:!!document.querySelector('.rpcPreparation')})};
 document.addEventListener('click',ev=>{
  const b=ev.target.closest('[data-ih-action]');if(!b)return;
  ev.preventDefault();ev.stopPropagation();
  const act=b.dataset.ihAction,val=b.dataset.ihValue||'';
  if(act==='classic'){L.classic=true;void drawClassic().catch(e=>toast(e.message));return;}
  if(act==='modern'){L.classic=false;void loadFromControls();return;}
  if(act==='retry'){L.global=null;void loadFromControls();return;}
  if(act==='revise-card'){reviseCard(val);return;}
   if(act==='mode'){L.mode=val;if(!L.data)void loadFromControls();else render(L.data,{keepHeader:true});return;}
   if(act==='family'){if(!L.data)return;L.family=L.family===val?'':val;render(L.data,{keepHeader:true});return;}
  if(act==='reset'){L.region='';L.city='';L.sector='';L.activity='';L.sie='';L.actor='';L.actorRole='inspecteur_documenté';L.mode='regions';void loadFromControls();return;}
  if(act==='clear-region'){L.region='';L.city='';L.sie='';L.actor='';void loadFromControls();return;}
  if(act==='clear-sie'){L.sie='';L.actor='';void loadFromControls();return;}
  if(act==='clear-actor'){L.actor='';void loadFromControls();return;}
  if(act==='clear-filters'){L.year='';L.procedure='';L.theme='';void loadFromControls();return;}
  if(act==='region'){L.region=val;L.city='';L.sie='';L.actor='';L.mode='regions';void loadFromControls();return;}
  if(act==='sie'){L.sie=val;L.actor='';L.mode='motifs';void loadFromControls();return;}
  if(act==='actor'){L.actor=val;L.actorRole=b.dataset.ihRole||'inspecteur_documenté';L.mode='motifs';void loadFromControls();return;}
 },true);
 document.addEventListener('change',ev=>{
  const el=ev.target.closest('[data-ih-filter]');if(!el)return;
  ev.stopPropagation();
  const key=el.dataset.ihFilter;
   if(key==='actorViewRole'){L.viewRole=el.value;if(L.data)render(L.data,{keepHeader:true});return;}
  if(['year','procedure','theme'].includes(key)){L[key]=el.value;void loadFromControls();}
 },true);
 // Ne pas transporter des profils périmés après correction d'une pièce ou d'un motif.
 window.addEventListener('ipbox:data-change',()=>{++L.sequence;L.global=null;L.data=null;});
  window.IPBoxLearningHub={getState:()=>({...L,global:undefined,data:undefined}),familyIds:()=>[...new Set(arr(L.data?.insights).flatMap(item=>arr(item.evidence).map(e=>e.family_id)).filter(Boolean))],reload:()=>{L.global=null;return load();}};
})();
