(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const axes=[['cross','À l’intersection','Territoire et activité','⋈'],['sector','Dans l’activité','Sous-activité, puis secteur','▦'],['territory','Sur le territoire','SIE, ville ou région','⌖']];
 function selection(data={},requested=''){
  const available=data.axes||{};
  const priority=['sector','cross','territory'];
  const axis=priority.includes(requested)&&available[requested]?requested:
   priority.find(key=>Number(available[key]?.total)>0)||priority.find(key=>available[key])||'';
  return {axis,result:available[axis]||{cases:[],total:0,shown:0,filters:{},summary:{}}};
 }
 function affinityHTML(value){
  if(!value?.activity_match&&!value?.territory_match)return '';
  return `<div class="comparableAffinity" aria-label="Proximité avec le dossier en préparation">${[['activity','Activité',value.activity_match],['territory','Territoire',value.territory_match]].map(([key,title,item])=>{if(!item)return '';const level=item.level,affinity=['subactivity','sie'].includes(level)?'exact':['sector','city','region'].includes(level)?'near':level==='different'?'different':'missing';return `<div class="comparableAffinityItem" data-criterion="${key}" data-affinity="${affinity}"><span>${title}</span><strong>${E(item.label||'À renseigner')}</strong>${item.value?`<small>${E(item.value)}</small>`:''}</div>`}).join('')}</div>`;
 }
 function relevanceHTML(value){
  if(!value||!Number.isFinite(Number(value.score)))return '';
  const score=Math.max(0,Math.min(100,Number(value.score))),level=['forte','proche','à explorer'].includes(value.level)?value.level:'à explorer';
  const specific=Boolean(value.activity_match||value.territory_match),a=value.activity_match?.level,t=value.territory_match?.level;
  const shown=specific?(a==='subactivity'||(!value.activity_match?.requested&&(t==='city'||t==='sie'))?'forte':['sector'].includes(a)||['sie','city','region'].includes(t)?'proche':'à explorer'):level;
  const rows=[['matched','En commun'],['partial','Activité voisine'],['different','Différences'],['missing','À renseigner']].filter(([key])=>value[key]?.length);
  return `<section class="comparableRelevance" data-level="${E(shown)}" aria-label="Pertinence du rapprochement"><div><strong>Pertinence ${E(shown)}</strong>${specific?'':`<b>${score}<small> / 100</small></b>`}</div>${specific?'':`<meter min="0" max="100" value="${score}" aria-label="Proximité des critères : ${score} sur 100">${score} sur 100</meter>`}<details><summary>Pourquoi ce dossier ?</summary>${rows.map(([key,label])=>`<p data-relevance="${key}"><b>${label}</b><span>${value[key].map(E).join(' · ')}</span></p>`).join('')}<p class="relevanceMethod">${specific?'La sous-activité commune est prioritaire. Le rapprochement territorial tient compte du SIE, de la ville et de la région.':'Proximité avec les critères renseignés.'} Les pièces sont évaluées séparément.</p></details></section>`;
 }
 function html(data={},options={}){
  const chosen=selection(data,options.axis),available=data.axes||{};
  const renderer=root.SIEGateComparables?.html;
  return `<section class="missionComparison" data-mission-axis="${chosen.axis}"><div class="missionComparisonHeading"><span class="missionStepBadge" aria-hidden="true">↔</span><div><h2>${['CF','DIC'].includes(data.context?.procedure)?'Cas utiles pour préparer la réponse':'Cas utiles pour construire le dossier'}</h2><p>Comparez le territoire, l’activité ou leur intersection.</p></div></div><div class="missionComparisonAxes" role="group" aria-label="Axes de comparaison">${axes.map(([key,label,description,icon])=>{const result=available[key];return `<button type="button" data-mission-comparison-axis="${key}" aria-pressed="${chosen.axis===key}"${result?'':' disabled'}><i aria-hidden="true">${icon}</i><span><strong>${label}</strong><small>${description}</small></span><b>${result?Number(result.total)||0:'—'}</b></button>`}).join('')}</div>${!Object.keys(available).length?'<div class="missionComparisonPrompt"><strong>Votre dossier est le point de départ.</strong><p>Renseignez l’activité ou la localisation dans le formulaire pour retrouver des cas utiles.</p></div>':`<div class="missionComparisonResults">${renderer?renderer(chosen.result,{...options,guided:false}):''}</div>`}</section>`;
 }
 const api={selection,html,relevanceHTML,affinityHTML};root.SIEGateMissionComparisons=api;if(typeof module==='object'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
