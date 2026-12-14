/* Evidence-led research, independent of portfolio filters and parent rendering. */
(function(root){
 'use strict';
 const axes={all:'Tous les axes',sie:'SIE',inspector:'Inspecteur',direction:'Direction de contrôle',region:'Région',sector:'Secteur',activity:'Activité / NAF',company:'Société',question:'Question / thème',city:'Ville',tribunal:'Juridiction',consultant:'Consultant',group:'Groupe / société mère',outcome:'Issue'};
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const count=v=>new Intl.NumberFormat('fr-FR').format(Number(v)||0);
 const terms={CONTENTIEUX:'Contentieux',IP_BOX:'IP BOX',CF:'Contrôle fiscal',RPC:'Réclamation',TA:'Tribunal administratif',DIC:'Demande d’informations complémentaires',RESCRIT:'Rescrit',draft:'Brouillon',confirmed:'Confirmé',validated:'Validé',pending:'En attente',rejected:'Rejeté',unknown:'Non qualifié',favorable:'Favorable',partial:'Partiel',unfavorable:'Défavorable',ongoing:'En cours'};
 const display=v=>String(v??'').replace(/\b(?:CONTENTIEUX|IP_BOX|CF|RPC|TA|DIC|RESCRIT|draft|confirmed|validated|pending|rejected|unknown|favorable|partial|unfavorable|ongoing)\b/g,t=>terms[t]);
 const money=v=>v===null||v===undefined||v===''||!Number.isFinite(Number(v))?'Non renseigné':new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR',maximumFractionDigits:0}).format(Number(v));
 function financeHtml(f={},compact=false){return `<div class="wrFinance${compact?' compact':''}">${compact?'':'<h3>Enjeux du périmètre</h3><p class="wrHelp">Montants consolidés une fois par dossier, dans le périmètre et les filtres sélectionnés.</p>'}<dl>${[['tracked','Enjeux suivis'],['active','En cours'],['secured','Sécurisés'],['adverse','Défavorables']].map(([k,label])=>`<div><dt>${label}</dt><dd>${E(money(f[k]))}</dd></div>`).join('')}</dl></div>`}
 const draft=()=>({axis:'all',value:'',year:'',procedure:'',naf_code:''});
 function query(d){const q=new URLSearchParams();for(const k of Object.keys(draft()))q.set(k,k==='axis'?(Object.hasOwn(axes,d.axis)?d.axis:'all'):String(d[k]??'').trim());return q.toString()}
 function latestRequest(fetcher,accept,reject=()=>{}){let generation=0;return {invalidate(){generation++},async run(q){const n=++generation;try{const data=await fetcher(q);if(n===generation)accept(data)}catch(e){if(n===generation)reject(e)}}}}
 const familyButton=(id,label,tab='overview')=>`<button type="button" class="wrLink" data-action="open-family-tab" data-id="${E(id)}" data-tab="${tab}">${E(label)}</button>`;
 function familiesHtml(items=[]){return items.map(f=>`<article class="wrFamily">${familyButton(f.family_id,f.company||'Dossier')}<p>${E([f.sie,f.inspector,f.control_direction,f.region].filter(Boolean).join(' · ')||'Acteurs à renseigner')}</p><small>${E([...(f.years||[]),f.activity?.code,f.activity?.label].filter(Boolean).join(' · '))}</small>${['tracked','active','secured','adverse'].some(k=>f['finance_'+k]!=null)?financeHtml(Object.fromEntries(['tracked','active','secured','adverse'].map(k=>[k,f['finance_'+k]])),true):''}${f.match_reasons?.length?`<p class="wrReason">${E(display(f.match_reasons.join(' · ')))}</p>`:''}</article>`).join('')||'<p class="wrEmpty">Aucun dossier identifié dans ce périmètre.</p>'}
 function cohortHtml(c={},title){const closed=Number(c.closed)>0;const rate=closed&&c.rate!==null&&Number.isFinite(c.rate)?`${count(c.rate)} %`:'Non calculable';return `<article class="wrCohort"><h4>${E(title)}</h4>${positionsHtml(c.document_positions)}${closed?`<strong>${rate}</strong><p>Favorables parmi les dossiers clos · ${count(c.favorable)} / ${count(c.closed)}</p>`:'<p class="wrNoClosure">Aucune clôture exploitable</p>'}<dl>${[['total','Dossiers'],['partial','Partiels'],['unfavorable','Défavorables'],['ongoing','En cours'],['unknown','Non qualifiés']].map(([k,l])=>`<div><dt>${l}</dt><dd>${count(c[k])}</dd></div>`).join('')}</dl>${c.label?`<p>${E(display(c.label))}</p>`:''}${closed&&c.small_sample?'<p>Petit effectif : interpréter ce taux avec prudence.</p>':''}${c.documented_closed!=null?`<p>Clôtures documentées : ${count(c.documented_closed)}</p>`:''}<small>${E(display(c.method_note)||'Le taux porte uniquement sur les dossiers clos ; les issues partielles restent distinctes.')}</small>${c.family_ids?.length?`<details><summary>Dossiers de cette cohorte (${count(c.family_ids.length)})</summary><div class="wrCohortLinks">${c.family_ids.map(id=>familyButton(id,c.family_names?.[id]||'Dossier','decisions')).join('')}</div></details>`:''}</article>`}
 const kinds={request:'Demande de l’administration',objection:'Objection de l’administration',response:'Arguments de la société',procedural_act:'Acte de procédure',decision:'Décision administrative'};
 function lessonKind(e){return e.kind==='decision'&&(['jurisprudence_case','decision_judiciaire'].includes(e.source_quality)||String(e.document_role||'').toLowerCase().includes('jugement'))?'Décision de justice':kinds[e.kind]||'Passage documenté'}
 function sourceHtml(q){return q.document_id!=null?`<a href="/api/documents/${encodeURIComponent(q.document_id)}/file${Number(q.page)>0?'#page='+Math.floor(Number(q.page)):''}" target="_blank" rel="noopener">${E(q.filename||'Document source')}${Number(q.page)>0?' · p. '+Math.floor(Number(q.page)):''} ↗</a>`:'Source non disponible'}
 function lessonHtml(e,title){return `<article class="wrLesson"><div class="wrTags"><span>${E(lessonKind(e))}</span><span>Lecture des pièces</span>${e.procedure?`<span>${E(display(e.procedure))}</span>`:''}</div><h5>${E(e.summary||title)}</h5>${e.lesson?`<p class="wrPreparation"><b>À préparer</b> ${E(e.lesson)}</p>`:''}<p class="wrEvidenceMeta">${E([e.company,...(e.years||[]),e.inspector,e.sie,e.direction,e.document_date].filter(Boolean).join(' · '))}</p><footer>${sourceHtml(e)}${e.family_id?familyButton(e.family_id,'Ouvrir le dossier','analysis'):''}</footer>${e.quote?`<details class="wrQuote"><summary>Citation exacte</summary><blockquote>${E(e.quote)}</blockquote></details>`:''}</article>`}
 function learningHtml(l={}){const topics=l.topics||[],c=l.coverage;return `<section class="wrLearning"><h3>Ce que les pièces nous apprennent</h3><p class="wrHelp">Lecture des pièces · Les arguments de la société et les décisions administratives ou de justice sont distingués des issues finales du dossier.</p>${c?`<p class="wrCoverage">${count(c.lessons)} enseignements · ${count(c.substantive_documents)} pièces de fond sur ${count(c.reviewed_documents)} pièces examinées</p>`:''}${topics.map(t=>`<section class="wrTopic"><h4>${E(t.title)} <span>${count(t.family_count)} dossier(s)</span></h4>${(t.entries||[]).slice(0,2).map(e=>lessonHtml(e,t.title)).join('')}${(t.entries||[]).length>2?`<details class="wrMoreLessons"><summary>Autres pièces et arguments (${count(t.entries.length-2)})</summary>${t.entries.slice(2).map(e=>lessonHtml(e,t.title)).join('')}</details>`:''}</section>`).join('')||'<p class="wrEmpty">Aucun enseignement de fond identifié dans les pièces examinées.</p>'}${l.method_note?`<details class="wrLearningMethod"><summary>Périmètre de cette lecture</summary><p class="wrHelp">${E(l.method_note)}</p></details>`:''}</section>`}
 function positionsHtml(p){return p?`<p class="wrPositions">${count(p.unfavorable)} décisions défavorables documentées · ${count(p.objections)} objections · ${count(p.responses)} réponses contribuable</p><p class="wrHelp">${count(p.favorable)} décisions favorables · ${count(p.partial)} décisions partielles · ${count(p.requests)} demandes · ${count(p.documents)} pièces. Ces positions documentaires ne constituent pas des clôtures de dossier et ne permettent pas de déduire un taux de réussite.</p>`:''}
 function formalitiesHtml(items=[]){return items.length?`<details class="wrFormalities"><summary>Formalités de contrôle (${count(items.length)})</summary><p class="wrHelp">Demandes générales de contrôle, séparées des enseignements IP BOX.</p>${items.map(q=>`<article class="wrQuestion"><p>${E([q.company,q.sie,q.inspector,q.direction].filter(Boolean).join(' · '))}</p><blockquote>${E(q.passage||'Passage non disponible')}</blockquote><footer>${sourceHtml(q)}${q.family_id?familyButton(q.family_id,'Ouvrir le dossier','analysis'):''}</footer></article>`).join('')}</details>`:''}
 function resultsHtml(data={}){
  if(!String(data.scope?.value||'').trim())return '<p class="wrEmpty">Choisissez un acteur ou saisissez une question pour examiner ses dossiers et les passages documentés.</p>';
  const questions=data.questions||[],families=data.families||[];
  return `<div class="wrScope"><b>${E(display(data.scope.value))}</b><span>${count(data.scope.family_count??families.length)} dossiers · ${count(data.scope.document_count)} documents dans le périmètre${data.scope.year?' · Exercice '+E(data.scope.year):''}${data.scope.procedure?' · '+E(display(data.scope.procedure)):''}${data.scope.naf_code?' · NAF '+E(data.scope.naf_code):''}</span></div>
   ${learningHtml(data.learning)}
   ${data.scope.finance?financeHtml(data.scope.finance):''}
   ${(data.warnings||[]).map(w=>`<p class="wrWarning">${E(display(w))}</p>`).join('')}
   ${data.question_types?.length?`<section class="wrTypes"><h3>Types de questions rencontrés</h3><ul>${data.question_types.map(t=>`<li><b>${E(display(t.theme))}</b><span>${count(t.families)} dossier(s) · ${count(t.questions)} demande(s)</span></li>`).join('')}</ul></section>`:''}
   <details class="wrQuestions"><summary>Questions et demandes documentées <span>${count(questions.length)}</span></summary><p class="wrHelp">L’attribution directe et le contexte du dossier sont distingués. Ouvrez la source pour vérifier chaque passage.</p>${questions.map(q=>`<article class="wrQuestion"><div class="wrTags"><span>${q.attribution==='direct'?'Attribution directe':'Contexte du dossier'}</span><span>${q.validation==='lecture_documentaire_assistant'?'Lecture des pièces':'Validation : '+E(display(q.validation)||'Non renseignée')}</span>${q.theme?`<span>${E(display(q.theme))}</span>`:''}${q.scheme?`<span>${E(display(q.scheme))}</span>`:''}</div><blockquote>${E(q.passage||'Passage non disponible')}</blockquote><p>${E([q.company,q.sie,q.inspector,q.direction].filter(Boolean).join(' · '))}</p><footer>${q.document_id!=null?`<a href="/api/documents/${encodeURIComponent(q.document_id)}/file${Number(q.page)>0?'#page='+Math.floor(Number(q.page)):''}" target="_blank" rel="noopener">${E(q.filename||'Document source')}${Number(q.page)>0?' · p. '+Math.floor(Number(q.page)):''} ↗</a>`:'Source non disponible'}${q.family_id?familyButton(q.family_id,'Ouvrir le dossier','analysis'):''}</footer></article>`).join('')||'<p class="wrEmpty">Aucune question documentée trouvée. Les dossiers du périmètre restent consultables ci-dessous.</p>'}</details>
   ${formalitiesHtml(data.general_questions)}
   <details class="wrHistory"><summary>Historique de réussite et méthode</summary><p class="wrHelp">Deux cohortes distinctes : leurs effectifs ne s’additionnent pas. Consultez la méthode de chaque cohorte pour connaître sa composition. Les dossiers en cours ou non qualifiés n’établissent pas une réussite. Ces taux décrivent les issues observées et ne prédisent pas celle d’un nouveau dossier.</p><div class="wrCohorts">${cohortHtml(data.success?.actor,['sie','inspector','direction'].includes(data.scope.axis)?'Même acteur sélectionné':'Périmètre recherché')}${cohortHtml(data.success?.similar,'Questions et procédures comparables')}</div>${data.method_note?`<p class="wrMethod">${E(display(data.method_note))}</p>`:''}</details>
   <details class="wrDossiers" open><summary>Dossiers du périmètre (${count(families.length)})</summary><div class="wrFamilyGrid">${familiesHtml(families)}</div></details>
   <details class="wrDossiers"><summary>Dossiers présentant des similitudes (${count(data.similar_families?.length)})</summary><p class="wrHelp">Les motifs de rapprochement sont indiqués pour chaque dossier.</p><div class="wrFamilyGrid">${familiesHtml(data.similar_families)}</div></details>
`;
 }
 const api={money,display,financeHtml,query,latestRequest,resultsHtml,cohortHtml,familiesHtml};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.WorkspaceResearch=api;
 if(!root.document||!root.API)return;
 const doc=root.document,contexts=new Map();let active=null,host=null,uid=0;
 function create(actor){
  const c={actor,d:draft(),options:[],timer:null,pending:false,data:null};
  c.el=doc.createElement('section');c.el.className='workspaceResearch';const id='wrOptions'+(++uid);
  c.el.innerHTML=`<header><div><span class="workspaceKicker">Préparer avec les précédents</span><h2>Recherche par acteur ou question</h2><p>Retrouvez les questions posées, les dossiers concernés et leurs issues.</p></div></header><form class="wrForm"><label>Axe de recherche<select name="axis">${Object.entries(axes).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></label><label class="wrSearch">Acteur, activité ou question<input name="value" type="search" list="${id}" placeholder="SIE, inspecteur, direction, question…" autocomplete="off"><datalist id="${id}"></datalist></label><button type="submit" class="btn">Rechercher</button><details class="wrFilters"><summary>Affiner le périmètre</summary><div><label>Exercice<input name="year" inputmode="numeric" pattern="[0-9]{4}" placeholder="2024" maxlength="4"></label><label>Procédure<select name="procedure"><option value="">Toutes</option><option value="CF">Contrôle fiscal</option><option value="DIC">Demande d’informations complémentaires</option><option value="RPC">Réclamation</option><option value="TA">Contentieux / TA</option><option value="RESCRIT">Rescrit</option></select></label><label>Code NAF<input name="naf_code" placeholder="62.01Z"></label></div></details></form><div class="wrStatus" role="status" aria-live="polite"></div><div class="wrResults"></div>`;
  c.status=c.el.querySelector('.wrStatus');c.results=c.el.querySelector('.wrResults');
  const usable=()=>active===c&&host?.isConnected&&host.contains(c.el)&&String(root.API.profile().id||'consultant')===actor;
  c.request=latestRequest(q=>root.API.call('/api/workspace/research?'+q,{cacheTtl:0}),data=>{
   if(!usable())return;c.pending=false;c.data=data;c.status.textContent='';c.results.removeAttribute('aria-busy');c.results.innerHTML=resultsHtml(data);
   c.options=data.options||[];c.el.querySelector('datalist').innerHTML=c.options.filter(o=>c.d.axis==='all'||o.axis===c.d.axis).map(o=>`<option value="${E(o.value)}">${E(display((axes[o.axis]||o.axis)+' · '+o.label+' · '+count(o.families)+' dossiers'))}</option>`).join('');
   void root.SIEGateNavigation?.refresh?.();
  },error=>{if(!usable())return;c.pending=false;c.results.removeAttribute('aria-busy');c.status.textContent='Recherche indisponible : '+(error.message||'réessayez.');c.results.innerHTML='<button type="button" class="btn secondary" data-wr-retry>Réessayer</button>'});
  c.load=()=>{clearTimeout(c.timer);if(!usable())return;c.pending=true;c.status.textContent='Recherche en cours…';c.results.setAttribute('aria-busy','true');c.results.innerHTML='';void c.request.run(query(c.d))};
  const change=e=>{if(!Object.hasOwn(c.d,e.target.name))return;c.d[e.target.name]=e.target.value;c.request.invalidate();clearTimeout(c.timer);c.data=null;c.results.innerHTML='';c.status.textContent='Recherche en attente…';c.timer=setTimeout(c.load,350)};
  c.el.addEventListener('input',change);
  c.el.addEventListener('change',e=>{if(e.target.tagName==='SELECT')change(e)});
  c.el.querySelector('form').addEventListener('submit',e=>{e.preventDefault();c.load()});
  c.el.addEventListener('click',e=>{if(e.target.closest('[data-wr-retry]'))c.load()});
  return c;
 }
 function mount(){
  const next=doc.querySelector('[data-workspace-pane="research"]:not([hidden]) [data-workspace-research-host]'),actor=String(root.API.profile().id||'consultant');
  if(next===host&&(!next||active?.actor===actor))return;
  if(active){active.request.invalidate();clearTimeout(active.timer);active.pending=false}
  host=next;if(!host){active=null;return}
  if(!contexts.has(actor))contexts.set(actor,create(actor));active=contexts.get(actor);host.replaceChildren(active.el);
  if(active.data){active.status.textContent='';active.results.innerHTML=resultsHtml(active.data)}else active.load();
 }
 api.mount=mount;
 api.search=filters=>{
  mount();if(!active)return false;
  for(const key of Object.keys(draft())){
   if(!Object.hasOwn(filters,key))continue;
   const value=key==='axis'?(Object.hasOwn(axes,filters.axis)?filters.axis:'all'):String(filters[key]??'');
   active.d[key]=value;active.el.querySelector(`[name="${key}"]`).value=value;
  }
  active.data=null;active.load();return true;
 };
 api.focus=axis=>{mount();if(!active)return;if(axis&&!active.d.value&&Object.hasOwn(axes,axis)){active.d.axis=axis;active.el.querySelector('[name="axis"]').value=axis}active.el.querySelector('[name="value"]').focus({preventScroll:true})};
 api.selection=()=>{
  const d=active?.d||draft(),field={direction:'control_direction',activity:'activity'}[d.axis]||d.axis;
  const filters={year:d.year,procedure:d.procedure,activity:d.naf_code,q:['all','question'].includes(d.axis)?d.value:''};
  if(!['all','question'].includes(d.axis)&&d.value)filters[field]=d.value;
  return {filters,family_ids:(active?.data?.families||[]).map(f=>f.family_id)};
 };
 new root.MutationObserver(mount).observe(doc.querySelector('#content')||doc.body,{childList:true,subtree:true});
 root.addEventListener('storage',mount);
 root.addEventListener('ipbox:data-change',()=>{if(active){active.data=null;active.load()}});
 mount();
})(typeof window!=='undefined'?window:globalThis);
