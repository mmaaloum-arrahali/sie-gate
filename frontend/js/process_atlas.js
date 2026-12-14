/* Select one procedural lane without changing its evidence, counters or detail actions. */
(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const n=v=>Math.max(0,Number(v)||0);
 let selected='';
 function selectLane(lanes,preferred=''){
  return lanes.find(l=>l.type===preferred)?.type||lanes.find(l=>n(l.count)>0)?.type||lanes[0]?.type||'';
 }
 function render(data,preferred='',families=[]){
  if(!data)return '';
  const lanes=data.lanes||[],active=selectLane(lanes,preferred),scope=n(data.scope_count),byId=new Map(families.map(f=>[f.family_id,f]));
  const tabs=lanes.map((l,i)=>`<button type="button" role="tab" id="atlas-tab-${i}" aria-controls="atlas-lane-${i}" aria-selected="${l.type===active}" tabindex="${l.type===active?0:-1}" data-atlas-lane="${E(l.type)}"><span>${E(l.label)}</span><b>${n(l.count)}</b></button>`).join('');
  const panels=lanes.map((lane,i)=>{
   const count=n(lane.count),stages=lane.stages||[];
   const observed=n(lane.observed_count??new Set(stages.filter(s=>s.code!=='manual_round').flatMap(s=>s.family_ids||[])).size),unobserved=n(lane.unobserved_count??count-observed);
   const stat=(subset,value,label)=>`<button type="button" class="atlasStat ${subset}" data-bi-timeline="${E(lane.type)}"${subset!=='identified'?` data-bi-subset="${subset}"`:''}${value?'':' disabled'}><b>${value} / ${subset==='identified'?n(lane.scope_count??scope):count}</b><span>${label}</span></button>`;
   const cards=stages.map((s,index)=>{
    const amount=n(s.count),denom=n(s.denominator??count),manual=s.kind==='to_qualify'||s.code==='manual_round';
    const kind=manual?'À qualifier':amount?'Jalon observé':'Pas de trace';
    return `<button type="button" class="biMilestoneNode atlasStep ${manual?'toQualify':''} ${amount?'hasTrace':'noTrace'}" data-bi-timeline="${E(lane.type)}" data-bi-stage="${E(s.code)}"${amount?'':' disabled'} aria-label="${E(s.label)}, ${amount} dossiers sur ${denom}, ${kind}"><span class="atlasStepTop"><i class="atlasStepNumber" aria-hidden="true">${index+1}</i><small>${kind}</small></span><span class="atlasStepLabel">${E(s.label)}</span><b>${amount} / ${denom}</b><span class="atlasStepBar" aria-hidden="true"><i style="width:${denom?Math.min(100,100*amount/denom):0}%"></i></span><small>${manual?'Repère à confirmer':amount?'Voir les dossiers →':'Aucun jalon documenté ici'}</small></button>`;
   }).join('');
   const dossierList=(lane.family_ids||[]).map(id=>{const f=byId.get(id)||{family_id:id,company:id,years:[]};return `<button type="button" data-atlas-family="${E(id)}" data-atlas-type="${E(lane.type)}" data-atlas-year="${E(data.year||'')}"><b>${E(f.company)}</b><small>${E((f.years||[]).join(' · ')||'Exercice à préciser')} · ${E(f.sie||f.region||'Localisation à préciser')}</small><span>Ouvrir ce parcours →</span></button>`}).join('');
   return `<article class="biMilestoneLane" id="atlas-lane-${i}" role="tabpanel" aria-labelledby="atlas-tab-${i}"${lane.type===active?'':' hidden'}><header class="atlasLaneHeader"><h3>${E(lane.label)}</h3><button type="button" class="btn ghost small" data-bi-timeline="${E(lane.type)}"${count?'':' disabled'}>Dossiers de la voie →</button></header><div class="atlasOverview">${stat('identified',count,'avec voie identifiée')}${stat('observed',observed,'avec un jalon observé')}${stat('unobserved',unobserved,'sans jalon observé')}</div><details class="atlasDossierList"${lane.type==='RESCRIT'?' open':''}><summary>${count} dossier(s) de cette voie</summary><label><span>Retrouver un dossier</span><input type="search" data-atlas-search placeholder="Nom de la société…"></label><div>${dossierList||'<p>Aucun dossier.</p>'}</div></details><div class="biMilestoneTrack" role="group" aria-label="Étapes de ${E(lane.label)}">${cards||'<p class="biMilestoneEmpty">Aucun jalon observé dans ce périmètre.</p>'}</div></article>`;
  }).join('');
  return `<section class="biMilestonePanel processAtlas" aria-label="Cartographie des étapes par procédure"><div class="sectionHead"><div><h2>Cartographie des étapes</h2><p>Choisissez une voie, puis une étape pour retrouver les dossiers et leurs pièces.</p></div></div><div class="atlasTabs" role="tablist" aria-label="Voies procédurales">${tabs}</div><div class="biMilestoneLanes">${panels}</div><details class="atlasReading"><summary>Comprendre les compteurs</summary><p>La voie identifiée peut exister sans jalon observé. Chaque étape compte les dossiers distincts avec ce jalon dans le périmètre affiché. Un même dossier peut figurer à plusieurs étapes ; ces nombres ne s’additionnent pas. « Pas de trace » ne prouve pas l’absence de l’étape. Les repères à qualifier restent distincts des jalons observés.</p></details></section>`;
 }
 const api={selectLane,render};if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.IPBoxProcessAtlas=api;
 if(!root.document||!root.IPBox)return;
 root.IPBox.extend('biMilestoneTimeline',function(next,data){return data.milestone_timeline?render(data.milestone_timeline,selected,data.families||[]):next(data)},{id:'process_atlas',mode:'around'});
 root.document.addEventListener('input',event=>{if(event.target.matches('[data-atlas-search]')){const query=event.target.value.toLocaleLowerCase('fr');event.target.closest('.atlasDossierList').querySelectorAll('[data-atlas-family]').forEach(b=>b.hidden=!b.textContent.toLocaleLowerCase('fr').includes(query))}});
 root.document.addEventListener('click',event=>{const b=event.target.closest('[data-atlas-family]');if(b)void root.openFamily(b.dataset.atlasFamily,'case').then(()=>root.IPBoxProcessPaths?.focusProcedure(b.dataset.atlasType,b.dataset.atlasYear)).catch(error=>root.toast?.(error.message))});
 function choose(button){
  const host=button.closest('.processAtlas'),tabs=[...host.querySelectorAll('[data-atlas-lane]')];selected=button.dataset.atlasLane;
  tabs.forEach(tab=>{const on=tab===button;tab.setAttribute('aria-selected',String(on));tab.tabIndex=on?0:-1;root.document.getElementById(tab.getAttribute('aria-controls')).hidden=!on});
 }
 root.document.addEventListener('click',event=>{const b=event.target.closest?.('[data-atlas-lane]');if(b)choose(b)});
 root.document.addEventListener('keydown',event=>{
  const b=event.target.closest?.('[data-atlas-lane]');if(!b||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
  const tabs=[...b.closest('.atlasTabs').querySelectorAll('[data-atlas-lane]')],i=tabs.indexOf(b);
  const index=event.key==='Home'?0:event.key==='End'?tabs.length-1:(i+(event.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;
  event.preventDefault();choose(tabs[index]);tabs[index].focus();
 });
})(typeof window!=='undefined'?window:globalThis);
