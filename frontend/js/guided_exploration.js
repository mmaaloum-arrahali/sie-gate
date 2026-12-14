(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const meaningful=v=>Boolean(v&&!/^(?:à qualifier|non localis|à préciser|a qualifier)/i.test(v));
 const hasTerritory=c=>['region','city','sie'].some(k=>meaningful(c[k]));
 const hasActivity=c=>['sector','activity'].some(k=>meaningful(c[k]));
 function initial(c={}){return {entry:hasTerritory(c)?'territory':hasActivity(c)?'sector':'',cross:hasTerritory(c)&&hasActivity(c)}}
 function project(c={},path={}){
  const result={...c};
  if(path.entry!=='territory'&&!path.cross)for(const k of ['region','city','sie'])result[k]='';
  if(path.entry!=='sector'&&!path.cross)for(const k of ['sector','activity'])result[k]='';
  return result;
 }
 function ready(c={},path={}){return path.entry==='territory'?hasTerritory(c):path.entry==='sector'?hasActivity(c):false}
 function header(path={},view='learning'){
  const last=view==='control'?'Étapes et pièces':'Préparer la RPC';
  return `<div class="guidedHeading"><span class="guidedStepNumber">1</span><div><h2>Comment souhaitez-vous commencer ?</h2><p>Choisissez votre point de départ, puis retrouvez les dossiers et les apprentissages utiles.</p></div></div><ol class="guidedProgress" aria-label="Votre parcours"><li aria-current="step">Explorer les cas</li><li>Choisir le dossier</li><li>${last}</li></ol><div class="guidedEntryChoices" role="group" aria-label="Point de départ de la recherche">${[['territory','⌖','Par territoire','Une région, puis une ville ou un SIE.','Région → Ville / SIE'],['sector','▦','Par secteur d’activité','Un secteur, puis une sous-activité NAF.','Secteur → Sous-activité']].map(([key,icon,title,description,steps])=>`<button type="button" class="guidedEntryCard" data-exploration-entry="${key}" aria-pressed="${path.entry===key}"><i class="guidedEntryIcon" aria-hidden="true">${icon}</i><strong>${title}</strong><span>${description}</span><small>${steps}</small></button>`).join('')}</div>`;
 }
 const api={initial,project,ready,header};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.SIEGateExploration=api;
})(typeof window!=='undefined'?window:globalThis);
