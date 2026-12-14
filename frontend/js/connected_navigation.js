/* Shared navigation and a deliberately limited, source-linked assistant context. */
(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fold=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 const years=v=>[...new Set(String(Array.isArray(v)?v.join(';'):v||'').match(/\b(?:19|20|21)\d{2}\b/g)||[])].sort();
 const singleYear=c=>c.years?.length===1?c.years[0]:'';
 const tabs=['overview','case','decisions','documents','analysis','quality'];
 const commands=[
  {view:'home',label:'Mon espace',description:'Vue d’ensemble et dossiers favoris',keywords:'accueil dashboard'},
  {view:'cases',label:'Portefeuille',description:'Tous les dossiers et leurs outils',keywords:'dossiers entreprises societes'},
  {view:'control',label:'Nouveau contrôle fiscal / DIC',description:'Dossier, exercices et pièces d’étape',keywords:'cf creation controle'},
  {view:'learning',label:'Préparer une RPC',description:'Réclamation, connaissances et apprentissages',keywords:'reclamation motifs'},
  {view:'import',label:'Dataroom',description:'Importer et affecter les documents',keywords:'upload pieces fichiers ocr'},
  {view:'sie',label:'Identifier un SIE',description:'Rechercher un service depuis une adresse',keywords:'ville proximite'},
  {view:'bi',label:'Cartographie',description:'Régions, villes, services et parcours',keywords:'carte france directions tribunal'},
  {view:'docs',label:'Guide utilisateur',description:'Retrouver les modes opératoires',keywords:'aide documentation'},
  {view:'quality',label:'Qualité des données',description:'Contrôle global de la dataroom',keywords:'qualite manager',privileged:true}
 ];
 function commandItems(families=[],query='',role='consultant'){
  const terms=fold(query).trim().split(/\s+/).filter(Boolean),match=text=>terms.every(t=>fold(text).includes(t));
  const tasks=commands.filter(c=>(!c.privileged||['manager','admin'].includes(role))&&match([c.label,c.description,c.keywords].join(' '))).map(c=>({...c,kind:'route'}));
  const list=families.filter(f=>match([f.company,f.siren,f.region,f.sie,f.inspector,f.group_name,f.activity?.code,f.activity?.label,f.activity?.sector].join(' '))).slice(0,terms.length?10:4).map(f=>({kind:'family',family_id:f.family_id,label:f.company||f.family_id,description:[f.region,f.sie].filter(Boolean).join(' · ')}));
  return [...tasks,...list].slice(0,14);
 }
 function makeContext(f=null,{view='home',actor='consultant',tab='overview',selected=null,year='',filters={},portfolio=null}={}){
  const wanted=years(year||portfolio?.filters?.year),scopedYears=wanted.length?wanted:selected?years(selected.years):years(f?.snapshot?.years||f?.years);
  const relevant=d=>!wanted.length||!years(d.fiscal_years).length||wanted.some(y=>years(d.fiscal_years).includes(y));
  const documents=(f?.documents||[]).filter(d=>(!selected||(selected.document_ids||[]).includes(Number(d.id)))&&relevant(d)).map(d=>({id:Number(d.id),case_id:String(d.case_id||''),filename:String(d.filename||'Pièce'),type:String(d.document_type||''),years:years(d.fiscal_years)})).filter(d=>Number.isSafeInteger(d.id)&&d.id>0);
  const validCases=new Set((f?.cases||[]).filter(c=>c.validated===true||Number(c.validated)===1).map(c=>String(c.id)));
  const motifs=(f?.motifs||[]).filter(m=>['confirmed','validated'].includes(m.human_status)&&validCases.has(String(m.case_id))&&documents.some(d=>d.case_id===String(m.case_id))).map(m=>({category:String(m.category||''),submotive:String(m.submotive||''),fact:String(m.fact||''),pages:String(m.pages||''),document_ids:documents.filter(d=>d.case_id===String(m.case_id)).map(d=>d.id)}));
  filters=portfolio?.filters||filters;
   const filtered=Object.fromEntries(Object.keys(filters).sort().filter(k=>['region','year','city','sie','sector','activity','inspector','control_direction','tribunal','procedure','outcome','axis','motif','amount_nature','queue','q'].includes(k)&&filters[k]).map(k=>[k,String(filters[k])]));
  const family_id=String(f?.id||f?.family_id||'');
  const relevantCases=(f?.cases||[]).filter(v=>(v.validated===true||Number(v.validated)===1)&&(!selected||documents.some(d=>String(v.id)===d.case_id)));
  const cities=[...new Map(relevantCases.filter(v=>v.service_city).map(v=>[fold(v.service_city),v.service_city])).values()];
  const c={version:1,scope_key:JSON.stringify([actor,family_id||view,selected?.key||'',scopedYears,filtered]),view,tab:tabs.includes(tab)?tab:'overview',family_id,company:String(f?.company_display||f?.company||''),years:scopedYears,region:String(f?.derived_region||f?.scope_resolution?.region||f?.region||''),sie:String(f?.derived_sie||f?.scope_resolution?.sie||f?.sie||''),inspector:String(f?.derived_inspector||f?.scope_resolution?.inspector||f?.inspector||''),process_key:selected?.key||'',processes:(selected?[selected]:f?.journeys?.processes||[]).filter(p=>!wanted.length||!years(p.years).length||wanted.some(y=>years(p.years).includes(y))).map(p=>({type:String(p.type||''),years:years(p.years)})),documents,motifs,filters:filtered};
  const scopedDocuments=new Set(documents.map(d=>d.id));
  c.piece_facts=(f?.piece_facts||[]).filter(x=>scopedDocuments.has(x.document_id));
  if(portfolio&&!family_id){c.family_ids=[...new Set((portfolio.family_ids||[]).filter(id=>typeof id==='string'))].sort();c.portfolio_count=c.family_ids.length;c.scope_key=JSON.stringify([c.scope_key,c.family_ids]);}
  c.sector=f?.naf_code?(f.naf_version||'NAFRev2')+':'+f.naf_code.slice(0,2):'';c.activity=f?.naf_code?(f.naf_version||'NAFRev2')+':'+f.naf_code:'';
  c.city=String(f?.manual_city||(cities.length===1?cities[0]:''));c.city_basis=f?.manual_city?'manual_family':c.city?'validated_case':'missing';
  const responsibility=root.SIEGateAssignments?.effective(f?.consultant_assignments||[],{process:selected?.key||''});c.consultant_in_charge=responsibility?.consultant_name||'';
  return c;
 }
 const api={commandItems,makeContext,singleYear};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.SIEGateNavigation=api;
 if(!root.document||!root.IPBox)return;
 const doc=root.document,st=()=>typeof state!=='undefined'?state:root.state,families=new Map();
 let request=0,origin=null,paletteItems=[];
 const actor=()=>API.profile().id||'consultant';
 const cacheKey=id=>JSON.stringify([actor(),id]);
 const familyId=()=>st().view==='family'?st().currentFamily:st().view==='learning'?doc.querySelector('[data-rpc-context="family_id"]')?.value||'':st().view==='control'?doc.querySelector('#missionIntakeForm [name="mode"]:checked')?.value==='existing'?doc.querySelector('#missionIntakeForm [name="family_id"]')?.value||'':'':st().view==='import'?st().importContext?.family_id||'':'';
 function context(){
  const id=familyId(),f=families.get(cacheKey(id)),view=st().view;
  const selected=view==='family'?root.IPBoxProcessNavigator?.selected(id):null;
  const biPending=view==='bi'&&(!st().biData||Object.keys(st().biFilters||{}).some(k=>String(st().biFilters[k]||'')!==String(st().biData.filters?.[k]||'')));
  const portfolio=(['home','research'].includes(view)||view==='cases'&&doc.querySelector('.workspaceArchitecture'))?root.WorkspaceDashboard?.selection?.():view==='bi'?{filters:st().biFilters||{},family_ids:(st().biData?.families||[]).map(f=>f.family_id)}:null;
  return {...makeContext(f,{view,actor:actor(),selected,tab:doc.querySelector('.consultantTabs [data-tab].active')?.dataset.tab,year:view==='learning'?doc.querySelector('[data-rpc-context="year"]')?.value||'':'',filters:view==='bi'?st().biFilters||{}:{},portfolio}),loading:!!id&&!f||biPending};
 }
 api.context=context;
 async function refresh({force=false}={}){
  const n=++request,id=familyId(),who=actor();
  if(force&&id)families.delete(cacheKey(id));
  if(id&&!families.has(cacheKey(id))){
   root.dispatchEvent(new CustomEvent('sie:context-change',{detail:context()}));
   try{const f=await API.call('/api/families/'+encodeURIComponent(id)+'/workspace',{cacheTtl:force?0:10000});if(n!==request||id!==familyId()||who!==actor())return;families.set(cacheKey(id),f)}
   catch(error){if(n===request)root.dispatchEvent(new CustomEvent('sie:context-error',{detail:{message:error.message}}));return}
  }
  if(n!==request)return;
  decorate();const c=context();root.dispatchEvent(new CustomEvent('sie:context-change',{detail:c}));
 }
 api.refresh=refresh;
 function closeMenu(){doc.querySelector('.sidebar')?.classList.remove('open')}
 function decorate(){
  doc.querySelectorAll('[data-connected-return]').forEach(b=>b.remove());
  doc.querySelectorAll('.sidebar [data-workspace-nav]').forEach(b=>b.classList.toggle('selected',b.dataset.workspaceNav===st().view));
  if(st().view==='family'){
   const f=families.get(cacheKey(st().currentFamily));if(!f)return;
   const frame=doc.querySelector('.missionFrame>strong');if(frame)frame.textContent=f.company_display||'Dossier';
   const header=doc.querySelector('.consultantCaseHeader');
   if(header&&!doc.querySelector('.connectedDossierActions'))header.insertAdjacentHTML('beforeend',`<nav class="connectedDossierActions" aria-label="Continuer avec ce dossier"><span>Continuer avec ce dossier</span><button type="button" data-connected-action="rpc">Préparer une RPC <i>↗</i></button><button type="button" data-connected-action="upload">Ajouter une pièce <i>＋</i></button><button type="button" data-connected-action="map">Voir sur la carte <i>↗</i></button><button type="button" data-assistant-open>DigiBot <i>✧</i></button></nav>`);
  }else if(origin&&origin.view===st().view){
   const host=doc.querySelector('.missionFrame')||doc.querySelector('#content .pageHead');
   if(host)host.insertAdjacentHTML('beforeend',`<button type="button" class="connectedReturn" data-connected-return>← ${E(origin.company)}${origin.year?' · '+E(origin.year):''}</button>`);
  }
 }
 async function go(action){
  const c=context();if(!c.family_id)return;
  const selected=root.IPBoxProcessNavigator?.selected(c.family_id);
  if(action==='upload'){await root.openContextualUpload(c.family_id,selected?{eventId:selected.last_event_id,eventIds:selected.event_ids,years:selected.years,year:singleYear(c),path:{CF:'control',DIC:'dic',RPC:'rpc',CONTENTIEUX:'contentieux'}[selected.type]||''}:{});return}
  origin={id:c.family_id,company:c.company,tab:c.tab,year:singleYear(c),view:action==='map'?'bi':'learning'};
  if(action==='rpc'){await root.WorkspaceMissions.openRPC({family_id:c.family_id,year:singleYear(c)});await refresh();return}
  if(action==='map'){
   st().biFilters=Object.fromEntries(Object.keys(st().biFilters||{}).map(k=>[k,'']));
   Object.assign(st().biFilters,{region:c.region,sie:c.sie,year:singleYear(c)});st().biLens='territories';
   await root.route('bi');
  }
 }
 api.go=go;
 function mount(){
  doc.querySelector('#profileButton')?.insertAdjacentHTML('beforebegin','<button type="button" class="connectedCommandButton" data-connected-command title="Navigation rapide · Ctrl+K" aria-label="Navigation rapide"><span aria-hidden="true">⌘</span><b>Aller à…</b></button>');
  doc.body.insertAdjacentHTML('beforeend',`<dialog class="connectedPalette" aria-labelledby="connectedPaletteTitle"><header><span class="connectedPaletteMark" aria-hidden="true">⌕</span><label><b id="connectedPaletteTitle">Où souhaitez-vous aller ?</b><input type="search" id="connectedPaletteInput" placeholder="Un dossier, une mission, un SIE…" autocomplete="off"></label><button type="button" data-connected-command-close aria-label="Fermer la navigation rapide">×</button></header><div class="connectedPaletteResults" role="region" aria-label="Destinations"></div><footer><span>↑ ↓ pour parcourir · Entrée pour ouvrir</span><kbd>Échap</kbd></footer></dialog>`);
 }
 mount();
 const palette=doc.querySelector('.connectedPalette'),paletteInput=doc.querySelector('#connectedPaletteInput');
 function drawPalette(){
  paletteItems=commandItems(st().worklist||[],paletteInput.value,API.profile().role);
  const q=paletteInput.value.trim();
  palette.querySelector('.connectedPaletteResults').innerHTML=paletteItems.map((item,i)=>`<button type="button" data-command-index="${i}"><i aria-hidden="true">${item.kind==='family'?'▤':'↗'}</i><span><b>${E(item.label)}</b><small>${E(item.description)}</small></span><em aria-hidden="true">↵</em></button>`).join('')+(q.length>=2?`<button type="button" class="connectedSearchAll" data-command-search>Rechercher « ${E(q)} » dans les dossiers, SIE et inspecteurs →</button>`:'')+(!paletteItems.length&&q.length<2?'<p>Aucune destination. Précisez votre recherche.</p>':'');
 }
 async function openPalette(){
  closeMenu();if(palette.open)return;doc.querySelector('#digibotAssistantDialog[open]')?.close();paletteInput.value='';drawPalette();palette.showModal();paletteInput.focus();
  const n=++paletteRequest;
  try{const list=await API.call('/api/worklist',{cacheTtl:15000});if(n!==paletteRequest||!palette.open)return;st().worklist=list;drawPalette()}catch{if(palette.open)root.toast?.('Les missions restent accessibles ; la liste des dossiers n’a pas pu être actualisée.')}
 }
 let paletteRequest=0;
 api.openPalette=openPalette;
 paletteInput.addEventListener('input',drawPalette);
 palette.addEventListener('click',event=>{
  if(event.target===palette||event.target.closest('[data-connected-command-close]')){palette.close();return}
  const item=event.target.closest('[data-command-index]');
  if(item){const destination=paletteItems[Number(item.dataset.commandIndex)];palette.close();if(destination.kind==='family')void root.openFamily(destination.family_id);else void root.route(destination.view);return}
  if(event.target.closest('[data-command-search]')){const q=paletteInput.value;palette.close();void root.searchGlobal(q)}
 });
 palette.addEventListener('keydown',event=>{
  const buttons=[...palette.querySelectorAll('.connectedPaletteResults button')],i=buttons.indexOf(doc.activeElement);
  if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();buttons[(i+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length]?.focus()}
  if(event.key==='Enter'&&doc.activeElement===paletteInput){event.preventDefault();buttons[0]?.click()}
 });
 root.addEventListener('keydown',event=>{
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();event.stopImmediatePropagation();void openPalette();return}
  if(palette.open&&['Tab','Escape'].includes(event.key)){
   event.stopImmediatePropagation();
   if(event.key==='Tab'){const list=[...palette.querySelectorAll('button:not(:disabled),input')].filter(e=>e.getClientRects().length),first=list[0],last=list.at(-1);if(event.shiftKey&&doc.activeElement===first){event.preventDefault();last?.focus()}else if(!event.shiftKey&&doc.activeElement===last){event.preventDefault();first?.focus()}}
  }
 },true);
 root.IPBox.extend('renderFamilyModal',function(next,f,...args){const out=next(f,...args);if(st().view==='family'&&st().currentFamily===f.id){families.set(cacheKey(f.id),f);void refresh()}return out},{id:'connected_navigation',mode:'around'});
 root.IPBox.extend('route',async function(next,...args){const result=await next(...args);await refresh();return result},{id:'connected_navigation',mode:'around'});
 doc.addEventListener('click',event=>{
  if(event.target.closest('[data-connected-command]')){void openPalette();return}
  if(event.target.closest('.sidebar [data-workspace-nav]'))closeMenu();
  const action=event.target.closest('[data-connected-action]');if(action)void go(action.dataset.connectedAction).catch(error=>root.toast?.(error.message));
  if(event.target.closest('[data-connected-return]')&&origin){const from=origin;void root.openFamily(from.id,from.tab);return}
  if(event.target.closest('[data-action="family-tab"]'))queueMicrotask(()=>void refresh());
  if(event.target.closest('[data-workspace-queue],[data-workspace-reset],[data-workspace-process],[data-workspace-favorite],[data-workspace-clear]'))queueMicrotask(()=>void refresh());
 });
 doc.addEventListener('change',event=>{if(event.target.matches('[data-navigator-select],[data-navigator-filter],[data-rpc-context],[data-workspace-filter],#missionIntakeForm [name="family_id"],#missionIntakeForm [name="mode"]'))queueMicrotask(()=>void refresh())});
 let searchRefresh;doc.addEventListener('input',event=>{if(event.target.matches('[data-workspace-filter="query"]')){clearTimeout(searchRefresh);searchRefresh=setTimeout(()=>void refresh(),250)}});
 root.addEventListener('sie:assistant-request-context',()=>void refresh());
 root.addEventListener('ipbox:data-change',()=>{families.clear();request++;void refresh({force:true})});
 const content=doc.querySelector('#content');if(content)new MutationObserver(()=>queueMicrotask(()=>void refresh())).observe(content,{childList:true});
})(typeof window!=='undefined'?window:globalThis);
