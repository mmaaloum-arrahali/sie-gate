/* Pure home renderer. Navigation and data loading belong to the workspace host. */
(function(root){
 'use strict';
 const escapeHtml=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const known=v=>typeof v==='number'&&Number.isFinite(v);
 const formatCount=v=>known(v)?new Intl.NumberFormat('fr-FR').format(v):'Indisponible';
 const formatMoney=v=>known(v)?new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR',maximumFractionDigits:0}).format(v):'Indisponible';
 const paths={portfolio:'M3 7h18v14H3z M3 7V4h7l2 3 M8 12h8 M8 16h5',finance:'M4 20V10 M10 20V4 M16 20v-8 M22 20H2',cartography:'m3 5 6-2 6 2 6-2v16l-6 2-6-2-6 2z M9 3v16 M15 5v16',sectors:'M4 20V9l6 3V5l10 5v10z M7 16h1 M12 16h1 M17 16h1',dataroom:'M6 3h9l4 4v14H6z M14 3v5h5 M9 12h7 M9 16h7',control:'M12 3 3 7v6c0 5 9 9 9 9s9-4 9-9V7z m-5 9 3 3 6-6',rpc:'M4 3h16v14H9l-5 4z M8 8h8 M8 12h5',research:'M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14 M15 15l6 6',lessons:'M3 4c4-1 7 0 9 2 2-2 5-3 9-2v15c-4-1-7 0-9 2-2-2-5-3-9-2z M12 6v15',digibot:'M5 7h14v13H5z M12 3v4 M2 11v5 M22 11v5 M8 12h1 M15 12h1 M9 16h6',guide:'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20 M9 8a3 3 0 1 1 4 3c-1 1-1 2-1 3 M12 17h.01',quality:'M4 4h16v17H4z M9 2h6v4H9z M8 11l2 2 5-5 M8 17h8'};
 function icon(key){return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[key]||paths.portfolio}"/></svg>`;}
 function nav(key,label,cls=''){return `<button type="button" class="${cls}" data-dashboard-nav="${key}">${label}</button>`;}
 function moduleCards(role,pendingMotifs=0){
  const privileged=role==='manager'||role==='admin';
  const cards=[
    ['control','Contrôle fiscal','Engager un contrôle, suivre les étapes et les pièces.','teal'],
    ['dic','DIC','Préparer une demande d’information ou répondre.','blue'],
    ['rpc','RPC / réclamation','Préparer une réclamation et ses justificatifs.','purple'],
    ['dataroom','Dataroom documentaire',pendingMotifs>0?`Importer et vérifier les pièces · ${pendingMotifs} motif(s) à qualifier.`:'Importer, affecter et vérifier les pièces et leurs motifs.','blue'],
    ['portfolio','Portefeuille','Retrouver, filtrer et suivre vos dossiers.','blue'],
    ['sectors','Secteurs d’activité','Comparer les secteurs et leurs activités.','purple'],
    ['sie','Trouver un SIE','Retrouver le service adapté à une adresse.','blue'],
    ['digibot','DigiBot','Poser une question avec les sources du dossier.','purple']
  ];
  if(privileged)cards.push(['quality','Qualité des données','Examiner les anomalies et valider les pièces.','amber']);
  return cards.map(([key,title,description,color])=>`<article class="overviewModule ${color}"><span class="overviewIcon">${icon(key)}</span><div>${nav(key,escapeHtml(title),'overviewModuleTitle')}<p>${escapeHtml(description)}</p>${key==='research'?nav('sie','Annuaire SIE','overviewSubLink'):key==='control'?nav('followups','RPC / DIC suivies d’un contrôle','overviewSubLink'):key==='quality'?nav('validation','Valider les pièces','overviewSubLink'):''}</div><span class="overviewArrow" aria-hidden="true">↗</span></article>`).join('');
 }
 function html({families,summary,role='consultant',stats,priorities=[],resumeHtml='',loading=false,error=false,search={}}={}){
  const axis=['all','sie','inspector','direction','company','question'].includes(search?.axis)?search.axis:'all';
  const E=escapeHtml,p=summary?.portfolio,f=summary?.finance,d=summary?.documents,l=summary?.learning;
  const unavailable=loading?'Chargement…':'Indisponible';
  const count=v=>known(v)?formatCount(v):unavailable;
  const portfolioValue=key=>stats&&Object.hasOwn(stats,key)?stats[key]:p?.[key==='total'?'families':key];
  const total=portfolioValue('total');
  const financialNote=f?`${count(f.known_families)} dossiers avec montant · ${count(f.unknown_families)} dossiers sans montant`:'Montants à consulter dans les décisions annuelles';
  const pendingMotifs=known(d?.pending_motifs)?d.pending_motifs:0;
  const metrics=[
   ['portfolio','Dossiers',count(total),`${count(portfolioValue('active'))} en cours · ${count(portfolioValue('priority'))} prioritaires`,'blue'],
   ['finance','Enjeux suivis',known(f?.tracked)&&!(f.known_families===0&&f.unknown_families>0)?formatMoney(f.tracked):unavailable,financialNote,'amber'],
   ['dataroom','Pièces',count(d?.total),`${count(d?.indexed)} indexées · ${count(d?.needs_review)} à vérifier${pendingMotifs?` · ${count(pendingMotifs)} motif(s) à qualifier`:''}`,'teal'],
   ['lessons','Lectures documentaires',count(l?.readings),`${count(d?.analyzed)} analyses structurées · ${count(l?.documents)} documents sourcés`,'purple']
  ];
  const safePriorities=(Array.isArray(priorities)?priorities:[]).filter(x=>x&&x.family_id).slice(0,3);
  const topics=(Array.isArray(l?.topics)?l.topics:[]).filter(x=>x&&x.label).slice(0,4);
  const allowedTabs=['overview','case','decisions','documents','analysis','quality'];
  return `<div class="workspaceHub" aria-label="Tableau de bord global">
   ${error?'<p class="overviewNotice" role="status">Indisponible : la synthèse n’a pas pu être chargée. Vos outils restent accessibles.</p>':loading?'<p class="overviewNotice" role="status">Chargement… Actualisation de la synthèse.</p>':''}
   <section class="overviewTools overviewToolsPrimary" aria-labelledby="overviewToolsTitle"><div class="overviewSectionHead"><div><span class="overviewEyebrow">COMMENCER UNE ACTION</span><h2 id="overviewToolsTitle">Vos outils</h2></div><span>Sélectionnez une mission</span></div><div class="overviewModules">${moduleCards(role,pendingMotifs)}</div></section>
   <section class="overviewMetrics" aria-label="Synthèse">${metrics.map(([key,title,value,note,color])=>`<button type="button" class="overviewMetric ${color}" data-dashboard-nav="${key}"><span class="overviewIcon">${icon(key)}</span><span class="overviewMetricBody"><span>${title}</span><strong>${E(value)}</strong><small>${E(note)}</small></span></button>`).join('')}</section>
   <div class="overviewFocus"><section class="overviewPriorities" aria-label="Dossiers prioritaires"><h2>À traiter en priorité</h2><p class="overviewSectionNote">Actions recommandées à partir du portefeuille</p><div class="overviewPriorityList">${safePriorities.map(x=>`<button type="button" class="overviewPriority" data-action="open-family-tab" data-id="${E(x.family_id)}" data-tab="${E(allowedTabs.includes(x.tab)?x.tab:'overview')}"><span class="overviewPriorityDot" aria-hidden="true"></span><span><strong>${E(x.company||x.family_id)}</strong><small>${E(x.label||'Consulter le dossier')}</small></span><span aria-hidden="true">→</span></button>`).join('')||`<p class="overviewEmpty">${loading?'Chargement…':error?'Priorités indisponibles':'Aucune priorité signalée'}</p>`}</div></section><section class="overviewResume" aria-label="Reprendre un dossier">${resumeHtml||'<h2>Reprendre un dossier</h2><p class="overviewEmpty">Vos dernières consultations apparaîtront ici.</p>'}</section></div>
   <section class="overviewQuickSearch" aria-labelledby="overviewSearchTitle"><div><h2 id="overviewSearchTitle">Une recherche précise ?</h2><p>Retrouvez un service, un inspecteur ou un enseignement.</p></div><form data-dashboard-search><label><span>Rechercher par</span><select name="axis">${[['all','Tout'],['sie','SIE'],['inspector','Inspecteur'],['direction','Direction'],['company','Société'],['question','Question']].map(([v,label])=>`<option value="${v}"${axis===v?' selected':""}>${label}</option>`).join('')}</select></label><label class="overviewSearchValue"><span>Votre recherche</span><input name="value" value="${E(search?.value)}" type="search" placeholder="SIE, nom, société, question…" required maxlength="250"></label><button type="submit" class="overviewPrimary">Rechercher</button></form>${topics.length?`<div class="overviewThemes"><span>À explorer</span>${topics.map(t=>`<button type="button" data-dashboard-theme="${E(t.label)}">${E(t.label)} <small>${count(t.families)} dossiers · ${count(t.readings)} lectures</small></button>`).join('')}</div>`:''}</section></div>`;
 }
 const api={html,escapeHtml,formatCount,formatMoney,moduleCards};
 if(typeof module==='object'&&module.exports)module.exports=api;
 root.WorkspaceOverview=api;
})(typeof globalThis!=='undefined'?globalThis:this);
