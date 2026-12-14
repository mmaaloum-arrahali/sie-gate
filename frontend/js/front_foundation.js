/* IPBox.extend — point d'extension unique du front.
 * Les modules complémentaires n'écrasent plus les fonctions globales à la main : ils s'enregistrent ici,
 * dans l'ordre de chargement, et le registre conserve la trace de chaque couche.
 *   mode 'around'  : impl(next, ...args) ; next = version précédente de la fonction (obligatoire si elle existe)
 *   mode 'replace' : impl(...args) remplace entièrement la fonction
 * Toute erreur d'une extension est journalisée et signalée (événement ipbox:extension-error) avant d'être relancée,
 * sans changer le comportement de l'application. IPBox.describe() liste les couches par fonction. */
(()=>{
 'use strict';
 const ledger=[];
 const fail=(id,target,error)=>{
  try{window.dispatchEvent(new CustomEvent('ipbox:extension-error',{detail:{id,target,message:String(error&&error.message||error)}}))}catch{}
  console.error('[IPBox] extension '+id+' → '+target,error);
 };
 function extend(target,impl,{id='anonyme',mode='around'}={}){
  const previous=window[target];
  if(mode==='around'&&typeof previous!=='function'){
   ledger.push({target,id,mode,status:'ignorée : fonction cible absente'});
   console.warn('[IPBox] extension '+id+' ignorée : '+target+' est absente.');return;
  }
  const composed=function(...args){
   try{
    const out=mode==='around'?impl.call(this,previous,...args):impl.apply(this,args);
    return out&&typeof out.then==='function'?out.catch(e=>{fail(id,target,e);throw e}):out;
   }catch(e){fail(id,target,e);throw e}
  };
  window[target]=composed;
  ledger.push({target,id,mode,order:ledger.length+1,status:'active'});
 }
 function describe(){
  const by={};ledger.forEach(x=>(by[x.target]=by[x.target]||[]).push(x));
  return Object.entries(by).map(([target,list])=>({target,couches:list.map(x=>x.id+(x.mode==='replace'?' (remplace)':'')+(x.status==='active'?'':' ['+x.status+']'))}));
 }
 window.IPBox={extend,ledger,describe};
})();

/* Unified reliability and accessibility infrastructure. No view monkey-patching. */
(()=>{
 'use strict';
 const isControl=el=>['BUTTON','INPUT','SELECT','TEXTAREA','A','SUMMARY'].includes(el.tagName);
 const banner=()=>document.getElementById('dataReliabilityBanner');
 const issues=new Map();
 const draw=()=>{
  const el=banner();if(!el)return;
  const visible=issues.size>0;el.hidden=!visible;
  if(!visible)return;
  const description=el.querySelector('[data-reliability-description]');
  description.textContent=`${issues.size} chargement(s) incomplet(s) : ${[...issues].slice(0,3).map(([path,value])=>path+' ('+value+')').join(' ; ')}. Les chiffres affichés peuvent être partiels.`;
 };
 window.IPBoxFront={
  issues,
  startJobPolling(loader){
   let timer=null,inFlight=false;
   const check=async()=>{
    if(inFlight||document.hidden)return;
    inFlight=true;
    try{const status=await loader();if(status?.active>0){timer=setTimeout(check,3000)}else{timer=null}}
    catch(e){timer=null;console.warn('Suivi des tâches interrompu',e)}finally{inFlight=false}
   };
   const wake=()=>{if(timer)clearTimeout(timer);timer=setTimeout(check,400)};
   window.addEventListener('ipbox:data-change',wake);
   document.addEventListener('visibilitychange',()=>{if(!document.hidden&&timer)wake()});
   wake();return {wake};
  },
  /* Accessibilité appliquée au DOM produit dynamiquement (listes, cartes, SVG, fenêtres) :
   * éléments cliquables non natifs -> rôle bouton + focus + libellé ; onglets ; panneaux ; champs sans libellé ; boutons-icônes. */
  enhance(root=document){
   const label=el=>(el.getAttribute('aria-label')||el.getAttribute('title')||el.querySelector?.('.caseCompany b,td b,b')?.textContent||el.textContent||'').replace(/\s+/g,' ').trim().slice(0,100);
   root.querySelectorAll('tr[data-action]:not([data-a11y-enhanced]), .clickable[data-action]:not([data-a11y-enhanced])').forEach(el=>{
    el.tabIndex=0;el.dataset.a11yEnhanced='1';
    if(!el.getAttribute('aria-label'))el.setAttribute('aria-label','Ouvrir : '+(label(el)||'dossier'));
   });
   root.querySelectorAll('[data-action]:not([data-a11y-enhanced])').forEach(el=>{
    if(isControl(el)||el.tagName==='TR'||el.classList.contains('modalBackdrop')||el.closest('button,a,[role=button]')||el.querySelector('button,a,input,select,textarea,[role=button]'))return;
    el.dataset.a11yEnhanced='1';el.setAttribute('role','button');el.tabIndex=0;
    if(!el.getAttribute('aria-label'))el.setAttribute('aria-label',label(el)||'Action');
   });
   root.querySelectorAll('.consultantTabs:not([role=tablist])').forEach(nav=>{nav.setAttribute('role','tablist');nav.setAttribute('aria-label','Rubriques du dossier');});
   root.querySelectorAll('.consultantTabs button[data-tab]').forEach(btn=>{
    btn.setAttribute('role','tab');btn.setAttribute('aria-selected',String(btn.classList.contains('active')));
    btn.setAttribute('tabindex',btn.classList.contains('active')?'0':'-1');
   });
   root.querySelectorAll('.consultantTabPane[data-pane]').forEach(panel=>{panel.setAttribute('role','tabpanel');panel.hidden=!panel.classList.contains('active')});
   root.querySelectorAll('input:not([type=hidden]):not([aria-label]):not([aria-labelledby]),select:not([aria-label]):not([aria-labelledby]),textarea:not([aria-label]):not([aria-labelledby])').forEach(f=>{
    if((f.id&&document.querySelector('label[for="'+CSS.escape(f.id)+'"]'))||f.closest('label'))return;
    const text=f.getAttribute('placeholder')||f.getAttribute('title')||(f.tagName==='SELECT'?f.options?.[0]?.text:'')||f.name||'';
    if(text)f.setAttribute('aria-label',text.replace(/\s+/g,' ').trim());
   });
   root.querySelectorAll('button:not([aria-label])').forEach(btn=>{
    if((btn.textContent||'').trim())return;
    const title=btn.getAttribute('title')||btn.dataset.action?.replaceAll('-',' ')||'Action';
    btn.setAttribute('aria-label',title);
   });
  },
  syncTabs(){this.enhance(document);}
 };
 window.addEventListener('ipbox:api-error',ev=>{issues.set(ev.detail.path,ev.detail.message);draw()});
 window.addEventListener('ipbox:extension-error',ev=>{issues.set('module '+ev.detail.id,ev.detail.message);draw()});
 window.addEventListener('ipbox:api-recovered',ev=>{if(issues.delete(ev.detail.path))draw()});
 window.addEventListener('error',ev=>{if(ev.error){issues.set('interface',ev.message||'Erreur JavaScript');draw()}});
 window.addEventListener('unhandledrejection',ev=>{issues.set('traitement',String(ev.reason?.message||ev.reason||'Erreur'));draw()});
 document.addEventListener('click',e=>{
  if(e.target.closest('[data-reliability-retry]')){
    issues.clear();draw();window.API?.invalidate();Promise.resolve(window.route?.(document.querySelector('.sidebar .nav.active')?.dataset.view||'bi')).catch(err=>{issues.set('module',err.message);draw()});
  }
  if(e.target.closest('[data-reliability-close]')){banner().hidden=true}
  const mobileNav=e.target.closest('.sidebar .nav');
  if(mobileNav)document.querySelector('.sidebar')?.classList.remove('open');
 });
 document.addEventListener('keydown',e=>{
  const el=e.target;
  if((e.key==='Enter'||e.key===' ')&&el.matches('[data-a11y-enhanced][data-action]')&&!isControl(el)){
   e.preventDefault();el.click?el.click():el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));return;
  }
  if(['ArrowRight','ArrowLeft','Home','End'].includes(e.key)&&el.matches('.consultantTabs [role="tab"]')){
   const tabs=[...el.closest('[role=tablist]').querySelectorAll('[role=tab]')];const i=tabs.indexOf(el);let next=e.key==='Home'?0:e.key==='End'?tabs.length-1:(i+(e.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;
   e.preventDefault();tabs[next].click();tabs[next].focus();
  }
 });
 for(const id of ['content','modalBody']){
  const root=document.getElementById(id);if(!root)continue;
  const observer=new MutationObserver(()=>{observer.disconnect();window.IPBoxFront.enhance(root);observer.observe(root,{childList:true,subtree:true})});
  observer.observe(root,{childList:true,subtree:true});
 }
 window.IPBoxFront.enhance(document);
})();
