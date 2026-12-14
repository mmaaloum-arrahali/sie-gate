/* Select existing procedural instances without changing their data or relationships. */
(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const names={CF:'Contrôle fiscal',RPC:'RPC',DIC:'DIC',CONTENTIEUX:'Contentieux',RESCRIT:'Rescrit'};
 function instances(f,{type='',year=''}={}){
  const wantedYears=String(year||'').match(/(?:19|20)\d{2}/g)||[];
  return (f.journeys?.processes||[]).filter(p=>(!type||p.type===type)&&wantedYears.every(y=>(p.years||[]).map(String).includes(y))).map(p=>{
   const events=p.events||[],real=events.filter(e=>!e.synthetic_anchor&&Number.isInteger(Number(e.id))&&Number(e.id)>0);
   const ids=[...new Set(real.flatMap(e=>[e.id,...(e.raw_event_ids||[])]).map(Number).filter(n=>Number.isInteger(n)&&n>0))].sort((a,b)=>a-b);
   const docs=[...new Set(events.flatMap(e=>e.documents||[]).map(d=>Number(d.id)).filter(n=>Number.isInteger(n)&&n>0))];
   const dated=[...real].sort((a,b)=>String(a.event_date||'').localeCompare(String(b.event_date||''))||Number(a.id)-Number(b.id));
   return {...p,key:JSON.stringify([p.type,ids[0]??p.id]),document_ids:docs,event_ids:ids,last_event_id:dated.at(-1)?.id||'',years:(p.years||[]).map(String)};
  });
 }
 const choose=(f,scope)=>{const items=instances(f,scope);return items.length===1?items[0]:null};
 function render(f,selected='',scope={}){
  const all=instances(f),visible=instances(f,scope),active=all.find(p=>p.key===selected),types=[...new Set(all.map(p=>p.type))],years=[...new Set(all.flatMap(p=>p.years))].sort().reverse();
  return `<section class="processNavigator" aria-label="Choisir un parcours du dossier"><header><div><h3>Choisir mon parcours</h3><p>${all.length} procédure(s) · les étapes et pièces restent propres à chaque parcours</p></div></header><div class="processNavigatorFilters"><label><span>Procédure</span><select data-navigator-filter="type"><option value="">Toutes</option>${types.map(type=>`<option value="${E(type)}"${scope.type===type?' selected':''}>${E(names[type]||type)}</option>`).join('')}</select></label><label><span>Exercice</span><select data-navigator-filter="year"><option value="">Tous</option>${years.map(year=>`<option${scope.year===year?' selected':''}>${E(year)}</option>`).join('')}</select></label><label class="processNavigatorChoice"><span>Instance du parcours</span><select data-navigator-select><option value="">Tous les parcours (${visible.length})</option>${visible.map(p=>`<option value="${E(p.key)}"${p.key===selected?' selected':''}>${E(p.label||names[p.type]||p.type)} · ${E(p.years.join(', ')||'exercices à préciser')}${p.date_start?' · '+E(p.date_start):''}</option>`).join('')}</select></label></div><div class="processNavigatorStatus" role="status">${active?`<b>${E(active.label||names[active.type])}</b><span>${E(active.years.join(' · '))} · ${E(active.current?.label||'Étape à préciser')} · ${active.document_ids.length} pièce(s)</span>`:'Choisissez une instance pour retrouver ses étapes et ses pièces.'}</div><div class="formActions"><button type="button" class="btn secondary small" data-navigator-action="stage"${active?'':' disabled'}>Ouvrir l’étape</button><button type="button" class="btn secondary small" data-navigator-action="documents"${active?'':' disabled'}>Pièces du parcours</button><button type="button" class="btn small" data-navigator-action="upload"${active?.last_event_id?'':' disabled'}>Joindre une pièce à l’étape</button></div></section>`;
 }
 const api={instances,choose,render};if(typeof module!=='undefined'&&module.exports)module.exports=api;root.IPBoxProcessNavigator=api;
 if(!root.document||!root.IPBox)return;
 const doc=root.document,families=new Map(),selection=new Map(),scopes=new Map();let currentId='';
 function loadKey(fid){if(selection.has(fid))return selection.get(fid);let key='';try{key=root.sessionStorage.getItem('sie-process:'+fid)||''}catch{}selection.set(fid,key);return key}
 function saveKey(fid,key){selection.set(fid,key);try{root.sessionStorage.setItem('sie-process:'+fid,key)}catch{}}
 const selected=fid=>instances(families.get(fid)||{}).find(p=>p.key===loadKey(fid));api.selected=selected;
 function targetCard(p){return [...doc.querySelectorAll('.moduleProcessDisclosure')].find(c=>JSON.parse(c.dataset.navigatorProcesses||'[]').includes(p.id))}
 function focus(p){
  const card=targetCard(p);if(!card)return;card.open=true;
  const ids=[String(p.last_event_id),...(p.events||[]).map(e=>String(e.id))];
  const steps=[...card.querySelectorAll('.journeyExpanded [data-path-events]')];
  const selectedStep=ids.map(id=>steps.find(step=>JSON.parse(step.dataset.pathEvents).includes(id))).find(Boolean);
  if(selectedStep){selectedStep.open=true;selectedStep.querySelector('summary')?.focus();selectedStep.scrollIntoView({block:'nearest'});return}
  const button=ids.map(id=>[...card.querySelectorAll('[data-path-event]:enabled')].find(b=>b.dataset.pathEvent===id)).find(Boolean);
  if(button){for(let n=button;n&&n!==card;n=n.parentElement)if(n.tagName==='DETAILS')n.open=true;button.click()}
  else{card.querySelector(':scope>summary')?.focus({preventScroll:true});card.scrollIntoView({block:'start',behavior:'smooth'})}
 }
 function mountDocuments(f,p){
  const pane=doc.querySelector('.familyWorkspace [data-pane="documents"]');if(!pane)return;
  pane.querySelector('.processDocumentScope')?.remove();
  let full=pane.querySelector('.navigatorAllDocs');
  const library=pane.querySelector('.documentLibrary');
  if(!p){if(full){while(full.children.length>1)full.before(full.children[1]);full.remove()}return}
  if(library&&!full){full=doc.createElement('details');full.className='navigatorAllDocs';full.innerHTML='<summary>Toutes les pièces du dossier</summary>';library.before(full);full.append(library)}
  const documents=(f.documents||[]).filter(d=>p.document_ids.includes(Number(d.id)));
  const section=doc.createElement('section');section.className='processDocumentScope';
  section.innerHTML=`<div class="sectionHead mini"><div><h3>${E(p.label||names[p.type])} · ${E(p.years.join(' · '))}</h3><p>${documents.length} pièce(s) liée(s) aux étapes de ce parcours</p></div><button type="button" class="btn secondary small" data-navigator-action="return">Retour aux étapes</button></div>${documents.length?documents.map(d=>`<div class="processScopedDocument"><b>${E(d.filename||'Document')}</b><div><button type="button" class="btn secondary small" data-action="open-document-analysis" data-id="${Number(d.id)}">Analyse et corrections</button>${root.documentLink(d.id,'','Voir la pièce')}</div></div>`).join(''):'<p class="muted">Aucune pièce rattachée aux étapes de ce parcours.</p>'}`;
  const head=pane.querySelector('.modulePaneHeader');if(head)head.after(section);else pane.prepend(section);
 }
 function refresh({focusStage=false}={}){
  const f=families.get(currentId),host=doc.querySelector('.familyWorkspace');if(!f||!host)return;
  const old=host.querySelector('.processNavigator');if(!old)return;
  const p=selected(currentId);old.outerHTML=render(f,p?.key||'',scopes.get(currentId)||{});
  host.querySelectorAll('.moduleProcessDisclosure').forEach(c=>{const on=!!p&&JSON.parse(c.dataset.navigatorProcesses||'[]').includes(p.id);c.classList.toggle('navigatorSelected',on);if(on&&focusStage)c.open=true});
  mountDocuments(f,p);if(focusStage&&p)focus(p);
 }
 function mount(f){
  currentId=f.id;families.set(f.id,f);loadKey(f.id);
  const host=doc.querySelector('.familyWorkspace');if(!host)return;
  const threads=root.timelineThreads(f);
  host.querySelectorAll('.moduleProcessDisclosure').forEach((c,i)=>c.dataset.navigatorProcesses=JSON.stringify(root.threadProcesses(f,threads[i]).map(p=>p.id)));
  const pane=host.querySelector('[data-pane="case"]');if(!pane)return;
  const node=doc.createElement('div');node.innerHTML=render(f,loadKey(f.id),scopes.get(f.id)||{});pane.querySelector('.modulePaneHeader')?.after(node.firstElementChild);refresh();
 }
 api.focusProcedure=function(type,year=''){
  const f=families.get(currentId);if(!f)return;
  const matches=instances(f,{type,year}),remembered=selected(currentId);
  const p=matches.find(p=>p.key===remembered?.key)||choose(f,{type,year});
  scopes.set(currentId,{type,year:/^\d{4}$/.test(year)?year:''});
  saveKey(currentId,p?.key||'');refresh({focusStage:!!p});
  if(!p){const nav=doc.querySelector('.processNavigator');nav?.scrollIntoView({block:'start',behavior:'smooth'});nav?.querySelector('[data-navigator-select]')?.focus({preventScroll:true})}
 };
 root.IPBoxProcessPaths.focusProcedure=api.focusProcedure;
 root.IPBox.extend('renderFamilyModal',function(next,f,...args){const value=next(f,...args);mount(f);return value},{id:'process_navigator',mode:'around'});
 doc.addEventListener('change',event=>{
  if(event.target.matches('[data-navigator-select]')){saveKey(currentId,event.target.value);refresh({focusStage:true});return}
  const filter=event.target.closest('[data-navigator-filter]');if(!filter)return;
  scopes.set(currentId,{...(scopes.get(currentId)||{}),[filter.dataset.navigatorFilter]:filter.value});saveKey(currentId,'');refresh();
 });
 doc.addEventListener('click',async event=>{
  const button=event.target.closest('[data-navigator-action]');if(!button)return;
  const p=selected(currentId);if(!p)return;
  try{
   if(button.dataset.navigatorAction==='documents'){await root.openFamily(currentId,'documents');return}
   if(button.dataset.navigatorAction==='return'){await root.openFamily(currentId,'case');const restored=selected(currentId);if(restored)focus(restored);return}
   if(button.dataset.navigatorAction==='stage'){focus(p);return}
   if(button.dataset.navigatorAction==='upload')await root.openContextualUpload(currentId,{eventId:p.last_event_id,eventIds:p.event_ids,stage:p.current?.code||'',years:p.years,year:p.years.length===1?p.years[0]:'',path:{CF:'control',RPC:'rpc',DIC:'dic',CONTENTIEUX:'contentieux'}[p.type]||''});
  }catch(error){root.toast(error.message)}
 });
})(typeof window!=='undefined'?window:globalThis);
