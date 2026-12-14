/* Regional previews and direct city selection use the current shared BI perimeter. */
(function(root){
 'use strict';
 const E=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const number=value=>Number.isFinite(Number(value))?Number(value):0;
 const normalized=value=>String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().toLocaleLowerCase('fr');
 const usable=value=>!!String(value||'').trim()&&!['a qualifier','non qualifie','non renseigne'].includes(normalized(value));
 const amount=value=>new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR',maximumFractionDigits:0}).format(number(value));
 const decimal=value=>new Intl.NumberFormat('fr-FR',{maximumFractionDigits:1}).format(number(value));
 const cityPreferenceKey='ipbox_bi_show_cities';
 let showCities=true;
 try{if(root.document)showCities=root.localStorage?.getItem(cityPreferenceKey)!=='0'}catch{}
 const citiesShown=()=>showCities;
 function cityToggle(){
  return `<label class="biCityVisibility"><input type="checkbox" role="switch" data-bi-map-cities-toggle aria-controls="bi-national-city-markers bi-national-city-picker"${showCities?' checked':''}><span class="biCityVisibilityTrack" aria-hidden="true"></span><span>Afficher les villes</span></label>`;
 }
 function uniqueFamilies(families){
  const seen=new Set();return (families||[]).filter((f,index)=>{const key=f.family_id??f.id??index;if(seen.has(key))return false;seen.add(key);return true});
 }
 function totals(families){
  const result={families:families.length,tracked:0,active:0,secured:0,redressed:0,pdf:0};
  for(const f of families){for(const key of ['tracked','active','secured','redressed'])result[key]+=number(f[key]);if(f.has_pdf)result.pdf++}
  result.coverage=result.families?Math.round(1000*result.pdf/result.families)/10:0;return result;
 }
 function regionSummary(data,region){
  const actual=(data?.regions||[]).find(r=>r.region===region);
  if(!actual)return {region,...totals(uniqueFamilies(data?.families).filter(f=>f.region===region))};
  const n=number(actual.families),pdf=number(actual.pdf_families),m=actual.amounts||{};
  return {region,families:n,tracked:number(m.tracked),active:number(m.active),secured:number(m.secured),redressed:number(m.redressed),pdf,
   coverage:actual.pdf_coverage==null?(n?Math.round(1000*pdf/n)/10:0):number(actual.pdf_coverage)};
 }
 function cityRows(data){
  const groups=new Map();
  for(const f of uniqueFamilies(data?.families)){
   if(!usable(f.city)||!usable(f.region))continue;
   const key=JSON.stringify([f.region,f.city]);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(f);
  }
  return [...groups.values()].map(items=>({city:items[0].city,region:items[0].region,...totals(items)}))
   .sort((a,b)=>a.city.localeCompare(b.city,'fr')||a.region.localeCompare(b.region,'fr'));
 }
 function cityPoint(city,points){
  const key=Object.keys(points||{}).find(name=>normalized(name)===normalized(city)),point=points?.[key];
  return Array.isArray(point)&&point.length===2&&point.every(n=>Number.isFinite(Number(n)))?point.map(Number):null;
 }
 function withinShape(point,path){
  const paths=String(path||'').split(/(?=M)/).filter(x=>x.trim());if(paths.length>1)return paths.some(p=>withinShape(point,p));
  const values=String(path||'').match(/-?\d+(?:\.\d+)?/g)?.map(Number)||[],polygon=[];
  for(let i=0;i+1<values.length;i+=2)polygon.push([values[i],values[i+1]]);
  if(polygon.length<3)return false;
  const [x,y]=point;let inside=false;
  for(let i=0,j=polygon.length-1;i<polygon.length;j=i++){
   const [xi,yi]=polygon[i],[xj,yj]=polygon[j];
   if((yi>y)!==(yj>y)&&x<(xj-xi)*(y-yi)/(yj-yi)+xi)inside=!inside;
  }
  return inside;
 }
 function cityMarkers(data,points,shapes,scale=1){
  const occupied=[];
  const markers=cityRows(data).map(row=>{
   const point=cityPoint(row.city,points);if(!point||(shapes&&!withinShape(point,shapes[row.region]?.p)))return '';
   const width=Math.max(18,row.city.length*6)*scale,height=14*scale;
   let label={x:point[0]+7*scale,y:point[1]-5*scale};
   search:for(const dy of [-5,-19,9,-33,23,-47,37,-61,51])for(const side of [1,-1]){
    const x=side===1?point[0]+7*scale:point[0]-width-7*scale,y=point[1]+dy*scale,box={left:x,top:y-height,right:x+width,bottom:y+3*scale};
    if(!occupied.some(b=>box.left<b.right+3*scale&&box.right>b.left-3*scale&&box.top<b.bottom+2*scale&&box.bottom>b.top-2*scale)){label={x,y};occupied.push(box);break search;}
   }
   return `<g class="biCityMarker" role="button" tabindex="${showCities?'0':'-1'}" aria-hidden="${!showCities}" data-a11y-enhanced="1" data-action="bi-map-select-city" data-region="${E(row.region)}" data-city="${E(row.city)}" aria-label="${E(row.city)} · ${E(row.region)} · ${row.families} dossier(s), choisir cette ville"><circle class="biCityMarkerHit" cx="${point[0]}" cy="${point[1]}" r="${11*scale}"/><circle cx="${point[0]}" cy="${point[1]}" r="${4*scale}"/><line class="biCityLeader" x1="${point[0]}" y1="${point[1]}" x2="${label.x}" y2="${label.y}"/><text class="biCityName" x="${label.x}" y="${label.y}" style="font-size:${11*scale}px;stroke-width:${3*scale}px">${E(row.city)}</text><title>${E(row.city)} · ${E(row.region)} · ${row.families} dossier(s)</title></g>`;
  }).join('');
  return `<g id="bi-national-city-markers" aria-hidden="${!showCities}"${showCities?'':' hidden'}>${markers}</g>`;
 }
 function mapPanel(data,shapes,points){
  const region=data.filters?.region||'',shape=shapes[region],box=shape?.box;
  let view=box?[box[0]-box[2]*.15,box[1]-box[3]*.15,box[2]*1.3,box[3]*1.3]:[25,25,580,590];
  const baseView=[...view],city=data.filters?.city||'',point=cityPoint(city,points);
  if(city&&point)view=zoomBox(baseView,[point[0]-view[2]/2,point[1]-view[3]/2,view[2],view[3]],2);
  const scale=view[2]/580,metric=data.kpis||{},mode=typeof state!=='undefined'?state.biMapMode:'tracked',max=Math.max(1,...(data.regions||[]).map(r=>number(mode==='families'?r.families:r.amounts?.[mode])));
  const modeControl=`<label>Colorer par <select id="biMapMode">${[['tracked','Enjeu suivi'],['families','Dossiers'],['active','Actif'],['secured','Sécurisé'],['redressed','Refusé / redressé']].map(([k,v])=>`<option value="${k}" ${mode===k?'selected':''}>${v}</option>`).join('')}</select></label>`;
  const geometry=Object.entries(shapes).filter(([name])=>!region||name===region).map(([name,s])=>`<g class="frRegion bi-l${Math.max(1,Math.ceil(4*number(mode==='families'?(data.regions||[]).find(r=>r.region===name)?.families:(data.regions||[]).find(r=>r.region===name)?.amounts?.[mode])/max))}" data-bi-map-region="${E(name)}" data-action="bi-filter-region" data-region="${E(name)}" role="button" tabindex="0" aria-label="${E(name)}"><path d="${s.p}"/></g>`).join('');
  const zoomIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/></svg>';
  return `<section class="biGeoPanel"><div class="biGeoHeader"><div>${region?'<button class="btn secondary small" data-action="bi-map-back-france">← France</button>':''}${city?`<button class="btn secondary small" data-action="bi-filter-region" data-region="${E(region)}">${E(region)}</button>`:''}<h3>${E(city||region||'France métropolitaine')}</h3></div>${modeControl}${cityToggle()}</div><div class="biGeoKpis">${[['Dossiers',metric.families||0],['Enjeu suivi',amount(metric.tracked)],['Sécurisé',amount(metric.secured)],['Documents',metric.pdf_families||0]].map(([label,value])=>`<div><small>${label}</small><b>${E(value)}</b></div>`).join('')}</div><div class="biMapZoomTools" role="group" aria-label="Zoom de la carte"><button type="button" data-map-zoom="in" aria-label="Zoomer">${zoomIcon}<span>+</span></button><button type="button" data-map-zoom="out" ${city&&point?'':'disabled'} aria-label="Dézoomer">${zoomIcon}<span>−</span></button><button type="button" data-map-zoom="reset">Recentrer</button><output class="biMapZoomLevel" aria-live="polite">${Math.round(baseView[2]/view[2]*100)} %</output></div><div class="franceMap biFranceMap biGeographicMap"><svg viewBox="${view.join(' ')}" data-base-view="${baseView.join(' ')}" class="${city&&point?'biMapMagnified':''}" role="group" tabindex="0" aria-label="${E(city?'Carte de '+city:region?'Carte de '+region:'Carte de France et villes')}">${geometry}${cityMarkers(data,points,shapes,scale)}</svg></div>${cityPicker(data)}</section>`;
 }
 function zoomBox(base,current,factor,anchor={x:.5,y:.5}){
  const width=Math.max(base[2]/8,Math.min(base[2],current[2]/factor)),height=width*base[3]/base[2];
  const clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));
  return [clamp(current[0]+current[2]*anchor.x-width*anchor.x,base[0],base[0]+base[2]-width),clamp(current[1]+current[3]*anchor.y-height*anchor.y,base[1],base[1]+base[3]-height),width,height];
 }
 function cityPicker(data){
  const visibility=`id="bi-national-city-picker" aria-hidden="${!showCities}"${showCities?'':' hidden'}`;
  const cities=cityRows(data);if(!cities.length)return `<p ${visibility} class="biNationalCitiesEmpty">Aucune ville qualifiée dans ce périmètre.</p>`;
  return `<section ${visibility} class="biNationalCities" aria-label="Choisir une ville dans toute la France"><div class="biNationalCitiesHead"><div><h3>Villes</h3></div><label><span>Rechercher une ville</span><input type="search" data-bi-map-city-search placeholder="Nom de ville ou de région" autocomplete="off"></label></div><div class="biNationalCityList">${cities.map(row=>`<button type="button" class="biNationalCity" data-bi-map-city-option data-action="bi-map-select-city" data-city="${E(row.city)}" data-region="${E(row.region)}"><span><b>${E(row.city)}</b><small>${E(row.region)}</small></span><em>${row.families} dossier${row.families>1?'s':''} · ${E(amount(row.tracked))}</em></button>`).join('')}</div><small class="biCitySearchCount" aria-live="polite">${cities.length} ville(s)</small></section>`;
 }
 function cityFilters(filters,choice){
  const changingRegion=filters.region!==choice.region;
  return {...filters,region:choice.region,city:choice.city,sie:'',...(changingRegion?{control_direction:'',tribunal:''}:{})};
 }
 function procedureTooltip(families){
  if(!families.length||families.some(f=>!Array.isArray(f.map_lanes)))return '';
  const lines=['CF','DIC','RPC','CONTENTIEUX'].map(key=>{
   const rows=families.filter(f=>f.map_lanes.includes(key));
   const values=rows.map(f=>f.procedure_amounts?.[key]).filter(Number.isFinite);
   const total=values.reduce((sum,v)=>sum+v,0);
   const money=values.length?amount(total):rows.length?'À chiffrer':amount(0);
   return `<div><dt>${key==='CONTENTIEUX'?'TA':key}</dt><dd>${rows.length} dossier${rows.length>1?'s':''} · ${money}${values.length&&values.length<rows.length?' (partiel)':''}</dd></div>`;
  });
  return '<dl>'+lines.join('')+'</dl><small>Enjeux rattachés à chaque procédure</small>';
 }
 function tooltipHtml(summary,city=''){
  return `<strong>${E(city||summary.region)}</strong><dl>${[['Dossiers',summary.families],['Enjeu suivi',amount(summary.tracked)],['Actif',amount(summary.active)],['Sécurisé',amount(summary.secured)],['Refusé / redressé',amount(summary.redressed)],['Documents',`${summary.pdf}/${summary.families} dossiers · ${decimal(summary.coverage)} %`]].map(([label,value])=>`<div><dt>${E(label)}</dt><dd>${E(value)}</dd></div>`).join('')}</dl><small>${city?'Cliquer pour ouvrir cette ville':'Cliquer pour explorer la région'}</small>`;
 }
 function clampTooltip(point,size,viewport){
  const gap=12,left=Math.max(gap,Math.min(number(point.x)+gap,viewport.width-size.width-gap));
  const y=number(point.y)+gap+size.height>viewport.height-gap?number(point.y)-size.height-gap:number(point.y)+gap;
  return {left,top:Math.max(gap,Math.min(y,viewport.height-size.height-gap))};
 }
 const api={procedureTooltip,regionSummary,cityRows,cityPoint,cityMarkers,cityPicker,cityFilters,tooltipHtml,clampTooltip,withinShape,cityToggle,citiesShown,mapPanel,zoomBox};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.BIMapInteractions=api;
 if(!root.document)return;
 const doc=root.document,getState=()=>typeof state!=='undefined'?state:root.state;
 let tip=null,trigger=null,previousDescription=null;
 const regionTarget=target=>target?.closest?.('[data-bi-map-region],g.biCityMarker');
 function hide(){
  if(tip)tip.hidden=true;
  if(trigger){if(previousDescription===null)trigger.removeAttribute('aria-describedby');else trigger.setAttribute('aria-describedby',previousDescription)}
  trigger=null;previousDescription=null;
 }
 function updateCityVisibility(shown){
  showCities=shown;
  try{root.localStorage?.setItem(cityPreferenceKey,shown?'1':'0')}catch{}
  doc.querySelectorAll('[data-bi-map-cities-toggle]').forEach(input=>{input.checked=shown});
  doc.querySelectorAll('#bi-national-city-markers,#bi-national-city-picker').forEach(node=>{node.toggleAttribute('hidden',!shown);node.setAttribute('aria-hidden',String(!shown))});
  doc.querySelectorAll('.biCityMarker').forEach(node=>{node.setAttribute('tabindex',shown?'0':'-1');node.setAttribute('aria-hidden',String(!shown))});
  if(!shown&&trigger?.dataset.city)hide();
 }
 function position(point){
  if(!tip||tip.hidden)return;
  const box=tip.getBoundingClientRect(),pos=clampTooltip(point,box,{width:root.innerWidth||doc.documentElement.clientWidth,height:root.innerHeight||doc.documentElement.clientHeight});
  tip.style.left=pos.left+'px';tip.style.top=pos.top+'px';
 }
 function show(node,event){
  if(!node||node.hasAttribute?.('data-map-entity')||event.pointerType==='touch')return;
  hide();if(!tip){tip=doc.createElement('div');tip.id='bi-region-preview';tip.className='biRegionPreview';tip.setAttribute('role','tooltip');doc.body.append(tip)}
  const current=getState(),city=node.dataset.city||'',region=node.dataset.biMapRegion||node.dataset.region;
  const summary=city?cityRows(current?.biData||{}).find(c=>c.city===city&&c.region===region):regionSummary(current?.biData||{},region);
  if(!summary)return;tip.innerHTML=tooltipHtml(summary,city)+procedureTooltip((current.biData.families||[]).filter(f=>f.region===region&&(!city||f.city===city)));tip.hidden=false;
  trigger=node;previousDescription=node.getAttribute('aria-describedby');node.setAttribute('aria-describedby',[previousDescription,tip.id].filter(Boolean).join(' '));
  const bounds=node.getBoundingClientRect();position(Number.isFinite(event.clientX)?{x:event.clientX,y:event.clientY}:{x:bounds.right,y:bounds.top});
 }
 doc.addEventListener('pointerover',event=>{const node=regionTarget(event.target);if(node&&node!==regionTarget(event.relatedTarget))show(node,event)});
 doc.addEventListener('pointermove',event=>{if(trigger===regionTarget(event.target))position({x:event.clientX,y:event.clientY})});
 doc.addEventListener('pointerout',event=>{if(trigger===regionTarget(event.target)&&trigger!==regionTarget(event.relatedTarget))hide()});
 doc.addEventListener('focusin',event=>show(regionTarget(event.target),event));
 doc.addEventListener('focusout',event=>{if(trigger===regionTarget(event.target))hide()});
 doc.addEventListener('keydown',event=>{
  if(event.key==='Escape'){hide();return}
  const target=event.target.closest?.('g[data-bi-map-region],g.biCityMarker');
  if(target&&!target.hasAttribute?.('data-map-entity')&&(event.key==='Enter'||event.key===' ')){
   event.preventDefault();event.stopPropagation();target.dispatchEvent(new root.MouseEvent('click',{bubbles:true,cancelable:true}));
  }
 },true);
 doc.addEventListener('click',async event=>{
  hide();const button=event.target.closest('[data-action="bi-map-select-city"]');if(!button)return;
  const current=getState(),choice=cityRows(current?.biData||{}).find(row=>row.city===button.dataset.city&&row.region===button.dataset.region);if(!choice)return;
  event.preventDefault();current.biFilters=cityFilters(current.biFilters||{},choice);
  try{await (typeof renderBI==='function'?renderBI():root.renderBI())}catch(error){if(typeof showPageError==='function')showPageError(error,'Chargement BI');else throw error}
 });
 doc.addEventListener('input',event=>{
  const input=event.target.closest?.('[data-bi-map-city-search]');if(!input)return;
  const section=input.closest('.biNationalCities'),query=normalized(input.value);let visible=0;
  section.querySelectorAll('[data-bi-map-city-option]').forEach(button=>{const match=normalized(button.dataset.city+' '+button.dataset.region).includes(query);button.hidden=!match;if(match)visible++});
  section.querySelector('.biCitySearchCount').textContent=`${visible} ville(s)`;
 });
 doc.addEventListener('change',event=>{const control=event.target.closest?.('[data-bi-map-cities-toggle]');if(control)updateCityVisibility(control.checked)});
 const numbers=value=>String(value).trim().split(/\s+/).map(Number);
 function setView(svg,view){
  svg.setAttribute('viewBox',view.join(' '));
  const panel=svg.closest('.biGeoPanel'),base=numbers(svg.dataset.baseView),ratio=base[2]/view[2];
  panel.querySelector('.biMapZoomLevel').textContent=Math.round(Number(svg.dataset.zoomReference||base[2])/view[2]*100)+' %';
  panel.querySelector('[data-map-zoom="in"]').disabled=ratio>=7.99;
  panel.querySelector('[data-map-zoom="out"]').disabled=ratio<=1.001;
  svg.classList.toggle('biMapMagnified',ratio>1.001);hide();
 }
 doc.addEventListener('click',event=>{
  const button=event.target.closest?.('[data-map-zoom]');if(!button)return;
  const svg=button.closest('.biGeoPanel').querySelector('.biGeographicMap>svg'),base=numbers(svg.dataset.baseView);
  setView(svg,button.dataset.mapZoom==='reset'?base:zoomBox(base,numbers(svg.getAttribute('viewBox')),button.dataset.mapZoom==='in'?1.4:1/1.4));
 });
 let drag=null,suppressClick=false;
 doc.addEventListener('pointerdown',event=>{
  const svg=event.target.closest?.('.biGeographicMap>svg');if(!svg||!svg.classList.contains('biMapMagnified')||event.pointerType!=='mouse'||event.button!==0)return;
  drag={svg,x:event.clientX,y:event.clientY,view:numbers(svg.getAttribute('viewBox')),moved:false};
 });
 doc.addEventListener('pointermove',event=>{if(!drag)return;const dx=event.clientX-drag.x,dy=event.clientY-drag.y;if(Math.hypot(dx,dy)<5&&!drag.moved)return;drag.moved=true;const base=numbers(drag.svg.dataset.baseView),v=drag.view,r=drag.svg.getBoundingClientRect(),unit=Math.max(v[2]/r.width,v[3]/r.height);setView(drag.svg,[Math.max(base[0],Math.min(base[0]+base[2]-v[2],v[0]-dx*unit)),Math.max(base[1],Math.min(base[1]+base[3]-v[3],v[1]-dy*unit)),v[2],v[3]]);event.preventDefault()});
 doc.addEventListener('pointerup',()=>{if(drag){suppressClick=drag.moved;drag=null;root.setTimeout(()=>suppressClick=false,0)}});
 doc.addEventListener('pointercancel',()=>{drag=null});
 doc.addEventListener('click',event=>{if(suppressClick&&event.target.closest?.('.biGeographicMap')){event.preventDefault();event.stopImmediatePropagation();suppressClick=false}},true);
 root.addEventListener?.('resize',hide);root.addEventListener?.('scroll',hide,true);
})(typeof window!=='undefined'?window:globalThis);
