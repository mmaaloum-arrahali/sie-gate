/* Interaction polish for the existing workspace; no domain state changes. */
(()=>{
 'use strict';
 const sidebar=document.querySelector('.sidebar'),menu=document.getElementById('mobileMenu'),backdrop=document.getElementById('navigationBackdrop');
 const icons={home:'<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',learning:'<path d="M12 4v16M3 5c4-1 6 0 9 2 3-2 5-3 9-2v14c-4-1-6 0-9 2-3-2-5-3-9-2z"/>',bi:'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="11" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="18" width="7" height="3" rx="1"/>',cases:'<path d="M3 7h7l2-3h8a1 1 0 0 1 1 1v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M3 10h18"/>',manager:'<path d="m12 3 8 4v6c0 4-8 8-8 8s-8-4-8-8V7z"/><path d="m8 12 3 3 5-6"/>',import:'<path d="M12 16V3m-5 5 5-5 5 5M4 15v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5"/>',quality:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',docs:'<circle cx="12" cy="12" r="9"/><path d="M9 9a3 3 0 1 1 4 3c-1 .5-1 1-1 2m0 3h.01"/>'};
 document.querySelectorAll('.sidebar .nav[data-view]').forEach(button=>{const icon=button.querySelector('.navIcon');if(icon&&icons[button.dataset.view]){icon.innerHTML=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[button.dataset.view]}</svg>`;icon.setAttribute('aria-hidden','true')}});
 function syncNavigation(){
  const open=!!sidebar?.classList.contains('open')&&matchMedia('(max-width:900px)').matches;
  menu?.setAttribute('aria-expanded',String(open));if(backdrop)backdrop.hidden=!open;document.body.classList.toggle('navigationOpen',open);
  document.querySelectorAll('.sidebar .nav').forEach(button=>{if(button.classList.contains('active'))button.setAttribute('aria-current','page');else button.removeAttribute('aria-current')});
 }
 function closeNavigation(){sidebar?.classList.remove('open');syncNavigation();menu?.focus()}
 if(sidebar)new MutationObserver(syncNavigation).observe(sidebar,{attributes:true,attributeFilter:['class'],subtree:true});
 backdrop?.addEventListener('click',closeNavigation);window.addEventListener('resize',syncNavigation);syncNavigation();
 const modal=document.getElementById('modal'),panel=modal?.querySelector('.modalPanel'),modalBody=document.getElementById('modalBody');
 let previousFocus=null,modalWasOpen=false;
 const focusables=root=>[...root.querySelectorAll('button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex="0"]')].filter(element=>element.getClientRects().length&&!element.closest('[hidden]'));
 function syncModal(){
  const open=!!modal&&!modal.classList.contains('hidden');
  if(open){
   if(!modalWasOpen)previousFocus=document.activeElement;
   panel?.setAttribute('role','dialog');panel?.setAttribute('aria-modal','true');
   const heading=modalBody?.querySelector('h1,h2,h3');
   if(heading){heading.id=heading.id||'workspaceDialogTitle';panel?.setAttribute('aria-labelledby',heading.id);panel?.removeAttribute('aria-label')}
   else{panel?.removeAttribute('aria-labelledby');panel?.setAttribute('aria-label','Détail du dossier')}
   if(!panel?.contains(document.activeElement)){const field=modalBody?.querySelector('input:not([type=hidden]):not(:disabled),select:not(:disabled),textarea:not(:disabled)');if(field)field.focus();else if(heading){heading.tabIndex=-1;heading.focus()}else panel?.querySelector('.modalClose')?.focus()}
  }else if(modalWasOpen&&previousFocus?.isConnected)previousFocus.focus();
  document.body.classList.toggle('dialogOpen',open);modalWasOpen=open;
 }
 if(modal){new MutationObserver(syncModal).observe(modal,{attributes:true,attributeFilter:['class']});new MutationObserver(syncModal).observe(modalBody,{childList:true});}
 document.addEventListener('keydown',event=>{
  const editable=event.target.closest('input,textarea,select,[contenteditable=true]');
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();document.getElementById('globalSearch')?.focus();return}
  if(event.key==='/'&&!editable){event.preventDefault();document.getElementById('globalSearch')?.focus();return}
  if(event.key==='Escape'&&sidebar?.classList.contains('open')){event.preventDefault();event.stopPropagation();closeNavigation();return}
  const nav=event.target.closest('.biLensNav');
  if(nav&&['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){
   const tabs=[...nav.querySelectorAll('[role=tab]')],current=tabs.indexOf(event.target.closest('[role=tab]'));
   const index=event.key==='Home'?0:event.key==='End'?tabs.length-1:(current+(event.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;
   event.preventDefault();const key=tabs[index].dataset.lens;tabs[index].click();document.querySelector(`.biLensNav [data-lens="${key}"]`)?.focus();return;
  }
  if(event.key==='Tab'){
   const root=!modal?.classList.contains('hidden')?panel:document.body.classList.contains('navigationOpen')?sidebar:null;if(!root)return;
   const list=focusables(root),first=list[0],last=list.at(-1);if(!first)return;
   if(event.shiftKey&&(document.activeElement===first||!list.includes(document.activeElement))){event.preventDefault();last.focus()}
   else if(!event.shiftKey&&(document.activeElement===last||!root.contains(document.activeElement))){event.preventDefault();first.focus()}
  }
 },true);
})();
