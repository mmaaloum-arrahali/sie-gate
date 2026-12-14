/* Consolidation métier - workflows guidés, finance typée, gouvernance, connaissance.
   Couche incrémentale : ne modifie pas les scripts historiques ni les données brutes. */
(function(){
 const safe=v=>esc(String(v??''));
 const routeButton=(view,label)=>`<button class="btn secondary small" data-action="nav-view" data-view-link="${safe(view)}">${safe(label)} →</button>`;
 const guideTopics=[
  ['01','Créer ou retrouver un dossier','Dossiers',[
   'Ouvrir Dossiers et utiliser la recherche par société, SIREN ou SIE.',
   'Sélectionner une fiche ; vérifier société, exercices et éventuel regroupement de dossiers.',
   'Si les informations d’identité sont erronées, choisir Corriger en haut de la fiche.',
   'Enregistrer les corrections et contrôler la provenance dans Essentiel.'
  ],'cases','Accéder aux dossiers'],
  ['02','Modifier les informations d’un dossier','Correction',[
   'Dans la fiche dossier, cliquer sur Corriger (profil autorisé).',
   'Renseigner uniquement les données vérifiées : région, ville, SIE, inspecteur et situation.',
   'Ne pas confondre SIE et direction de contrôle (ex. DVNI).',
   'Enregistrer ; rouvrir le dossier et vérifier que le champ affiché a changé.'
  ],'quality','Ouvrir les corrections'],
  ['03','Ajouter ou corriger une étape procédurale','Parcours',[
   'Ouvrir le portefeuille, choisir la fiche puis le module Parcours.',
   'Cliquer sur « Ajouter un jalon » ou modifier un jalon existant dans la chronologie.',
   'Renseigner date, nature, phase, acteur et description ; rattacher l’exercice lorsqu’il est identifiable.',
   'Vérifier que DIC, contrôle fiscal, RPC et contentieux restent des voies distinctes.',
   'Enregistrer : une deuxième étape semblable peut être réelle, ne pas la supprimer sans comparaison des sources.'
  ],'cases','Ouvrir le portefeuille'],
  ['04','Importer, affecter et valider un document','Preuve',[
   'Depuis un dossier, utiliser « Joindre une pièce » : le client est déjà choisi ; confirmer l’exercice puis la voie procédurale. Depuis Importer, sélectionner d’abord le dossier candidat.',
   'Rattacher chaque pièce à la société, aux exercices et à la procédure réellement concernée.',
   'Analyser les propositions d’extraction : date, jalon, issue, motif et pages.',
   'Corriger les propositions incertaines puis valider les informations justifiées par le document.',
   'Depuis Documents & sources, vérifier la pièce et sa traçabilité.'
  ],'import','Importer un document'],
  ['05','Qualifier le résultat IP BOX et le gain d’IS','Finance',[
   'Dans Décisions IP BOX → Détail financier, vérifier la nature du montant.',
   'Résultat IP BOX = résultat fiscal/économique ; gain d’IS = avantage fiscal. Ne jamais les additionner.',
   'Vérifier que les montants actif, sécurisé et refusé/redressé sont mutuellement exclusifs.',
   'Un montant contesté ou remboursé est un sous-ensemble de son statut parent.',
   'En cas de montant non qualifié, conserver l’alerte jusqu’à correction de la source.'
  ],'bi','Examiner la BI'],
  ['06','Traiter les anomalies et doublons','Qualité / Validation',[
   'Ouvrir Qualité pour identifier les champs manquants et corriger le dossier concerné.',
   'En profil Manager/Admin, ouvrir Validation pour examiner les doublons de dossiers, jalons et commentaires.',
   'Comparer les pièces, dates, exercices et sources avant de qualifier une répétition.',
   'Aucune fusion/suppression n’est effectuée automatiquement par le radar.'
  ],'quality','Ouvrir Qualité'],
  ['07','Créer puis valider une connaissance','Apprentissage',[
   'Dans Connaissances, choisir d’abord le périmètre région ou service.',
   'Consulter les familles documentées, les décisions finales, les objections provisoires et les pièces.',
   'Adapter la proposition : préciser observation, champ d’application, limites et pièces réellement probantes.',
   'Enregistrer et soumettre au Manager ; la publication nécessite une décision de validation.',
   'Les intervalles statistiques décrivent la fréquence d’un motif parmi les dossiers défavorables documentés, jamais le taux de rejet général.'
  ],'learning','Ouvrir Connaissances']
 ];
 IPBox.extend('documentationHtml',function(){return `<div class="guideIntro"><div><span class="eyebrow">Mode opératoire interactif</span><h2>Mettre à jour, contrôler et valider les données</h2><p>Choisir une opération : chaque procédure indique <b>où cliquer</b>, <b>quoi vérifier</b> et <b>à quel moment valider</b>.</p></div><div class="guideRole"><b>Consultant</b> : enrichissement et soumission<br><b>Manager / Admin</b> : arbitrage, fusion, validation des apprentissages</div></div><div class="guideQuickLinks">${[['cases','Modifier un dossier'],['import','Ajouter une pièce'],['quality','Compléter les données'],['manager','Valider'],['learning','Capitaliser']].map(([v,l])=>routeButton(v,l)).join('')}</div><div class="guideSteps">${guideTopics.map(([num,title,tag,steps,target,label],i)=>`<details class="guideWorkflow" ${i===0?'open':''}><summary><span class="guideNumber">${num}</span><span><small>${safe(tag)}</small><b>${safe(title)}</b></span><span class="guideChevron">⌄</span></summary><div class="guideWorkflowBody"><ol>${steps.map(s=>`<li>${safe(s)}</li>`).join('')}</ol><div class="guideWorkflowFoot">${routeButton(target,label)}<small>Vérifier la modification sur la fiche avant de poursuivre.</small></div></div></details>`).join('')}</div><div class="guideSafety"><b>Principe de fiabilité</b><p>Les données brutes importées restent conservées. Une information déduite, une observation Excel ou une proposition OCR ne devient une conclusion métier qu’après vérification de la pièce et validation humaine.</p></div>`},{id:'business_refinements',mode:'replace'});

 function statusCard(k){
   if(!k)return '';
   return `<div class="issueKpiPanel"><div class="issueKpiHead"><div><small>Statut actuel des dossiers — ne mesure pas les rejets historiques</small><h3>${Number(k.total||0)} <span>familles distinctes</span></h3></div><small>Les recours TA sont dissociés des demandes encore en instruction.</small></div><div class="issueKpiGroups"><span><b>${k.rejected||0}</b> Issue actuelle défavorable</span><span><b>${k.validated||0}</b> Favorables / partiels</span><span><b>${k.in_progress||0}</b> En cours, dont TA</span><span><b>${(k.mixed||0)+(k.unqualified||0)}</b> Mixtes / inconnus</span></div><p>Une affaire au TA peut avoir connu un rejet administratif antérieur alors que son issue judiciaire demeure ouverte. Les deux informations se lisent séparément ; le ratio « rejetés ÷ tous les dossiers » n'est pas affiché comme taux de rejet.</p></div>`;
 }
 function learningRegions(bi){
   const rows=(bi?.regions||[]).filter(x=>x.region&&x.region!=='Non localisé'&&x.families>0);
   if(!rows.length)return '';
   return `<section class="section learningRegionPanel"><div class="sectionHead"><div><div class="eyebrow">Population totale du portefeuille (suivi + pièces)</div><h2>KPI par région</h2><p>Une issue actuelle et un rejet préalable au TA sont deux informations différentes. Les motifs reposent exclusivement sur les pièces validées.</p></div></div><div class="learningRegionGrid">${rows.map(r=>{const k=r.issue_kpis||{};return `<button class="learningRegionTile" data-action="knowledge-filter-region" data-region="${safe(r.region)}"><div><b>${safe(r.region)}</b><span>${r.families} dossiers</span></div><div class="learningRegionNumbers"><span><b>${k.rejected||0}</b> rejetés</span><span><b>${k.validated||0}</b> validés</span><span><b>${k.in_progress||0}</b> en cours</span></div><strong>${k.in_progress||0} suivi(s)</strong><small>${r.pdf_families||0} avec PDF · ${r.learning_families||0} avec motif confirmé</small></button>`}).join('')}</div></section>`;
 }
 
 IPBox.extend('renderLearning',async function(next){await next();if(state.view!=='learning')return;const f=state.globalFilters||{};const p=new URLSearchParams();for(const k of ['region','sie','inspector'])if(f[k])p.set(k,f[k]);const bi=await API.call('/api/bi/regions'+(p.size?'?'+p:''),{cacheTtl:15000,timeout:40000});if(state.view!=='learning')return;const target=$('.knowledgeEngine');if(target){const host=document.createElement('div');host.innerHTML=statusCard(bi.issue_kpis)+learningRegions(bi);target.before(host)} },{id:'business_refinements',mode:'around'});

 // The automatic proposals are work items, not ready-to-publish patterns.
 IPBox.extend('mountLearningGovernance',async function(){const host=$('#learningGovernance');if(!host)return;let data;try{data=await API.call('/api/learning?status=all',{cacheTtl:10000,timeout:15000})}catch(err){host.innerHTML='<div class="empty">File de validation momentanément indisponible.</div>';return}
 const f=state.globalFilters||{};const all=(data.items||[]).filter(x=>f.inspector?x.scope_type==='inspector'&&x.scope_value===f.inspector:f.sie?x.scope_type==='sie'&&x.scope_value===f.sie:f.region?x.scope_type==='region'&&x.scope_value===f.region:true);const pending=all.filter(x=>['candidate','draft','changes_requested'].includes(x.status));const submitted=all.filter(x=>x.status==='submitted'),validated=all.filter(x=>x.status==='validated');
 const xcard=x=>{const familyCount=String(x.support_family_ids||'').split(',').filter(Boolean).length,low=familyCount<3;return `<article class="learningPipelineCard newLearningCard"><div><small>${safe(x.scope_type)}${x.scope_value?' · '+safe(x.scope_value):''} · ${low?'Échantillon très faible':'Hypothèse à examiner'}</small><b>${safe(x.theme)}</b><p>${familyCount} famille(s) documentaire(s) ayant ce motif. <b>${low?'Aucune tendance régionale démontrée.':'Vérifier la décision finale, les pièces et la diversité des dossiers.'}</b></p><em>${x.status==='changes_requested'?'Retour manager : '+safe(x.manager_note||'À reprendre'):'Les motifs cooccurrents ne sont pas comptés comme tendances indépendantes. Fréquence documentaire ≠ taux de rejet.'}</em></div><button class="btn secondary small" data-action="review-learning" data-id="${safe(x.id)}">${x.status==='candidate'?'Vérifier / adapter':'Reprendre'}</button></article>`};
 host.innerHTML=`<section class="section"><div class="sectionHead"><div><h2>Propositions à examiner</h2><p>${pending.length} brouillon(s), ${submitted.length} soumis, ${validated.length} validés. La première lecture ne présente pas les conclusions brutes du calcul comme une règle acquise.</p></div>${isManager()?routeButton('manager','File manager'):''}</div><div class="learningPipelineList">${pending.slice(0,8).map(xcard).join('')||'<div class="successBanner">Aucune proposition en attente.</div>'}</div>${pending.length>8?`<details class="learningFurther"><summary>Voir ${pending.length-8} autre(s) proposition(s)</summary><div class="learningPipelineList">${pending.slice(8,60).map(xcard).join('')}</div></details>`:''}</section>`;
 },{id:'business_refinements',mode:'replace'});

 // The worklist uses the same financial taxonomy as the BI, without a
 // second API request or forcing result IP BOX into a fictitious IS gain.
 
 IPBox.extend('transverseFiltersHtml',function(next,items,context){const html=next(items,context);if(context!=='cases')return html;const selected=state.caseNatureFilter||'';const control=`<label><span>Nature financière</span><select data-case-nature><option value="">Toutes les natures</option><option value="ipbox_result" ${selected==='ipbox_result'?'selected':''}>Résultat IP BOX</option><option value="is_gain" ${selected==='is_gain'?'selected':''}>Gain / enjeu d’IS</option><option value="unqualified" ${selected==='unqualified'?'selected':''}>Nature à qualifier</option></select></label>`;return html.replace('<button class="btn ghost small" data-action="reset-global-filters">',control+'<button class="btn ghost small" data-action="reset-global-filters">')},{id:'business_refinements',mode:'around'});
 
 IPBox.extend('applyTransverseFilters',function(next,items){const base=next(items);const nature=state.caseNatureFilter||'';return nature?base.filter(x=>(x.amount_natures||['unqualified']).includes(nature)):base},{id:'business_refinements',mode:'around'});
 document.addEventListener('change',e=>{const sel=e.target.closest('[data-case-nature]');if(!sel)return;state.caseNatureFilter=sel.value;refreshCaseList()});
 
 IPBox.extend('renderBIBody',function(next,d){next(d);const root=$('#content');if(!root)return;const filter=root.querySelector('.biMoreFilters .biFilters');if(filter&&!filter.querySelector('[data-bi-filter="amount_nature"]')){const node=document.createElement('label');node.innerHTML=`<span>Nature de montant</span><select data-bi-filter="amount_nature">${biOpt('','Toutes les natures',state.biFilters.amount_nature)}${(d.filter_options?.amount_natures||[]).map(x=>biOpt(x.value,x.label,state.biFilters.amount_nature)).join('')}</select>`;filter.append(node)}
 // Les natures financières restent disponibles dans les filtres sans bandeau redondant.

 if(state.biFilters.region){const canvas=root.querySelector('.territoryCompositionCanvas');if(canvas){canvas.classList.add('regionCityContinuity');const intro=canvas.querySelector('.territoryCompositionIntro');if(intro){const p=document.createElement('p');p.className='cityContinuityHint';p.textContent=state.biFilters.city?'Étape 3 · SIE et services de la ville : cliquer sur une unité pour affiner le dossier.':'Étape 2 · Villes de la région : même lecture territoriale, sélectionnez une ville pour poursuivre le zoom.';intro.append(p)}}}
 },{id:'business_refinements',mode:'around'});
 
 /* File d'anomalies : le serveur renvoie des pages de 250 ; on les enchaîne pour que la file soit complète quel que soit son volume. */
window.ipboxLoadAnomalies=async function(ttl){
 const url=offset=>`/api/governance/anomalies?limit=250&offset=${offset}`;
 const first=await API.call(url(0),{cacheTtl:ttl,timeout:30000});
 let items=[...(first.items||[])],guard=0;
 while((first.count||0)>items.length&&guard++<40){
  const page=await API.call(url(items.length),{cacheTtl:ttl,timeout:30000});
  if(!(page.items||[]).length)break;
  items=items.concat(page.items);
 }
 return {...first,items,shown:items.length};
};
IPBox.extend('renderManager',async function(next){await next();if(state.view!=='manager'||!isManager())return;const root=$('#content');if(!root)return;const shell=document.createElement('section');shell.className='section governanceAlerts';shell.innerHTML='<div class="sectionHead"><div><h2>Contrôle des étapes & commentaires</h2><p>Analyse des répétitions et contradictions à vérifier avant toute fusion ou suppression.</p></div></div><div class="empty">Analyse des jalons en cours…</div>';
 const first=root.querySelector('.govManagerSection');if(first)first.after(shell);else root.append(shell);
 try{const d=await window.ipboxLoadAnomalies(12000);if(state.view!=='manager')return;
 window.IPBoxGovernanceRadar={items:d.items||[],count:d.count||0,method_note:d.method_note||'',by_type:d.by_type||{}};
 if(typeof window.renderIPBoxGovernanceRadar==='function')window.renderIPBoxGovernanceRadar(shell);
 else shell.innerHTML='<div class="warningBanner">Module de filtres non chargé. Rechargez avec Ctrl+F5.</div>';
 }catch(e){shell.innerHTML=`<div class="warningBanner">Le contrôle des étapes n’a pas pu être chargé : ${safe(e.message||e)}.</div>`}
 },{id:'business_refinements',mode:'around'});

 // Minimise redundant identity/situation data duplicated in the dossier header,
 // while preserving provenance and the full financial/per-year views.
 
 IPBox.extend('renderFamilyModal',function(next,f,tab){next(f,tab);const strip=document.querySelector('.familyWorkspace .consultantIdentityStrip');if(strip)strip.remove();},{id:'business_refinements',mode:'around'});

 document.addEventListener('click',e=>{const a=e.target.closest('[data-action="knowledge-filter-region"]');if(!a)return;state.globalFilters=state.globalFilters||{};state.globalFilters.region=a.dataset.region||'';state.globalFilters.sie='';state.globalFilters.inspector='';renderLearning().catch(err=>showPageError(err,'Connaissances'));});
})();
