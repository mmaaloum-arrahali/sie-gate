/* Parcours utilisateur : adresse (#/vue, #/dossier/ID/onglet), bouton Retour du navigateur, enchaînement des dossiers.
 * Module d'extension : il s'appuie uniquement sur IPBox.extend (aucune fonction globale n'est écrasée à la main). */
(()=>{
 'use strict';
 const VIEWS=['home','research','bi','cases','learning','quality','manager','import','docs','review','control','sie'];
 let applying=false,first=true,navigation=0;

 /* ---------- adresse <-> état ---------- */
 const parse=()=>{
  const mission=window.WorkspaceMissions?.parseRoute(location.hash);if(mission)return mission;
  const parts=location.hash.replace(/^#\/?/,'').split('/').filter(Boolean).map(x=>{try{return decodeURIComponent(x)}catch{return x}});
  if(parts[0]==='dossier'&&parts[1])return {family:parts[1],tab:parts[2]||'overview'};
  if(VIEWS.includes(parts[0]))return {view:parts[0]};
  return null;
 };
 const hashFor=t=>t.family?`#/dossier/${encodeURIComponent(t.family)}${t.tab?'/'+encodeURIComponent(t.tab):''}`:(window.WorkspaceMissions?.hashFor(t.view)||`#/${t.view}`);
 const navigate=(target,{replace=false}={})=>{
  if(applying)return;
  const hash=hashFor(target);
  if(location.hash===hash)return;
  const depth=(history.state&&history.state.ipbox)||0;
  history[replace?'replaceState':'pushState']({ipbox:replace?depth:depth+1},'',hash);
 };

 IPBox.extend('route',async function(next,view,...rest){
  const request=++navigation;
  if(first){
   first=false;
   const target=parse();
   if(target){ /* lien direct ou rechargement de page : on ouvre la destination demandée, pas l'accueil */
    if(target.family){await window.openFamily(target.family,target.tab);return;}
    view=target.view;
   }
  }
  const out=await next(view,...rest);
  if(request===navigation&&state.view===view&&VIEWS.includes(view))navigate({view},{replace:history.state==null});
  return out;
 },{id:'flow',mode:'around'});

 IPBox.extend('openFamily',async function(next,id,tab='overview',...rest){
  ++navigation;
  navigate({family:id,tab});
  return next(id,tab,...rest);
 },{id:'flow',mode:'around'});

 window.addEventListener('popstate',async()=>{
  const target=parse();if(!target)return;
  try{
   let pending;applying=true;
   try{pending=target.family?window.openFamily(target.family,target.tab):window.route(target.view)}finally{applying=false}
   await pending;
  }catch(e){console.error('[IPBox] navigation',e)}
 });
 document.addEventListener('click',e=>{
  const tab=e.target.closest('[data-action="family-tab"]');
  if(tab&&state.currentFamily)navigate({family:state.currentFamily,tab:tab.dataset.tab},{replace:true});
  const press=e.target.closest('.segmented button');
  if(press)queueMicrotask(()=>press.closest('.segmented').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.classList.contains('active')))));
 });

 /* ---------- enchaînement des dossiers ---------- */
 const orderedIds=()=>{
  if(Array.isArray(state.familyOrder))return state.familyOrder;
  if(state.caseOrder&&state.caseOrder.length)return state.caseOrder;
  const sorted=(typeof uxSortCases==='function')?uxSortCases(state.worklist||[]):(state.worklist||[]);
  return sorted.map(x=>x.family_id);
 };
 const nameOf=id=>((state.worklist||[]).find(x=>x.family_id===id)||{}).company||'dossier suivant';
 IPBox.extend('renderFamilyModal',function(next,f,...rest){
  const out=next(f,...rest);
  try{
   const id=state.currentFamily,ids=orderedIds(),i=ids.indexOf(id);
   document.querySelectorAll('#content .caseFlow').forEach(x=>x.remove());
   const header=document.querySelector('#content .consultantCaseHeader');
   const back=document.querySelector('#content [data-action="back-family"]');
   const toolbar=document.createElement('div');
   toolbar.className='familyContextTools';
   if(header){header.prepend(toolbar);if(back)toolbar.append(back)}
   if(i>=0&&ids.length>1){
    const prev=i>0?ids[i-1]:'',nextId=i<ids.length-1?ids[i+1]:'';
    const bar=document.createElement('nav');bar.className='caseFlow';bar.setAttribute('aria-label','Navigation entre dossiers');
    bar.innerHTML=`<span class="caseFlowPos">Dossier ${i+1} sur ${ids.length}</span>
      <button type="button" class="btn secondary small" title="${prev?esc(nameOf(prev)):'Premier dossier'}" ${prev?`data-action="open-family-tab" data-tab="overview" data-id="${esc(prev)}"`:'disabled'}>← Précédent</button>
      <button type="button" class="btn primary small" title="${nextId?esc(nameOf(nextId)):'Dernier dossier'}" ${nextId?`data-action="open-family-tab" data-tab="overview" data-id="${esc(nextId)}"`:'disabled'}>Suivant →</button>`;
    if(header)toolbar.append(bar);else if(back)back.insertAdjacentElement('afterend',bar);else document.querySelector('#content')?.prepend(bar);
   }
  }catch(e){console.warn('[IPBox] enchaînement des dossiers',e)}
  return out;
 },{id:'flow',mode:'around'});

 document.addEventListener('click',e=>{
  const go=e.target.closest('[data-action="open-next-case"]');if(!go)return;
  const id=orderedIds()[0];
  if(id)window.openFamily(id);else window.toast&&toast('Aucun dossier dans cette vue');
 });
 document.addEventListener('click',event=>{
  const button=event.target.closest('.caseFlow [data-action="open-family-tab"]');
  if(button)button.dataset.tab=document.querySelector('.consultantTabPane.active')?.dataset.pane||'overview';
 },true);
})();
