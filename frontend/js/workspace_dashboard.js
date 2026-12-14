/* Portfolio home: canonical worklist data and local, actor-scoped preferences. */
(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fold=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 const tab=v=>v==='finance'?'decisions':v==='process'?'case':['overview','case','decisions','documents','analysis','quality'].includes(v)?v:'overview';
 const Overview=root.WorkspaceOverview||(typeof require==='function'?require('./workspace_overview.js'):null);
 const laneNames={CF:'Contrôle fiscal',DIC:'DIC',RPC:'RPC',TA:'Contentieux / TA',RESCRIT:'Rescrit'};
 const views={all:'Tous',priority:'Priorités',favorites:'Favoris',recent:'Récents',missing:'Pièces à rattacher',multi:'Multiprocess',active:'En cours'};
 const defaultFilters=()=>({query:'',region:'',year:'',process:'',sector:'',activity:'',view:'all',sort:'priority'});
 const number=v=>new Intl.NumberFormat('fr-FR').format(v);
 function lanes(f){
  const result=new Set();
  for(const value of Array.isArray(f.process_lanes)?f.process_lanes:[]){
   const s=fold(value).trim();
   if(s==='cf'||s.includes('controle fiscal'))result.add('CF');
   if(s==='dic')result.add('DIC');
   if(s==='rpc'||s.includes('reclamation'))result.add('RPC');
   if(s==='ta'||s.includes('contentieux')||s.includes('tribunal administratif'))result.add('TA');
   if(s==='rescrit')result.add('RESCRIT');
  }
  if(f.has_control)result.add('CF');if(f.has_dic)result.add('DIC');if(f.has_claim)result.add('RPC');if(f.has_ta)result.add('TA');
  return Object.keys(laneNames).filter(key=>result.has(key));
 }
 const years=f=>[...new Set(String(Array.isArray(f.years)?f.years.join(';'):f.years||'').match(/\b(?:19|20|21)\d{2}\b/g)||[])].sort();
 const yearsFor=(f,process)=>laneNames[process]?(f.procedure_years?.[process==='TA'?'CONTENTIEUX':process]||[]):years(f);
 const isPriority=f=>['haute','critique'].includes(f.priority?.band)||f.priority?.required_now===true;
 const hasProof=f=>f.has_probative_document===true||f.has_probative_document===1||Number(f.probative_document_count)>0;
 function stats(families=[]){
  const seen=new Set();families=families.filter(f=>{if(seen.has(f.family_id))return false;seen.add(f.family_id);return true;});
  const s={total:families.length,active:0,priority:0,missing:0,multi:0,documented:0,lanes:{CF:0,DIC:0,RPC:0,TA:0,RESCRIT:0}};
  for(const f of families){if(f.lifecycle==='en_cours')s.active++;if(isPriority(f))s.priority++;if(hasProof(f))s.documented++;else s.missing++;const l=lanes(f);if(l.length>1)s.multi++;l.forEach(k=>s.lanes[k]++);}
  return s;
 }
 function normalizePrefs(raw){
  const validId=id=>typeof id==='string'&&id.length>0&&id.length<512;
  const favorites=[...new Set((Array.isArray(raw?.favorites)?raw.favorites:[]).filter(validId))].slice(0,1000);
  const seen=new Set(),recent=[];
  const candidates=(Array.isArray(raw?.recent)?raw.recent:[]).filter(x=>x&&validId(x.id)&&Number.isFinite(x.at)&&x.at>=0).sort((a,b)=>b.at-a.at);
  for(const x of candidates){if(seen.has(x.id))continue;seen.add(x.id);recent.push({id:x.id,tab:tab(x.tab),at:x.at});if(recent.length===30)break;}
  return {version:1,favorites,recent};
 }
 const storageKey=actor=>'ipbox.workspace.v1:'+String(actor||'consultant');
 function readPrefs(storage,actor){try{return normalizePrefs(JSON.parse(storage?.getItem(storageKey(actor))||'null'))}catch{return normalizePrefs(null)}}
 function writePrefs(storage,actor,prefs){try{if(!storage)return false;storage.setItem(storageKey(actor),JSON.stringify(normalizePrefs(prefs)));return true}catch{return false}}
 function selectFamilies(families=[],filters={},raw={}){
  const f={...defaultFilters(),...filters},p=normalizePrefs(raw),fav=new Set(p.favorites),recent=new Map(p.recent.map((x,i)=>[x.id,i]));
  const needles=fold(f.query).trim().split(/\s+/).filter(Boolean);
  const dossierIds=new Set();
  const selected=families.filter(x=>{
   if(f.region&&x.region!==f.region||f.year&&!yearsFor(x,f.process).includes(String(f.year))||(f.process==='none'?lanes(x).length>0:f.process&&!lanes(x).includes(f.process)))return false;
   if(f.view==='priority'&&!isPriority(x)||f.view==='active'&&x.lifecycle!=='en_cours'||f.view==='missing'&&hasProof(x)||f.view==='multi'&&lanes(x).length<2||f.view==='favorites'&&!fav.has(x.family_id)||f.view==='recent'&&!recent.has(x.family_id))return false;
   if(f.sector==='missing'?!!x.activity:f.sector&&f.sector!==[x.activity?.version,x.activity?.division].join(':'))return false;
   if(f.activity&&f.activity!==[x.activity?.version,x.activity?.code].join(':'))return false;
   const hay=fold([x.activity?.code,x.activity?.label,x.activity?.sector,x.company,x.siren,x.sie,x.region,x.inspector,x.consultant_in_charge,x.group_name,x.control_direction,x.direction,x.city,x.address,...years(x)].join(' '));
   if(!needles.every(n=>hay.includes(n))||dossierIds.has(x.family_id))return false;
   dossierIds.add(x.family_id);
   return true;
  });
  return selected.sort((a,b)=>{
   if(f.view==='recent')return recent.get(a.family_id)-recent.get(b.family_id);
   if(f.sort==='priority'){const gap=Number(b.priority?.score||0)-Number(a.priority?.score||0);if(gap)return gap;}
   return String(a.company||a.family_id).localeCompare(String(b.company||b.family_id),'fr',{sensitivity:'base'})||String(a.family_id).localeCompare(String(b.family_id));
  });
 }
 function nextAction(f){return {label:String(f.priority?.label||(hasProof(f)?'Ouvrir le dossier':'Rattacher la pièce clé')),tab:tab(f.priority?.tab||(hasProof(f)?'overview':'documents'))}}
 const csvCell=v=>'"'+String(v??'').replace(/^[\s]*[=+@\-\t\r]/,m=>"'"+m).replace(/"/g,'""')+'"';
 function exportCsv(families,filters={}){
  const f={...defaultFilters(),...filters};
  const rows=[['Portefeuille — liste affichée'],['Recherche',f.query||'Toutes'],['Région',f.region||'Toutes'],['Exercice',f.year||'Tous'],['Procédure',laneNames[f.process]||'Toutes'],['Secteur NAF',f.sector||'Tous'],['Sous-activité NAF',f.activity||'Toutes'],['Liste',views[f.view]||'Tous'],['Tri',f.view==='recent'?'Consultations récentes':f.sort==='company'?'Société':'Priorité'],['Nombre de dossiers',families.length],['Définitions','Une ligne par dossier. Présence d’une procédure identifiée, sans décompte de jalons observés. Pièce probante : indicateur documentaire du dossier. Priorité : règle du portefeuille, à examiner par le consultant.'],[],['Identifiant','Société','SIREN','Région','SIE','Inspecteur','Exercices','Procédures identifiées','Situation','Pièces rattachées','Pièce probante présente','Priorité','Prochaine action','Nomenclature NAF','Secteur','Code NAF','Sous-activité']];
  for(const x of families)rows.push([x.family_id,x.company,x.siren,x.region,x.sie,x.inspector,yearsFor(x,f.process).join(', '),lanes(x).map(k=>laneNames[k]).join(', '),x.lifecycle==='en_cours'?'En cours':x.lifecycle==='cloture'?'Clôturé':'À qualifier',Number(x.document_count)||0,hasProof(x)?'Oui':'Non',x.priority?.band||'',nextAction(x).label,x.activity?.version||'',x.activity?.sector||'',x.activity?.code||'',x.activity?.label||'']);
  return '\ufeff'+rows.map(r=>r.map(csvCell).join(';')).join('\r\n');
 }
 const icon=(name)=>{
  const shapes={folder:'M3 7h6l2 2h10v11H3z M3 7V4h6l2 3',clock:'M12 7v5l3 2 M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0',flag:'M5 21V3m0 1h14l-3 4 3 4H5',file:'M14 3H5v18h14V8z M14 3v6h5 M8 13h8 M8 17h5',search:'M20 20l-5-5 M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0',star:'m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9z',export:'M12 3v12m-4-4 4 4 4-4 M4 15v6h16v-6'};
  return `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${shapes[name]||shapes.folder}"/></svg>`;
 };
 const metricDefinitions={all:'Nombre de dossiers du portefeuille, chaque dossier compté une fois. Cliquer pour afficher tous les dossiers.',active:'Dossiers dont la situation est « en cours ». Cliquer pour les afficher.',priority:'Dossiers classés en priorité haute ou critique, ou nécessitant une action immédiate selon les règles existantes. Cliquer pour les afficher.',missing:'Dossiers sans pièce probante identifiée. Des documents non probants peuvent déjà être rattachés. Cliquer pour les afficher.'};
 function metricsHtml(s,filter='all',compact=false){
  return [['all',s.total,'Dossiers du portefeuille','folder','blue'],['active',s.active,'En cours','clock','teal'],['priority',s.priority,'À traiter en priorité','flag','amber'],['missing',s.missing,'Sans pièce probante','file','slate']].map(([view,value,label,i,color])=>`<button type="button" class="workspaceMetric ${color}" data-workspace-queue="${view}" aria-pressed="${filter===view}" title="${E(metricDefinitions[view])}"><span class="workspaceMetricIcon">${icon(i)}</span><strong>${number(value)}</strong><span>${compact?({all:'Dossiers',active:'En cours',priority:'Priorités',missing:'À documenter'}[view]):label}</span><i aria-hidden="true">↗</i></button>`).join('');
 }
 function rowHtml(f,prefs,view,process){
  const fav=prefs.favorites.includes(f.family_id),action=nextAction(f),visit=prefs.recent.find(x=>x.id===f.family_id),year=yearsFor(f,process),ls=lanes(f);
  const reviewLane=ls.find(k=>yearsFor(f,k).length);
  const label=view==='recent'?'Reprendre le dossier':action.label,target=view==='recent'&&visit?visit.tab:action.tab;
  return `<article class="workspaceRow" data-workspace-family="${E(f.family_id)}"><button type="button" class="workspaceFavorite${fav?' selected':''}" data-workspace-favorite="${E(f.family_id)}" aria-pressed="${fav}" aria-label="${fav?'Retirer des favoris':'Ajouter aux favoris'} : ${E(f.company)}" title="${fav?'Retirer des favoris':'Ajouter aux favoris'}">${icon('star')}</button><div class="workspaceRowIdentity"><button type="button" class="workspaceCompany" data-action="open-family" data-id="${E(f.family_id)}">${E(f.company||f.family_id)}</button><span>${E([f.region,f.sie].filter(Boolean).join(' · ')||'Localisation à compléter')}</span><small>${f.activity?E(f.activity.code+' · '+f.activity.label)+'<br>':''}${E(year.length?year.join(' · '):'Exercices à préciser')}</small>${reviewLane?`<button class="workspaceTextBtn" data-review-lane="${E(reviewLane)}" data-family="${E(f.family_id)}">Qualifier une décision</button>`:''}</div><div class="workspaceRowState"><div class="workspaceBadges">${ls.map(k=>`<span class="workspaceLane ${k}">${E(k)}${yearsFor(f,k).length?' · '+E(yearsFor(f,k).join(', ')):''}</span>`).join('')||'<span class="workspaceLane">Procédure à préciser</span>'}</div><span class="workspaceProof ${hasProof(f)?'ready':'missing'}">${hasProof(f)?'Pièce probante liée':'Pièce probante à rattacher'}</span>${isPriority(f)?`<span class="workspacePriority" title="${E((f.priority?.reasons||[]).join(' · '))}">Priorité ${E(f.priority?.band||'haute')}</span>`:''}</div><button type="button" class="workspaceNext" data-action="open-family-tab" data-id="${E(f.family_id)}" data-tab="${E(target)}"><span>${E(label)}</span><span aria-hidden="true">→</span></button></article>`;
 }
 const admissionLane=key=>key==='DIC'||key==='RPC';
 const linkedTA=(f,key)=>f.next_paths?.[key]?.includes('CONTENTIEUX')===true;
 const annualProcedure={CF:'controle_fiscal',RESCRIT:'rescrit',DIC:'dic',RPC:'reclamation_contentieuse',TA:'contentieux'};
 function caseProcedure(f,key){
  if(!annualProcedure[key]&&!f.procedure_reviews?.[key])return {status:key==='CF'?(f.cf_lifecycle||'non_qualifie'):f.lifecycle,outcome:f.outcome};
  const states=yearsFor(f,key).map(year=>{
   const reviewed=f.procedure_reviews?.[key]?.[year];
   if(reviewed)return {procedure:annualProcedure[key]||'controle_fiscal',kind:reviewed.outcome==='en_cours'?'open':'closed',terminal:reviewed.outcome!=='en_cours',outcome:reviewed.outcome,source_rank:100};
   const state=f.year_states?.[year];
   return state?.by_procedure?.[annualProcedure[key]||'controle_fiscal']||state?.procedural;
  });
  const matches=s=>s?.procedure===(annualProcedure[key]||'controle_fiscal');
  if(states.some(s=>matches(s)&&s.kind==='open'))return {status:'en_cours',outcome:'en_cours'};
  if(states.length&&states.every(s=>matches(s)&&s.kind==='closed'&&s.terminal)){
   const outcomes=new Set(states.map(s=>s.outcome));
   if(admissionLane(key)&&states.some(s=>!(s.source_rank>=92))){
    const outcome=outcomes.size===1?states[0].outcome:'mixte';
    return {status:'cloture',outcome:outcome+'_signale'};
   }
   return {status:'cloture',outcome:outcomes.size===1?states[0].outcome:'mixte'};
  }
  return {status:'non_qualifie',outcome:'non_qualifie'};
 }
 const procedureStatus=(f,key)=>caseProcedure(f,key).status;
 function listHtml(families,filters,prefs,page=1){
  const selected=selectFamilies(families,filters,prefs),pages=Math.max(1,Math.ceil(selected.length/6)),current=Math.max(1,Math.min(pages,page));
  const active=Object.entries({...defaultFilters(),...filters}).some(([k,v])=>k==='sort'?v!=='priority':k==='view'?v!=='all':Boolean(v));
  const counts=Object.fromEntries(['all','priority','favorites','recent','multi'].map(view=>[view,selectFamilies(families,{...filters,view},prefs).length]));
  const inProgress=selected.filter(f=>procedureStatus(f,filters.process)==='en_cours').length;
  const closed=selected.filter(f=>procedureStatus(f,filters.process)==='cloture').length;
  const groupSummary=filters.process?`<div class="workspaceFilteredSummary"><strong>${number(selected.length)} dossiers</strong><span>${inProgress} en cours</span><span>${closed} clôturés</span>${selected.length>inProgress+closed?`<span>${selected.length-inProgress-closed} à qualifier</span>`:''}</div>`:'';
  return `${groupSummary}<nav class="workspaceQueues" aria-label="Listes du portefeuille">${Object.keys(counts).map(k=>`<button type="button" data-workspace-queue="${k}" aria-pressed="${filters.view===k}">${views[k]} <span>${number(counts[k])}</span></button>`).join('')}</nav><div class="workspaceResultsBar"><p role="status" aria-live="polite"><b>${number(selected.length)}</b> dossier${selected.length>1?'s':''} ${active?'correspondant'+(selected.length>1?'s':''):'dans la liste'}${['active','missing'].includes(filters.view)?` · ${E(views[filters.view])}`:''}</p>${active?'<button type="button" class="workspaceTextBtn" data-workspace-reset>Effacer les filtres</button>':''}</div><div class="workspaceRows">${selected.slice((current-1)*6,current*6).map(f=>rowHtml(f,prefs,filters.view,filters.process)).join('')||`<div class="workspaceEmpty">${icon(filters.view==='favorites'?'star':'search')}<h3>${filters.view==='favorites'?'Aucun favori dans cette sélection':filters.view==='recent'?'Aucun dossier récent dans cette sélection':'Aucun dossier correspondant'}</h3><p>${filters.view==='favorites'?'Ajoutez une étoile à vos dossiers pour les retrouver ici.':filters.view==='recent'?'Les dossiers que vous consultez apparaîtront ici.':'Modifiez la recherche ou les filtres pour élargir la liste.'}</p>${families.length?'<button type="button" class="btn secondary small" data-workspace-reset>Afficher tous les dossiers</button>':'<button type="button" class="btn secondary small" data-workspace-nav="control">Ouvrir un premier dossier</button>'}</div>`}</div><footer class="workspaceListFooter"><span>${selected.length?`${(current-1)*6+1}–${Math.min(current*6,selected.length)} sur ${number(selected.length)}`:'0 dossier'}</span><nav aria-label="Pages du portefeuille"><button type="button" data-workspace-page="${current-1}"${current===1?' disabled':''} aria-label="Page précédente">←</button><span>${current} / ${pages}</span><button type="button" data-workspace-page="${current+1}"${current===pages?' disabled':''} aria-label="Page suivante">→</button></nav></footer>`;
 }
 function overviewHtml(families){
  const s=stats(families),percent=s.total?Math.round(s.documented/s.total*100):0;
  return `<section class="workspaceOverview"><header><h2>Les parcours du portefeuille</h2><span>Dossiers avec une voie identifiée</span></header><div class="workspaceLaneChart">${Object.entries(laneNames).map(([key,label])=>`<button type="button" data-workspace-process="${key}" title="${E(label)} : ${s.lanes[key]} dossier(s) avec cette voie identifiée. Un dossier peut avoir plusieurs voies."><span>${E(label)}<b>${number(s.lanes[key])}</b></span><i aria-hidden="true"><em style="width:${s.total?s.lanes[key]/s.total*100:0}%"></em></i></button>`).join('')}</div><button type="button" class="workspaceMulti" data-workspace-queue="multi"><b>${number(s.multi)}</b><span>Dossiers multiprocess</span><i aria-hidden="true">→</i></button></section><section class="workspaceDocumentation"><div class="workspaceDonut" style="--coverage:${percent}%" role="img" aria-label="${s.documented} dossier(s) sur ${s.total} avec au moins une pièce probante"><b>${percent}<small>%</small></b></div><div><h2>Couverture documentaire</h2><p><b>${number(s.documented)} / ${number(s.total)}</b> dossiers avec une pièce probante</p><button type="button" class="workspaceTextBtn" data-workspace-queue="missing">Voir les pièces à rattacher →</button></div></section>`;
 }
 function resumeFamilies(families=[],raw={}){
  const prefs=normalizePrefs(raw),byId=new Map(families.map(f=>[f.family_id,f]));
  const recent=prefs.recent.filter(x=>byId.has(x.id)).slice(0,3).map(x=>({...byId.get(x.id),resume_tab:tab(x.tab)}));
  if(recent.length)return {kind:'recent',title:'Reprendre un dossier',note:'Vos dernières consultations',items:recent};
  const favorites=selectFamilies(families,{view:'favorites'},prefs).slice(0,3);
  if(favorites.length)return {kind:'favorites',title:'Vos dossiers favoris',note:'Les dossiers que vous avez épinglés',items:favorites.map(f=>({...f,resume_tab:'overview'}))};
  return {kind:'priority',title:'Dossiers à retrouver',note:'Sélection du portefeuille · par priorité',items:selectFamilies(families,{},prefs).slice(0,3).map(f=>({...f,resume_tab:nextAction(f).tab}))};
 }
 function resumeHtml(families,prefs){
  const r=resumeFamilies(families,prefs);
  return `<aside class="workspaceResume" aria-label="Reprendre un dossier"><header><div><span class="workspaceKicker">Continuer</span><h2>${r.title}</h2><p>${r.note}</p></div><span class="workspaceResumeIcon" aria-hidden="true">${icon('clock')}</span></header><div class="workspaceResumeRows">${r.items.map(f=>`<button type="button" class="workspaceResumeRow" data-action="open-family-tab" data-id="${E(f.family_id)}" data-tab="${E(f.resume_tab)}"><span class="workspaceAvatar" aria-hidden="true">${E(String(f.company||'?').split(/\s+/).slice(0,2).map(v=>v[0]).join(''))}</span><span><b>${E(f.company)}</b><small>${E([years(f).join(', '),f.sie||f.region].filter(Boolean).join(' · ')||'Ouvrir le dossier')}</small></span><i aria-hidden="true">↗</i></button>`).join('')||'<div class="workspaceResumeEmpty"><b>Votre premier dossier commence ici</b><p>Créez un dossier depuis la mission contrôle fiscal / DIC.</p></div>'}</div><button type="button" class="workspaceResumeMore" data-workspace-panel="portfolio">Rechercher dans le portefeuille <span aria-hidden="true">→</span></button></aside>`;
 }
 function activeFiltersHtml(filters){
  const names={query:'Recherche',region:'Région',year:'Exercice',process:'Procédure',sector:'Secteur',activity:'Code NAF'};
  return Object.entries(names).filter(([key])=>filters[key]).map(([key,label])=>`<button type="button" data-workspace-clear="${key}" aria-label="Retirer le filtre ${E(label)}"><span>${label} : ${E(filters[key])}</span><b aria-hidden="true">×</b></button>`).join('');
 }
 function dashboardTarget(name,role='consultant'){
  const targets={portfolio:{view:'cases'},finance:{view:'bi',lens:'decisions'},cartography:{view:'bi',lens:'territories'},sectors:{view:'bi',lens:'sectors'},dataroom:{view:'import'},control:{view:'control'},dic:{view:'control'},followups:{followups:true},rpc:{view:'learning'},sie:{view:'sie'},research:{view:'research'},lessons:{view:'research'},digibot:{assistant:true},guide:{view:'docs'},quality:{view:['manager','admin'].includes(role)?'quality':'import'},validation:{view:'manager'},review:{view:'review'}};
  if(!Object.hasOwn(targets,name)||['validation','review'].includes(name)&&!['manager','admin'].includes(role))return null;
  return targets[name];
 }
 function familyOrderForPanel(families,filters,prefs,panel,researchIds,id){
  if(panel==='research'){const ids=[...new Set(researchIds||[])];return ids.includes(id)?ids:[id]}
  return selectFamilies(families,filters,prefs).map(f=>f.family_id);
 }
 function topicLinks(summary){return (summary?.learning?.topics||[]).map(t=>`<button type="button" class="btn secondary small" data-dashboard-theme="${E(t.label)}">${E(t.label)} <small>${number(t.readings)} lectures</small></button>`).join('')}
 function procedureToolsHtml(process){
  const tools={
   CF:[['declare-control','Déclarer ou actualiser un contrôle fiscal'],['followups','Voir les DIC et RPC suivies d’un contrôle']],
   DIC:[['declare-dic','Déclarer ou actualiser une DIC']],
   RPC:[['prepare-rpc','Préparer une RPC']],
  };
  const labels={CF:'Contrôle fiscal',DIC:'DIC',RPC:'RPC'};
  const selected=tools[process];
  if(!selected)return '';
  const actions=selected.map(([key,label])=>`<button type="button" class="btn secondary" data-dashboard-nav="${key}">${label}</button>`);
  return `<h2 id="workspaceControlToolsTitle">Outils · ${labels[process]}</h2><div class="formActions">${actions.join('')}</div>`;
 }
  function controlOutcome(f){
   if(f.procedure_reviews?.CF){
    const reviewed=caseProcedure(f,'CF').outcome;
    if(reviewed==='favorable')return 'Accepté';
    if(['defavorable','favorable_partiel'].includes(reviewed))return 'Redressement';
   }
   const years=yearsFor(f,'CF');
   const decisions=years.map(year=>f.year_states?.[year]?.by_procedure?.controle_fiscal||f.year_states?.[year]?.procedural);
   const isControl=d=>d?.procedure==='controle_fiscal'&&d.terminal;

   if(f.cf_redressed||decisions.some(d=>isControl(d)&&['defavorable','favorable_partiel'].includes(d.outcome)))return 'Redressement';
   if(years.length&&decisions.every(d=>isControl(d)&&d.outcome==='favorable'))return 'Accepté';
   return procedureStatus(f,'CF')==='en_cours'?'En cours':'Issue à préciser';
  }
 function compositionHtml(families,key,choices={}){
  if(!key)return '';
  const rows=selectFamilies(families,{process:key}),title=laneNames[key]||'Sans procédure identifiée';
  const leaves=items=>items.map(f=>{
   const years=yearsFor(f,key);
   const decisions=years.flatMap(year=>(key==='CF'?['CF','RH1','RH2']:[key]).flatMap(k=>{
    const entry=f.procedure_reviews?.[k]?.[year];
    const annual=f.year_states?.[year]?.by_procedure?.[annualProcedure[k]];
    const outcome=entry?.outcome||(annual?.terminal?annual.outcome:null);
    const label={en_cours:'En cours',favorable:'Favorable',defavorable:'Défavorable',favorable_partiel:'Partiellement favorable'}[outcome];
    return label?[`<small>${E(year)} · ${E(k)} · ${label}${entry?' · qualifié':''}</small>`]:[];
   })).join('');
   return `<button type="button" class="compositionLeaf" data-action="open-family" data-id="${E(f.family_id)}"><b>${E(f.company)}</b><small>${years.length?E(years.join(' · ')):'Exercice à préciser'}</small>${decisions}</button>${key!=='none'&&years.length?`<button class="btn secondary small" data-review-lane="${key}" data-family="${E(f.family_id)}">Qualifier</button>`:`<button class="btn secondary small" data-action="edit-family" data-id="${E(f.family_id)}">Compléter le dossier</button>`}`;
  }).join('');
  const groups=[['en_cours','En cours'],['cloture','Clôturés'],['non_qualifie','À qualifier']].map(([code,label])=>{
   const items=rows.filter(f=>{const status=procedureStatus(f,key);return code==='non_qualifie'?!['en_cours','cloture'].includes(status):status===code});
   return {code,label,items};
  });
  const axes={region:'Région',outcome:key==='CF'?'Issue du contrôle':annualProcedure[key]?'Issue de la procédure':'Issue du dossier'};
  if(admissionLane(key))axes.recours='Recours au TA';
  const outcomeLabels={defavorable_signale:'Refus signalé · à confirmer',favorable_partiel_signale:'Admission partielle signalée · à confirmer',mixte_signale:'Issues mixtes signalées · à confirmer',favorable_signale:'Acceptation signalée · à confirmer',favorable:'Favorable',defavorable:'Défavorable',favorable_partiel:'Partiellement favorable',mixte:'Issues mixtes',en_cours:'En cours',contentieux:'Contentieux en cours'};
  function valueFor(f,axis){
   if(axis==='recours')return linkedTA(f,key)?'Contestation liée au TA':'Aucun recours lié identifié';
   if(axis==='region')return f.region||'Région à préciser';
   if(key==='CF')return controlOutcome(f);
   return outcomeLabels[caseProcedure(f,key).outcome]||'Issue à préciser';
  }
  function branch(g){
   const state=choices[key+'|'+g.code]||{};
   const filters=state.filters||[];
   const available=Object.keys(axes).filter(axis=>!filters.some(x=>x.axis===axis));
   const preferred=g.code!=='cloture'?'region':'outcome';
   const axis=available.includes(state.axis)?state.axis:available.includes(preferred)?preferred:available[0];
   const items=g.items.filter(f=>filters.every(x=>valueFor(f,x.axis)===x.value));
   const grouped=new Map();
   if(axis)for(const f of items){const name=valueFor(f,axis);grouped.set(name,(grouped.get(name)||0)+1)}
   const tone=name=>axis!=='outcome'?'':['Favorable','Accepté'].includes(name)?' favorable':['Défavorable','Redressement','Redressement déduit du TA'].includes(name)?' adverse':name.includes('cours')?' ongoing':'';
   const ranked=[...grouped].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],'fr'));
   const bucket=([name,count])=>`<button type="button" class="branchBucket${tone(name)}" data-branch-pick="${E(name)}" data-axis="${axis}" style="--share:${100*count/items.length}%"><span>${E(name)}</span><b>${count}</b><i aria-hidden="true">›</i></button>`;
   const overflow=ranked.slice(4);
   const buckets=ranked.slice(0,4).map(bucket).join('')+(overflow.length?`<details class="branchMore"><summary>Afficher ${overflow.length} ${overflow.length===1?'autre':'autres'} ${axis==='region'?'région':'issue'}${overflow.length===1?'':'s'}</summary>${overflow.map(bucket).join('')}</details>`:'');
   return `<div class="branchExplorer" data-branch="${g.code}">${filters.map((x,i)=>`<button type="button" class="branchCrumb" data-branch-back="${i}">${E(axes[x.axis])} · ${E(x.value)} ×</button>`).join('')}${axis?`<nav aria-label="Classer les dossiers ${E(g.label)}">${available.map(a=>`<button type="button" aria-pressed="${axis===a}" data-branch-axis="${a}">${axes[a]}</button>`).join('')}</nav>`:''}${buckets}${filters.length||g.code==='non_qualifie'||key==='none'?`<details class="compositionRegion" open><summary>Dossiers sélectionnés · ${items.length}</summary>${leaves(items)}</details>`:''}</div>`;
  }
  return `<section class="compositionMap" aria-label="Composition du chiffre"><header><div><small>Composition du portefeuille</small><h2>${E(title)} · ${rows.length} dossier${rows.length===1?'':'s'}</h2></div><button class="btn secondary small" type="button" data-close-composition>Replier</button></header><div class="compositionBar" aria-hidden="true">${groups.map(g=>`<i class="${g.code}" style="flex:${g.items.length}"></i>`).join('')}</div><div class="compositionBranches">${groups.filter(g=>g.items.length).map(g=>`<section class="compositionBranch ${g.code}"><h3>${g.label} <b>${g.items.length}</b></h3>${branch(g)}</section>`).join('')}</div></section>`;
 }
 function homeHtml({consultantName='',plannerOwner='',plannerOpen=false,plannerKey='',plannerFamily='',calendarOffset=0,calendarDay='',composition='',compositionChoices={},families=[],role='consultant',filters=defaultFilters(),prefs=normalizePrefs(null),page=1,panel='start',filtersOpen=false,catalogues=[],overview=null,overviewLoading=false,overviewError='',quickSearch={axis:'all',value:''}}={}){
  const regions=[...new Set(families.map(f=>f.region).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'fr'));
  const sectors=[...new Map([...families.filter(x=>x.activity).map(x=>x.activity),...catalogues.flatMap(c=>c.divisions.map(d=>({version:c.version,division:d.code,sector:d.label})))].map(x=>[x.version+':'+x.division,x])).values()].sort((a,b)=>a.sector.localeCompare(b.sector,'fr'));
  const activities=[...new Map([...families.filter(x=>x.activity).map(x=>x.activity),...catalogues.flatMap(c=>c.activities.filter(a=>filters.sector===c.version+':'+a.division).map(a=>({...a,version:c.version})))].filter(a=>!filters.sector||filters.sector===a.version+':'+a.division).map(a=>[a.version+':'+a.code,a])).values()].sort((a,b)=>a.label.localeCompare(b.label,'fr'));
  const allYears=[...new Set(families.flatMap(years))].sort().reverse();
  const options=(list,value,all)=>`<option value="">${all}</option>`+list.map(x=>`<option value="${E(x)}"${String(value)===x?' selected':''}>${E(x)}</option>`).join('');
  const active=activeFiltersHtml(filters),primary=root.WorkspaceMissions?.cardsHtml?.({guided:true,kind:'primary'})||'',support=root.WorkspaceMissions?.cardsHtml?.({guided:true,kind:'support'})||'';
  const priorities=selectFamilies(families,{view:'priority'},prefs).map(f=>({family_id:f.family_id,company:f.company,label:nextAction(f).label,tab:nextAction(f).tab,band:f.priority?.band,score:f.priority?.score}));
  const portfolioCards=[['CF','Contrôles fiscaux'],['DIC','DIC'],['RPC','RPC'],['TA','Contentieux TA'],['none','Sans procédure identifiée']].map(([key,label])=>{
   const rows=selectFamilies(families,{process:key},prefs);
   if(consultantName&&key==='none'&&!rows.length)return '';
   const exercises=rows.reduce((sum,row)=>sum+yearsFor(row,key).length,0);
   const ongoing=rows.filter(f=>procedureStatus(f,key)==='en_cours').length,closed=rows.filter(f=>procedureStatus(f,key)==='cloture').length;
   const unknown=rows.length-ongoing-closed;
   const cfCount=rows.every(f=>typeof f.cf_redressed==='boolean')?rows.filter(f=>f.cf_redressed).length:null;
   const rate=(value,total)=>total>0?new Intl.NumberFormat('fr-FR',{style:'percent',maximumFractionDigits:1}).format(value/total):'—';
   let indicators='';
   if(['CF','DIC','RPC'].includes(key)){
    const control=key==='CF';
    const cohort=control?rows:rows.filter(f=>procedureStatus(f,key)==='cloture');
    const ready=cohort.every(f=>control?Number.isFinite(f.cf_tracked_eur):!!f.admissions);
    const amounts=cohort.map(f=>control?{value:f.cf_redressed_eur,total:f.cf_tracked_eur}:{value:f.admissions?.[key]?.admitted||0,total:f.admissions?.[key]?.tracked||0});
    const count=control?cfCount:ready?amounts.filter(x=>x.value>0).length:null;
    const covered=amounts.filter(x=>x.total>0).length;
    const total=amounts.reduce((sum,x)=>sum+x.total,0);
    const value=amounts.reduce((sum,x)=>sum+x.value,0);
    const label=control?'Redressement':'Décisions à confirmer';
    const favorable=rows.filter(f=>procedureStatus(f,key)==='cloture'&&caseProcedure(f,key).outcome==='favorable').length;
    const reported=admissionLane(key)?cohort.filter(f=>caseProcedure(f,key).outcome==='favorable_signale').length:0;
    const outcome=!control&&closed?`<span><b>${reported}</b> acceptation${reported===1?'':'s'} à vérifier<small>${favorable} favorable(s) confirmée(s) sur ${closed} clôtures</small></span>`:'';
    const contested=admissionLane(key)?rows.filter(f=>linkedTA(f,key)).length:0;
    const appeal=contested?`<span><b>${contested} sur ${rows.length}</b> avec contestation liée au TA</span>`:'';
    const volume=control&&count!==null&&rows.length?`<span><b>${rate(count,rows.length)}</b> des dossiers<small>${count} sur ${rows.length} · ${rows.filter(f=>f.cf_redressed).length} chiffrés</small></span>`:'';
    const euros=ready&&total>0?`<span><b>${rate(value,total)}</b> des gains d’IS suivis<small>${number(value)} € ${control?'redressés':'admis'} / ${number(total)} € suivis · ${covered} dossier${covered>1?'s':''} chiffré${covered>1?'s':''}</small></span>`:ready?'<small>Montants à renseigner</small>':'<small>Détail financier indisponible</small>';
    const admission=ready&&value>0? `<span><b>${rate(value,total)}</b> des gains suivis admis<small>${number(value)} € admis sur ${number(total)} € suivis · ${covered} / ${closed} dossiers clôturés avec montant</small></span>` : `<small>${ready?'Montant admis non documenté sur les dossiers clôturés':'Détail financier indisponible'}</small>`;
    indicators=`<span class="workspaceCfRates"><em>${label}</em>${outcome}${appeal}${volume}${control?euros:closed?admission:'Aucun dossier clôturé'}</span>`;

   }
   const money=f=>key==='CF'?f.cf_tracked_eur:key==='TA'?f.ta_tracked_eur:key==='none'?f.finance_tracked:f.admissions?.[key]?.tracked;
   const compact=new Intl.NumberFormat('fr-FR',{notation:'compact',maximumFractionDigits:2,style:'currency',currency:'EUR'});
   const amount=items=>{
    const values=items.map(money).filter(v=>Number.isFinite(v)&&v>0);
    const sum=values.reduce((a,b)=>a+b,0);
    return values.length?`<span title="${number(sum)} € · ${values.length} dossier(s) chiffré(s)">${compact.format(sum)}</span>`:'<span title="Aucun montant renseigné">Non chiffré</span>';
   };
   const bands=[['en_cours','En cours',ongoing],['cloture','Clôturés',closed],['non_qualifie','À qualifier',unknown]].filter(x=>x[2]);
   const bandFor=f=>{const v=procedureStatus(f,key);return ['en_cours','cloture'].includes(v)?v:'non_qualifie'};
   const issues=new Map();
   const labels={favorable:'Acceptés',defavorable:'Rejetés',favorable_partiel:'Partiels',mixte:'Mixtes',favorable_signale:'Acceptations à confirmer',defavorable_signale:'Refus à confirmer',favorable_partiel_signale:'Partiels à confirmer'};
   for(const f of rows.filter(f=>bandFor(f)==='cloture')){
    const name=key==='CF'?controlOutcome(f):labels[caseProcedure(f,key).outcome]||'Issue à qualifier';
    if(!issues.has(name))issues.set(name,[]);
    issues.get(name).push(f);
   }
   const chips=[...issues].map(([name,items])=>`<span class="pfChip" data-tone="${['Accepté','Acceptés'].includes(name)?'good':/Redressement|Rejetés/.test(name)?'bad':'neutral'}">${E(name)} <b>${items.length}</b> · ${amount(items)}</span>`).join('');
   return `<button type="button" class="boussolePortfolioCard pfCard" aria-expanded="${composition===key}" data-workspace-process="${key}"><span class="pfHeading"><i>${icon(({CF:'flag',DIC:'file',RPC:'folder',TA:'clock'})[key])}</i><b>${label}</b><span aria-hidden="true">→</span></span><span class="pfTotal"><span><strong>${number(rows.length)}</strong> dossier${rows.length===1?'':'s'}</span><span><b>${amount(rows)}</b><small>Enjeu suivi</small></span></span><span class="pfBar" aria-hidden="true">${bands.map(([code,,n])=>`<i class="${code}" style="flex:${n}"></i>`).join('')}</span><span class="workspaceCaseStates pfStates">${bands.map(([code,label,n])=>`<span><i class="${code}"></i>${label}<b>${n}</b>${amount(rows.filter(f=>bandFor(f)===code))}</span>`).join('')}</span>${chips?`<span class="pfChips">${chips}</span>`:''}${composition===key?indicators:''}</button>`;

  }).join('');
  const today=new Date();today.setHours(0,0,0,0);
  const iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
  const month=new Date(today.getFullYear(),today.getMonth()+calendarOffset,1);
  const start=iso(month).slice(0,7);
  const portfolioTasks=families.flatMap(f=>(f.deliverables||[]).map(t=>({...t,id:f.family_id,company:f.company,closed:f.lifecycle==='cloture',day:(t.date||'').replace(/^(\d{2})\/(\d{2})\/(\d{4})$/,'$3-$2-$1')})));
  const tasks=portfolioTasks.filter(t=>!plannerOwner||(t.owner||'unassigned')===plannerOwner);
  tasks.sort((a,b)=>(a.day||'9999').localeCompare(b.day||'9999')||a.company.localeCompare(b.company));
  const horizon=new Date(today);horizon.setDate(horizon.getDate()+7);
  const alerts=tasks.filter(t=>!t.done&&(!t.document_id||t.version)&&(!t.closed||t.version)&&t.day&&t.day<=iso(horizon));
  const overdue=alerts.filter(t=>t.day<iso(today)).length;
  const status=t=>t.done?['done','Terminé']:t.document_id&&!t.version?['neutral','À vérifier sur pièce']:t.closed&&!t.version?['neutral','Dossier clôturé']:!t.day?['neutral','Date à fixer']:t.day<iso(today)?['late','En retard']:['active','En cours'];
  const selectRow=t=>`<button type="button" class="planRow" data-plan-select="${E(t.key)}" data-family="${E(t.id)}" aria-pressed="${selected===t}"><span><strong>${E(t.company)}</strong><small>${E(t.task)}</small></span><span class="planTag ${status(t)[0]}">${E(t.date||status(t)[1])}</span></button>`;
  const days=Array.from({length:new Date(month.getFullYear(),month.getMonth()+1,0).getDate()},(_,i)=>{
   const day=start+'-'+String(i+1).padStart(2,'0'),entries=tasks.filter(t=>t.day===day),n=entries.length;
   return `<button type="button" data-cal-day="${day}" aria-pressed="${calendarDay===day}" aria-current="${day===iso(today)?'date':'false'}" aria-label="${day}, ${n} échéances" style="${i===0?'grid-column:'+((month.getDay()+6)%7+1):''}">${i+1}${entries.slice(0,2).map(t=>`<span class="calEntry planTag ${status(t)[0]}" title="${E(t.company+' · '+t.task)}">${E(t.company)} · ${E(t.task)}</span>`).join('')}${n>2?`<small>+${n-2}</small>`:''}</button>`;
  }).join('');
  const periods={late:'En retard',soon:'Sous 7 jours',undated:'Dates à fixer'};
  const displayed=calendarDay==='late'?alerts.filter(t=>t.day<iso(today)):
   calendarDay==='soon'?alerts.filter(t=>t.day>=iso(today)):
   tasks.filter(t=>calendarDay==='undated'?!t.day:calendarDay?t.day===calendarDay:t.day.startsWith(start));
  const monthLabel=month.toLocaleDateString('fr-FR',{month:'long',year:'numeric'});
  const dayLabel=d=>new Date(d+'T12:00:00').toLocaleDateString('fr-FR',{day:'numeric',month:'long',year:'numeric'});
  const next=tasks.find(t=>t.day.slice(0,7)>start&&!t.done&&(!t.closed||t.version));
  const quickViews=[['late','En retard',overdue],['soon','Sous 7 jours',alerts.length-overdue],['undated','Dates à fixer',tasks.filter(t=>!t.day).length]];
  const toolbar=`<div class="planToolbar"><div class="planQuick">${quickViews.map(([key,label,n])=>`<button data-plan-period="${key}" aria-pressed="${calendarDay===key}"><b>${n}</b> ${label}</button>`).join('')}</div><label>Responsable <select data-plan-owner>${[['','Tous'],['Consultant','Consultant'],['ONE LAW','ONE LAW'],['unassigned','À attribuer']].map(([k,name])=>`<option value="${k}" ${plannerOwner===k?'selected':''}>${name}</option>`).join('')}</select></label></div>`;
  const selected=displayed.find(t=>t.key===plannerKey&&t.id===plannerFamily)||displayed[0];
  const detail=selected?`<span class="planTag ${status(selected)[0]}">${status(selected)[1]}</span><h3>${E(selected.task)}</h3><dl><dt>Dossier</dt><dd>${E(selected.company)}</dd><dt>Échéance</dt><dd>${E(selected.date||'À fixer')}</dd><dt>Responsable</dt><dd>${E(selected.owner||'À attribuer')}</dd>${selected.kind?`<dt>Nature</dt><dd>${E(selected.kind)}</dd>`:''}</dl>${selected.document_id?`<blockquote>${E(selected.quote)}</blockquote><button class="btn secondary" data-action="view-document" data-id="${Number(selected.document_id)}" data-page="${Number(selected.page)}">Voir la pièce · p. ${Number(selected.page)}</button>`:''}<button class="btn primary" data-cal-edit="${E(selected.key)}" data-family="${E(selected.id)}">Modifier le suivi</button> <button class="btn secondary" data-action="open-family" data-id="${E(selected.id)}">Ouvrir le dossier</button>`:next?`<h3>Prochaine échéance après ${E(monthLabel)}</h3><p>${E(next.company)} · ${E(next.task)}</p><button class="btn secondary" data-plan-jump="${E(next.day)}" data-family="${E(next.id)}" data-key="${E(next.key)}">Voir le ${dayLabel(next.day)}</button>`:'Aucune échéance pour cette sélection.';
  const agenda=`<section class="workspaceAgenda"><header><div><h2>Suivi des échéances</h2><small>${plannerOwner?'Sélection · ':''}${overdue} en retard · ${alerts.length-overdue} à échéance sous 7 jours</small></div><button class="btn secondary" data-plan-toggle aria-expanded="${plannerOpen}">${plannerOpen?'Fermer le planning':'Gérer mes échéances'}</button></header>${plannerOpen?`${toolbar}<div class="planBody"><div><header><h3>Agenda</h3><button class="btn secondary small" data-plan-today>Aujourd’hui</button><button class="btn primary" data-cal-new>Ajouter une échéance</button></header><div class="planMonth"><header><button data-cal-move="-1" aria-label="Mois précédent">‹</button><strong>${E(month.toLocaleDateString('fr-FR',{month:'long',year:'numeric'}))}</strong><button data-cal-move="1" aria-label="Mois suivant">›</button></header><div class="calGrid">${['Lu','Ma','Me','Je','Ve','Sa','Di'].map(x=>`<small>${x}</small>`).join('')}${days}</div></div><header><h3>${periods[calendarDay]|| (calendarDay?dayLabel(calendarDay):'Échéances de '+monthLabel)} · ${displayed.length}</h3>${calendarDay?'<button class="btn secondary" data-plan-all>Revenir au mois</button>':tasks.some(t=>!t.day)?'<button class="btn secondary" data-plan-undated>Dates à fixer</button>':''}</header><div class="planRows">${displayed.map(selectRow).join('')||'Aucune échéance.'}</div></div><aside class="planDetail" aria-label="Détail de l’échéance">${detail}</aside></div>`:''}</section>`;
  const hub=Overview?.html?.({families,summary:overview,role,stats:stats(families),priorities,resumeHtml:resumeHtml(families,prefs),loading:overviewLoading,error:overviewError,search:quickSearch});
  return `<section class="homeWorkspace missionHomePage workspaceDashboard workspaceArchitecture" data-workspace-current="${E(panel)}">
   <header class="workspaceWelcome"><div><h1>Mon espace</h1><p>${consultantName?E(consultantName)+' · Suivi de vos dossiers affectés':'Votre tableau de bord pour suivre, préparer et exploiter les dossiers.'}</p></div><nav class="workspaceLocalNav" aria-label="Vues de Mon espace"><button type="button" data-workspace-panel="start" aria-current="${panel==='start'?'page':'false'}">Tableau de bord</button><button type="button" data-workspace-panel="portfolio" aria-current="${panel==='portfolio'?'page':'false'}">${consultantName?'Mes dossiers':'Portefeuille'} <span>${number(families.length)}</span></button><button type="button" data-workspace-panel="planning" aria-current="${panel==='planning'?'page':'false'}">Échéances et priorités</button><button type="button" data-workspace-panel="research" aria-current="${panel==='research'?'page':'false'}">Recherche</button>${consultantName?`<button type="button" data-workspace-panel="comparables" aria-current="${panel==='comparables'?'page':'false'}">Comparables</button>`:''}</nav></header>
   ${panel==='comparables'?`<section class="workspaceExplorer"><header class="workspaceExplorerHead"><div><h2>Dossiers comparables</h2><p>Dossiers hors de votre portefeuille · Lecture seule</p></div></header><section class="workspaceFilters"><label>Choisir un dossier<select data-comparable-choice><option value="">Sélectionner une société</option></select></label></section><div class="workspaceAgenda" data-comparable-detail aria-live="polite"></div></section>`:''}
   <section class="workspaceStart" data-workspace-pane="start"${panel==='start'?'':' hidden'} aria-label="Tableau de bord global"><div class="boussolePortfolio" aria-label="Portefeuille par procédure">${portfolioCards}</div>${compositionHtml(families,composition,compositionChoices)}${hub||`<div class="workspaceLaunchGrid"><section class="workspaceMissions" aria-labelledby="workspaceMissionTitle"><header class="workspaceSectionTitle"><span class="workspaceKicker">Commencer</span><h2 id="workspaceMissionTitle">Que souhaitez-vous préparer ?</h2></header>${primary}<section class="workspaceSupport" aria-label="Outils de vos missions"><span>En appui à vos missions</span>${support}</section></section>${resumeHtml(families,prefs)}</div>`}</section>
   <section data-workspace-pane="planning"${panel==='planning'?'':' hidden'}>${panel==='planning'?agenda:''}<section class="workspaceAgenda"><h2>À traiter en priorité · ${priorities.length}</h2><div class="planRows">${priorities.map(f=>`<button class="planRow" data-action="open-family-tab" data-id="${E(f.family_id)}" data-tab="${E(f.tab)}"><strong>${E(f.company)}</strong><span>${E(f.label)} →</span></button>`).join('')||'Aucune priorité signalée.'}</div></section></section>
   <section class="workspaceMetrics"${panel==='portfolio'?'':' hidden'} aria-label="Repères du portefeuille">${metricsHtml(stats(families),filters.view,panel==='portfolio')}</section>
   <section class="workspacePortfolio" data-workspace-pane="portfolio"${panel==='portfolio'?'':' hidden'} aria-labelledby="workspaceListTitle"><section class="workspaceExplorer"><header class="workspaceExplorerHead"><div><span class="workspaceKicker">Retrouver et avancer</span><h2 id="workspaceListTitle">${filters.process?'Dossiers · '+E(filters.process==='none'?'Sans procédure identifiée':filters.process):'Le portefeuille'}</h2><p>Une fiche par dossier, tous ses exercices et ses procédures.</p></div><div class="workspaceExplorerActions"><button type="button" class="workspaceTextBtn" data-workspace-legacy>Vue complète</button><button type="button" class="btn secondary small workspaceExport" data-workspace-export title="Exporter tous les dossiers filtrés, toutes pages comprises">${icon('export')}Exporter</button></div></header><nav class="formActions" aria-label="Procédures du portefeuille">${[['','Tout'],['CF','CF'],['DIC','DIC'],['RPC','RPC']].map(([key,label])=>`<button type="button" class="btn ${filters.process===key?'':'secondary'}" aria-pressed="${filters.process===key}" data-workspace-process="${key}">${label}</button>`).join('')}</nav><div class="workspaceFilters"><label class="workspaceSearch"><span>Rechercher un dossier</span><div>${icon('search')}<input type="search" data-workspace-filter="query" value="${E(filters.query)}" placeholder="Société, secteur, code NAF, SIE…" autocomplete="off"></div></label><details class="workspaceAdvanced" data-workspace-advanced${filtersOpen?' open':''}><summary><span>Filtres avancés</span><b>${Object.entries(filters).filter(([k,v])=>v&&!['query','view','sort'].includes(k)).length||''}</b><i aria-hidden="true">⌄</i></summary><div class="workspaceFilterGrid"><label><span>Secteur d’activité</span><select data-workspace-filter="sector"><option value="">Tous les secteurs</option><option value="missing"${filters.sector==='missing'?' selected':''}>Activité à renseigner</option>${sectors.map(x=>`<option value="${E(x.version+':'+x.division)}"${filters.sector===x.version+':'+x.division?' selected':''}>${E(x.division+' · '+x.sector+' ('+x.version+')')}</option>`).join('')}</select></label><label><span>Sous-activité / code NAF</span><select data-workspace-filter="activity"><option value="">Toutes les sous-activités</option>${activities.map(x=>`<option value="${E(x.version+':'+x.code)}"${filters.activity===x.version+':'+x.code?' selected':''}>${E(x.code+' · '+x.label+' ('+x.version+')')}</option>`).join('')}</select></label><label><span>Région</span><select data-workspace-filter="region">${options(regions,filters.region,'Toutes les régions')}</select></label><label><span>Exercice</span><select data-workspace-filter="year">${options(allYears,filters.year,'Tous les exercices')}</select></label><label><span>Procédure</span><select data-workspace-filter="process"><option value="">Toutes les procédures</option><option value="none"${filters.process==='none'?' selected':''}>Sans procédure identifiée</option>${Object.entries(laneNames).map(([key,label])=>`<option value="${key}"${filters.process===key?' selected':''}>${E(label)}</option>`).join('')}</select></label><label><span>Trier par</span><select data-workspace-filter="sort"><option value="priority"${filters.sort==='priority'?' selected':''}>Priorité</option><option value="company"${filters.sort==='company'?' selected':''}>Société · A à Z</option></select></label></div></details></div><div class="workspaceActiveFilters"${active?'':' hidden'}>${active}</div><div data-workspace-list>${listHtml(families,filters,prefs,page)}</div></section><details class="workspaceSummary"><summary><span>Synthèse du portefeuille</span><small>Parcours et couverture documentaire</small><i aria-hidden="true">⌄</i></summary><div class="workspaceInsights">${overviewHtml(families)}${['manager','admin'].includes(role)?'<div class="workspaceAdmin"><b>Contrôle et validation</b><button type="button" class="workspaceTextBtn" data-workspace-nav="import">Accéder à la dataroom →</button></div>':''}</div></details><section class="section workspaceControlTools" data-workspace-control-tools aria-labelledby="workspaceControlToolsTitle">${procedureToolsHtml(filters.process)}</section></section>
   <section data-workspace-pane="research"${panel==='research'?'':' hidden'} aria-label="Recherche et apprentissages"><header class="workspaceResearchIntro"><h2>Rechercher un acteur, une question ou un enseignement</h2><p>Retrouvez les dossiers du périmètre, les pièces et les points utiles à préparer.</p><div data-dashboard-topics>${topicLinks(overview)}</div></header><div data-workspace-research-host></div></section>
  </section>`;
 }
 const api={dashboardTarget,familyOrderForPanel,lanes,years,stats,isPriority,hasProof,normalizePrefs,storageKey,readPrefs,writePrefs,selectFamilies,nextAction,exportCsv,homeHtml,resumeFamilies};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.WorkspaceDashboard=api;
 if(!root.document||!root.IPBox)return;
 const doc=root.document,st=()=>typeof state!=='undefined'?state:root.state,contexts=new Map();
 const storage=()=>{try{return root.localStorage}catch{return null}};
 function current(){const actor=API.profile().id||'consultant';if(!contexts.has(actor))contexts.set(actor,{actor,prefs:readPrefs(storage(),actor),filters:defaultFilters(),page:1,panel:'start',filtersOpen:false,detailed:false});const c=contexts.get(actor);if(c.role!==API.profile().role){c.role=API.profile().role;c.overview=null;c.overviewLoading=false;c.overviewError=''}return c}
 api.selection=()=>{const c=current();if(c.panel==='research'&&root.WorkspaceResearch?.selection)return root.WorkspaceResearch.selection();const f=c.panel==='portfolio'?c.filters:defaultFilters();return {filters:{region:f.region,year:f.year,procedure:f.process,sector:f.sector,activity:f.activity,q:f.query,queue:f.view},family_ids:selectFamilies(st().worklist||[],f,c.prefs).map(x=>x.family_id)}};
 api.panel=()=>current().panel;
 api.openPortfolio=async()=>{current().detailed=false;return root.route('cases')};
 function persist(c){if(!writePrefs(storage(),c.actor,c.prefs))root.toast?.('Préférences conservées pendant cette session ; le stockage du navigateur est indisponible.')}
 function rememberVisit(id,active){const c=current();c.prefs=normalizePrefs({...c.prefs,recent:[{id,tab:tab(active),at:Date.now()},...c.prefs.recent]});persist(c)}
 function syncSort(c){
  const select=doc.querySelector('[data-workspace-filter="sort"]');if(!select)return;
  select.querySelector('option[value="recent"]')?.remove();
  select.disabled=c.filters.view==='recent';
  if(select.disabled){const option=doc.createElement('option');option.value='recent';option.textContent='Consultations récentes';select.append(option);select.value='recent'}
  else select.value=c.filters.sort;
 }
 function render(full=false){
  if(!['home','cases','research'].includes(st().view)||current().detailed)return;
  const c=current(),families=st().worklist||[],host=doc.querySelector('#content');
  if(full||c.panel==='start'||!host.querySelector('.workspaceDashboard')){host.innerHTML=homeHtml({families,role:API.profile().role,consultantName:st().scoped&&API.profile().role==='consultant'?API.profile().name:'',...c});syncSort(c);return}
  host.querySelector('[data-workspace-list]').innerHTML=listHtml(families,c.filters,c.prefs,c.page);
  syncSort(c);
  host.querySelectorAll('nav[aria-label="Procédures du portefeuille"] button').forEach(button=>{
   const active=button.dataset.workspaceProcess===c.filters.process;
   button.setAttribute('aria-pressed',String(active));button.classList.toggle('secondary',!active);
  });
  const title=host.querySelector('#workspaceListTitle');if(title)title.textContent=c.filters.process?'Dossiers · '+(c.filters.process==='none'?'Sans procédure identifiée':c.filters.process):'Le portefeuille';
  const tools=host.querySelector('[data-workspace-control-tools]');
  if(tools.dataset.process!==c.filters.process){tools.innerHTML=procedureToolsHtml(c.filters.process);tools.dataset.process=c.filters.process;}
  const chips=host.querySelector('.workspaceActiveFilters');chips.innerHTML=activeFiltersHtml(c.filters);chips.hidden=!chips.innerHTML;
  host.querySelector('[data-workspace-advanced] summary b').textContent=Object.entries(c.filters).filter(([k,v])=>v&&!['query','view','sort'].includes(k)).length||'';
  host.querySelectorAll('.workspaceMetrics [data-workspace-queue]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.workspaceQueue===c.filters.view)));
 }

 async function openDashboardDestination(name,search=null){
  if(['control','dic','rpc'].includes(name)){
   return openDashboardDestination({control:'declare-control',dic:'declare-dic',rpc:'prepare-rpc'}[name]);
  }
  const target=dashboardTarget(({ 'declare-control':'control', 'declare-dic':'dic', 'prepare-rpc':'rpc' })[name]||name,API.profile().role);if(!target)return;
  if(target.followups){await root.SIEGateControlFollowups?.open();return}
  if(target.assistant){doc.querySelector('.digibotLauncher[data-assistant-open]')?.click();return}
  if(target.lens){st().biLens=target.lens;st().biFilters=Object.fromEntries(Object.keys(st().biFilters||{}).map(k=>[k,'']))}
  if(target.view==='import')st().importContext=null;
  current().detailed=false;
  if(['declare-control','declare-dic','prepare-rpc'].includes(name)){
   root.loading('Ouverture de l’outil…');
   root.scrollTo({top:0,behavior:'instant'});
  }
  await root.route(target.view);
  const procedure={'declare-control':'CF','declare-dic':'DIC','prepare-rpc':'RPC'}[name];
  if(procedure){
   const form=target.view==='control'?'#missionIntakeForm':'#missionRPCForm';
   const select=doc.querySelector(form+' select[name="procedure"]');
   if(select && !select.disabled && select.value!==procedure){
    select.value=procedure;select.dispatchEvent(new Event('change',{bubbles:true}));
   }
  }
  if(procedure)root.scrollTo({top:0,behavior:'instant'});
  if(target.view==='research'){
   root.WorkspaceResearch?.mount();
   if(search)root.WorkspaceResearch?.search({axis:search.axis,value:search.value,year:'',procedure:'',naf_code:''});
   else root.WorkspaceResearch?.focus(name==='lessons'?'question':null);
  }
 }
 api.openDashboard=openDashboardDestination;
 function rememberQuickSearch(target){
  const form=target.closest?.('[data-dashboard-search]');if(!form)return false;
  current().quickSearch={axis:form.elements.axis.value,value:form.elements.value.value};return true;
 }
 function focusList(){doc.querySelector('.workspaceExplorer')?.scrollIntoView({block:'start',behavior:root.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})}
 let renderRequest=0;
 async function loadWorkspace(panel){
  const n=++renderRequest,actor=API.profile().id,view=st().view,c=current();c.panel=panel;c.detailed=false;
  const results=await Promise.allSettled([API.call('/api/worklist',{cacheTtl:15000}),root.SIEGateReferences.catalogue('NAFRev2'),root.SIEGateReferences.catalogue('NAF2025')]);
  if(results[0].status==='rejected')throw results[0].reason;
  let families=results[0].value;c.catalogues=results.slice(1).filter(x=>x.status==='fulfilled').map(x=>x.value);
  if(n!==renderRequest||st().view!==view||API.profile().id!==actor)return;
  if(families.some(f=>!f.admissions||!Number.isFinite(f.cf_tracked_eur))){
   try{
    const detail=await API.call('/api/finance/detail?metric=tracked',{cacheTtl:15000});
    const byFamily=new Map(families.map(f=>[f.family_id,{...f,admissions:{},cf_tracked_eur:0,cf_redressed_eur:0}]));
    for(const line of detail.lines){
     const f=byFamily.get(line.family_id);
     if(!f)continue;
     const type=String(line.procedure_type).toLowerCase();
     if(['cf','controle_fiscal'].includes(type)){
      f.cf_tracked_eur+=line.canonical_total;
      f.cf_redressed_eur+=line.is_gain_redressed||0;
     }
     const lane={dic:'DIC',demande_information:'DIC',rpc:'RPC',reclamation_contentieuse:'RPC'}[type];
     if(lane){
      const metric=f.admissions[lane]??={tracked:0,admitted:0};
      metric.tracked+=line.canonical_total;
      metric.admitted+=Math.max(line.is_gain_accepted||0,line.is_gain_refunded||0);
     }
    }
    families=[...byFamily.values()].map(f=>({...f,cf_redressed:f.cf_redressed_eur>0}));
   }catch{ /* The outcome breakdown remains available without the financial detail. */ }
   if(n!==renderRequest||st().view!==view||API.profile().id!==actor)return;
  }
  st().worklist=families;
  const role=API.profile().role;c.overviewLoading=true;c.overviewError='';
  render(true);
  void API.call('/api/workspace/overview',{cacheTtl:15000,timeout:20000}).then(data=>{
   if(n!==renderRequest||st().view!==view||API.profile().id!==actor||API.profile().role!==role)return;
   c.overview=data;c.overviewLoading=false;c.overviewError=data.errors?'Certains indicateurs sont indisponibles.':'';
   if(c.panel==='start')render(true);
   else{const topics=doc.querySelector('[data-dashboard-topics]');if(topics)topics.innerHTML=topicLinks(c.overview)}
  }).catch(()=>{
   if(n!==renderRequest||st().view!==view||API.profile().id!==actor||API.profile().role!==role)return;
   c.overviewLoading=false;c.overviewError='La synthèse est indisponible.';if(c.panel==='start')render(true);
  });
 }
 root.IPBox.extend('renderNational',async()=>loadWorkspace(st().view==='research'?'research':'start'),{id:'workspace_dashboard',mode:'replace'});
 root.IPBox.extend('renderCases',async function(next,...args){
  if(!current().detailed)return loadWorkspace('portfolio');
  const result=await next(...args);
  if(st().view==='cases'&&current().detailed)doc.querySelector('#content .pageHead')?.insertAdjacentHTML('beforebegin','<div class="workspaceLegacyReturn"><button type="button" class="btn secondary small" data-workspace-canonical>← Revenir au portefeuille</button><span>Vue complète · tris, regroupements et contrôles détaillés</span></div>');
  return result;
 },{id:'workspace_dashboard_cases',mode:'around'});
 root.IPBox.extend('openFamily',async function(next,id,...args){
  const fromHome=['home','cases','research'].includes(st().view)&&!current().detailed,c=current(),order=fromHome?familyOrderForPanel(st().worklist||[],c.filters,c.prefs,c.panel,root.WorkspaceResearch?.selection?.().family_ids,id):null;
  const pending=next(id,...args);
  if(fromHome&&st().view==='family'&&st().currentFamily===id&&order.includes(id))st().familyOrder=order;
  return await pending;
 },{id:'workspace_dashboard',mode:'around'});
 root.IPBox.extend('renderFamilyModal',function(next,f,...args){
  const result=next(f,...args);
  if(st().view==='family'&&st().currentFamily===f.id&&doc.querySelector('.moduleWorkspace')){
   const active=doc.querySelector('.consultantTabs [data-tab].active')?.dataset.tab||args[0];
   rememberVisit(f.id,active);
  }
  return result;
 },{id:'workspace_dashboard',mode:'around'});
 doc.addEventListener('input',event=>{
  if(rememberQuickSearch(event.target))return;
  if(!event.target.matches('[data-workspace-filter="query"]'))return;
  const c=current();c.filters.query=event.target.value;c.page=1;render();
 });
 doc.addEventListener('change',event=>{
  if(rememberQuickSearch(event.target))return;
  if(!event.target.matches('select[data-workspace-filter]'))return;
  const c=current();c.filters[event.target.dataset.workspaceFilter]=event.target.value;if(event.target.dataset.workspaceFilter==='sector'){c.filters.activity='';c.page=1;render(true);return}c.page=1;render();
 });
 doc.addEventListener('change',async event=>{
  const select=event.target.closest('[data-comparable-choice]');if(!select)return;
  const detail=doc.querySelector('[data-comparable-detail]'),id=select.value;
  detail.textContent=id?'Chargement du dossier…':'';
  if(!id)return;
  try{
   const data=await API.call('/api/families/'+encodeURIComponent(id)+'/editor');
   if(!select.isConnected||select.value!==id)return;
   const events=data.events||[];
   detail.innerHTML=`<h3>${E(data.family.company_display)}</h3><p>${(data.years||[]).map(y=>E(y.fiscal_year)).join(' · ')}</p>${events.length?`<details><summary>Chronologie (${events.length})</summary><ol>${events.map(e=>`<li>${[e.event_date,e.event_type,e.summary].filter(Boolean).map(E).join(' · ')}</li>`).join('')}</ol></details>`:''}${(data.notes||[]).map(n=>`<p>${E(n.text)}</p>`).join('')}`;
  }catch(error){if(select.value===id)detail.textContent=error.message}
 });
 doc.addEventListener('toggle',event=>{if(event.target.matches?.('[data-workspace-advanced]'))current().filtersOpen=event.target.open},true);
 doc.addEventListener('submit',event=>{
  if(!event.target.matches('[data-dashboard-search]'))return;event.preventDefault();rememberQuickSearch(event.target.elements.value);
  const search=current().quickSearch;if(!search.value.trim())return;
  void openDashboardDestination('research',search).catch(e=>root.toast(e.message));
 });
 doc.addEventListener('change',event=>{
  if(event.target.matches('[data-plan-owner]')){current().plannerOwner=event.target.value;render(true);doc.querySelector('[data-plan-owner]')?.focus()}
 });
 doc.addEventListener('click',event=>{
  if(event.target.closest('[data-workspace-canonical]')){void api.openPortfolio().catch(e=>root.toast(e.message));return}
  if(event.target.closest('[data-action="family-tab"]')&&st().view==='family'){
   const id=st().currentFamily;queueMicrotask(()=>{if(st().view==='family'&&st().currentFamily===id)rememberVisit(id,doc.querySelector('.consultantTabs [data-tab].active')?.dataset.tab)});
  }
  const host=event.target.closest('.workspaceDashboard');if(!host)return;
  const c=current();
  const review=event.target.closest('[data-review-lane]');
  if(review){
   const lane=review.dataset.reviewLane,f=st().worklist.find(x=>x.family_id===review.dataset.family);
   const dialog=doc.createElement('dialog');dialog.className='calDialog procedureReview';dialog.dataset.themePreserve='';
   const routeYears=k=>['RH1','RH2'].includes(k)?(f.appeal_years?.[k]||[]):yearsFor(f,k);
   const routes=lanes(f).flatMap(k=>k==='CF'?['CF','RH1','RH2']:[k]).filter(k=>routeYears(k).length);
   const labels={...laneNames,RH1:'Premier recours hiérarchique (RH1)',RH2:'Second recours hiérarchique (RH2)'};
   const outcomeNames={en_cours:'En cours',favorable:'Favorable',defavorable:'Défavorable',favorable_partiel:'Partiellement favorable'};
   const history=routes.flatMap(k=>routeYears(k).map(y=>{
    const reviewed=f.procedure_reviews?.[k]?.[y];
    const annual=f.year_states?.[y]?.by_procedure?.[annualProcedure[k]];
    const result=reviewed?.outcome||(annual?.terminal?annual.outcome:null);
    return outcomeNames[result]?`<li>${E(y)} · ${E(labels[k])} · ${outcomeNames[result]}${reviewed?' (qualifié)':' (source)'}</li>`:'';
   })).filter(Boolean);
   dialog.innerHTML=`<form><header><small>${E(f.company)}</small><h2>Qualifier une décision</h2></header><div class="reviewScope"><label>Parcours<select name="lane">${routes.map(k=>`<option value="${k}"${k===lane?' selected':''}>${E(labels[k])}</option>`).join('')}</select></label><label>Exercice<select name="year">${yearsFor(f,lane).map(y=>`<option>${E(y)}</option>`).join('')}</select></label></div><label>Issue de ce parcours<select name="outcome" required><option value="">Choisir une issue</option><option value="en_cours">En cours</option><option value="favorable">Décision favorable</option><option value="defavorable">Décision défavorable</option><option value="favorable_partiel">Décision partiellement favorable</option></select></label><label>Justification ou référence de la pièce<textarea placeholder="Ex. Décision du 18 mars, page 2" name="note" rows="3" maxlength="2000" required></textarea></label>${history.length?`<details><summary>Décisions par exercice et parcours (${history.length})</summary><ul>${history.join('')}</ul></details>`:''}<p role="alert"></p><footer><button class="btn secondary" type="button">Annuler</button><button class="btn primary">Enregistrer la décision</button></footer></form>`;
   doc.body.append(dialog);dialog.showModal();dialog.onclose=()=>dialog.remove();
   const form=dialog.querySelector('form'),fields=form.elements;
   const fill=()=>{const r=f.procedure_reviews?.[fields.lane.value]?.[fields.year.value];fields.outcome.value=r?.outcome||'';fields.note.value=r?.note||''};fields.year.onchange=fill;
   fields.lane.onchange=()=>{const selected=fields.year.value,route=fields.lane.value;
    fields.year.replaceChildren(...routeYears(route).map(y=>new Option(y,y,false,String(y)===selected)));fill()};
   fill();
   form.querySelector('[type=button]').onclick=()=>dialog.close();
   form.onsubmit=async e=>{e.preventDefault();const btn=form.querySelector('.primary');btn.disabled=true;
    try{await API.json('POST','/api/workspace/procedure-review',{family_id:f.family_id,lane:fields.lane.value,year:fields.year.value,outcome:fields.outcome.value,note:fields.note.value});dialog.close();await loadWorkspace(c.panel)}
    catch(err){form.querySelector('[role=alert]').textContent=err.message}finally{btn.disabled=false}
   };return;
  }
  const period=event.target.closest('[data-plan-period]'),jump=event.target.closest('[data-plan-jump]');
  if(period||jump||event.target.closest('[data-plan-today]')){
   if(period)c.calendarDay=c.calendarDay===period.dataset.planPeriod?'':period.dataset.planPeriod;
   else if(jump){
    const d=new Date(jump.dataset.planJump+'T12:00:00'),now=new Date();
    c.calendarOffset=(d.getFullYear()-now.getFullYear())*12+d.getMonth()-now.getMonth();
    c.calendarDay=jump.dataset.planJump;c.plannerFamily=jump.dataset.family;c.plannerKey=jump.dataset.key;
   }else{c.calendarOffset=0;c.calendarDay=''}
   render(true);return;
  }
  const toggle=event.target.closest('[data-plan-toggle]'),selection=event.target.closest('[data-plan-select]');
  if(toggle||selection||event.target.closest('[data-plan-all],[data-plan-undated]')){
   if(toggle)c.plannerOpen=!c.plannerOpen;
   else if(selection){c.plannerKey=selection.dataset.planSelect;c.plannerFamily=selection.dataset.family}
   else c.calendarDay=event.target.closest('[data-plan-undated]')?'undated':'';
   const scroll=doc.querySelector('.planRows')?.scrollTop||0;render(true);
   if(selection){const list=doc.querySelector('.planRows');list.scrollTop=scroll;list.querySelector('[aria-pressed=true]')?.focus({preventScroll:true})}
   return;
  }
  const move=event.target.closest('[data-cal-move]'),day=event.target.closest('[data-cal-day]');
  if(move||day){
   if(move){c.calendarOffset=(c.calendarOffset||0)+Number(move.dataset.calMove);c.calendarDay=''}
   else c.calendarDay=c.calendarDay===day.dataset.calDay?'':day.dataset.calDay;
   render(true);return;
  }
  const edit=event.target.closest('[data-cal-edit],[data-cal-new]');
  if(edit){
   const families=st().worklist||[],fid=edit.dataset.family;
   const task=families.find(f=>f.family_id===fid)?.deliverables?.find(t=>t.key===edit.dataset.calEdit)||{};
   const dialog=doc.createElement('dialog');dialog.className='calDialog';
   dialog.innerHTML=`<form><h2>${fid?'Modifier l’échéance':'Ajouter une échéance'}</h2><label>Dossier<select name="family" ${fid?'disabled':''} required><option value="">Choisir un dossier</option>${families.map(f=>`<option value="${E(f.family_id)}" ${f.family_id===fid?'selected':''}>${E(f.company)}</option>`).join('')}</select></label><label>Livrable attendu<input name="task" maxlength="500" value="${E(task.task||'')}" required></label><div class="reviewScope"><label>Date d’échéance<input type="date" name="due" value="${E((task.date||c.calendarDay||'').replace(/^(\d{2})\/(\d{2})\/(\d{4})$/,'$3-$2-$1'))}"></label><label>Responsable<select name="owner"><option>Consultant</option><option ${task.owner==='ONE LAW'?'selected':''}>ONE LAW</option></select></label></div><label><input type="checkbox" name="done" ${task.done?'checked':''}> Livrable terminé</label><p role="alert"></p><footer><button type="button">Annuler</button><button class="btn primary">Enregistrer</button></footer></form>`;
   doc.body.append(dialog);dialog.showModal();dialog.onclose=()=>dialog.remove();
   dialog.querySelector('button[type=button]').onclick=()=>dialog.close();
   const form=dialog.querySelector('form'),key=task.key||'manual:'+crypto.randomUUID();
   form.onsubmit=async e=>{
    e.preventDefault();const fields=form.elements,save=form.querySelector('.primary');save.disabled=true;
    try{
     const update={family_id:fields.family.value,key,version:task.version||0,task:fields.task.value.trim(),date:fields.due.value,owner:fields.owner.value,done:fields.done.checked};
     const saved=await API.json('POST','/api/workspace/calendar',update);
     const family=(st().worklist||[]).find(f=>f.family_id===update.family_id);
     if(family){
      const items=family.deliverables||[],record={...task,...update,version:saved.version};
      family.deliverables=items.some(t=>t.key===key)?items.map(t=>t.key===key?record:t):[...items,record];
      c.plannerKey=key;c.plannerFamily=update.family_id;
     }
     if(fields.due.value){const d=new Date(fields.due.value+'T12:00:00'),now=new Date();c.calendarOffset=(d.getFullYear()-now.getFullYear())*12+d.getMonth()-now.getMonth();c.calendarDay=fields.due.value}
     if(c.plannerOwner&&c.plannerOwner!==update.owner)c.plannerOwner=update.owner;
     if(!fields.due.value)c.calendarDay='undated';
     dialog.close();render(true);
    }catch(err){form.querySelector('[role=alert]').textContent=err.message}finally{save.disabled=false}
   };return;
  }
  const destination=event.target.closest('[data-dashboard-nav]');if(destination){void openDashboardDestination(destination.dataset.dashboardNav).catch(e=>root.toast(e.message));return}
  const topic=event.target.closest('[data-dashboard-theme]');if(topic){void openDashboardDestination('lessons',{axis:'question',value:topic.dataset.dashboardTheme}).catch(e=>root.toast(e.message));return}
  const panel=event.target.closest('[data-workspace-panel]');if(panel){c.detailed=false;if(panel.dataset.workspacePanel==='comparables'){
    c.panel='comparables';render(true);
    const select=doc.querySelector('[data-comparable-choice]');
    const detail=doc.querySelector('[data-comparable-detail]');
    API.call('/api/consultant/comparables').then(items=>{
     for(const item of items)select.add(new Option(item.company_display,item.id));
     if(!items.length)detail.textContent='Aucun dossier comparable.';
    }).catch(error=>{detail.textContent=error.message});return
   }if(panel.dataset.workspacePanel==='planning'){c.panel='planning';c.plannerOpen=true;render(true);return}const target={portfolio:'cases',research:'research',start:'home'}[panel.dataset.workspacePanel]||'home';void root.route(target).catch(e=>root.toast(e.message));return}
  if(event.target.closest('[data-workspace-legacy]')){c.detailed=true;void root.route('cases').catch(e=>root.toast(e.message));return}
  const clear=event.target.closest('[data-workspace-clear]');if(clear){c.filters[clear.dataset.workspaceClear]='';if(clear.dataset.workspaceClear==='sector')c.filters.activity='';c.page=1;render(true);doc.querySelector('[data-workspace-filter="query"]')?.focus({preventScroll:true});void root.SIEGateNavigation?.refresh();return}
  const favorite=event.target.closest('[data-workspace-favorite]');
  if(favorite){const id=favorite.dataset.workspaceFavorite;c.prefs.favorites=c.prefs.favorites.includes(id)?c.prefs.favorites.filter(x=>x!==id):[...c.prefs.favorites,id];persist(c);const label=favorite.getAttribute('aria-label');render();(doc.querySelector(`[data-workspace-favorite="${CSS.escape(id)}"]`)||doc.querySelector('.workspaceQueues [data-workspace-queue="favorites"]'))?.focus({preventScroll:true});root.toast?.(label.startsWith('Retirer')?'Dossier retiré des favoris':'Dossier ajouté aux favoris');return}
  const queue=event.target.closest('[data-workspace-queue]');
  if(queue){const global=!queue.closest('.workspaceQueues');c.filters=global?{...defaultFilters(),view:queue.dataset.workspaceQueue}:{...c.filters,view:queue.dataset.workspaceQueue};c.page=1;if(c.panel==='start'){void api.openPortfolio().then(focusList);return}render(global);if(global)focusList();else doc.querySelector(`.workspaceQueues [data-workspace-queue="${CSS.escape(c.filters.view)}"]`)?.focus({preventScroll:true});return}
  const process=event.target.closest('[data-workspace-process]');
  const facet=event.target.closest('[data-branch-axis],[data-branch-pick],[data-branch-back]');
  if(facet){
   const branch=facet.closest('[data-branch]').dataset.branch;
   const id=c.composition+'|'+branch;
   c.compositionChoices??={};
   const selection=c.compositionChoices[id]??={filters:[]};
   if(facet.hasAttribute('data-branch-back'))selection.filters.splice(Number(facet.dataset.branchBack));
   else if(facet.hasAttribute('data-branch-axis'))selection.axis=facet.dataset.branchAxis;
   else selection.filters.push({axis:facet.dataset.axis,value:facet.dataset.branchPick});
   render(true);
   doc.querySelector(`[data-branch="${branch}"] [aria-pressed=true],[data-branch="${branch}"] .compositionLeaf`)?.focus({preventScroll:true});
   return;
  }
  if(event.target.closest('[data-close-composition]')||process?.matches('.boussolePortfolioCard')){
   const previous=c.composition,key=process?.dataset.workspaceProcess;
   c.composition=key&&key!==previous?key:'';
   render(true);
   const target=c.composition?doc.querySelector('.compositionMap h2'):doc.querySelector(`.boussolePortfolioCard[data-workspace-process="${previous}"]`);
   if(target){target.tabIndex=c.composition?-1:0;target.focus({preventScroll:true});target.scrollIntoView({block:'nearest'})}
   return;
  }
  if(process){c.filters={...defaultFilters(),process:process.dataset.workspaceProcess};c.page=1;if(c.panel==='start'){void api.openPortfolio().then(()=>root.scrollTo({top:0,behavior:'instant'}));return}render(true);focusList();return}
  if(event.target.closest('[data-workspace-reset]')){c.filters=defaultFilters();c.page=1;render(true);doc.querySelector('[data-workspace-filter="query"]')?.focus({preventScroll:true});return}
  const page=event.target.closest('[data-workspace-page]');if(page){c.page=Number(page.dataset.workspacePage)||1;render();const first=doc.querySelector('.workspaceRows .workspaceCompany');first?.focus({preventScroll:true});first?.scrollIntoView({block:'center',behavior:'instant'});return}
  if(event.target.closest('[data-workspace-export]')){
   const selected=selectFamilies(st().worklist||[],c.filters,c.prefs),url=URL.createObjectURL(new Blob([exportCsv(selected,c.filters)],{type:'text/csv;charset=utf-8'}));
   const link=doc.createElement('a');link.href=url;link.download='portefeuille-'+new Date().toISOString().slice(0,10)+'.csv';doc.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
   root.toast?.(`${selected.length} dossier(s) exporté(s)`);
  }
 });
 root.addEventListener('storage',event=>{if(event.key===storageKey(API.profile().id)){const c=current();c.prefs=readPrefs(storage(),c.actor);render()}});
})(typeof window!=='undefined'?window:globalThis);
