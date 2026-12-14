/* A shared territorial view; links describe common dossiers, never legal jurisdiction. */
(function(root){
 'use strict';
 const base=root.BIMapInteractions||(typeof require==='function'?require('./bi_map_interactions.js'):null);
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const norm=v=>String(v||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
 const known=v=>!!norm(v)&&!['a qualifier','non qualifie','non renseigne','non localise'].includes(norm(v));
 const money=v=>new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR',maximumFractionDigits:0}).format(Number(v)||0);
 const kinds={city:{label:'Villes',one:'Ville',field:'city',symbol:'●'},sie:{label:'SIE',one:'SIE',field:'sie',symbol:'■'},control:{label:'Directions',one:'Direction de contrôle',field:'control_direction',symbol:'◆'},tribunal:{label:'TA / CAA',one:'Juridiction',field:'tribunal',symbol:'▲'}};
 const preference='ipbox_map_layers_v1';
 let choices={},last=null,focused='',tooltip=null,tipTarget=null;
 try{if(root.document)choices=JSON.parse(root.localStorage?.getItem(preference)||'{}')||{}}catch{}
 function layerDefaults(region,overrides={}){
  const values={city:!!region,sie:!!region,control:false,tribunal:false};
  for(const kind of Object.keys(kinds))if(typeof overrides[kind]==='boolean')values[kind]=overrides[kind];
  return values;
 }
 function model(data){
  const groups=new Map(),edges=new Map(),seen=new Set();
  for(const [index,f] of (data?.families||[]).entries()){
   const id=String(f.family_id??f.id??index);if(seen.has(id))continue;seen.add(id);
   const keys=[];
   for(const [kind,info] of Object.entries(kinds)){
    const labels=new Set([f[info.field],...(kind==='tribunal'&&Array.isArray(f.tribunals_all)?f.tribunals_all:[])].map(v=>String(v||'').trim()).filter(known));
    for(const label of labels){
     // Keep the exact values accepted by the server's filters; coordinates alone are normalized.
     const region=String(f.region||'').trim(),key=JSON.stringify([kind,region,label]);
     if(!groups.has(key))groups.set(key,{key,kind,label,region,family_ids:[],families:0,tracked:0,active:0,secured:0,redressed:0,pdf:0});
     const e=groups.get(key);e.family_ids.push(id);e.families++;
     for(const n of ['tracked','active','secured','redressed'])e[n]+=Number(f[n])||0;
     if(f.has_pdf)e.pdf++;keys.push(key);
    }
   }
   for(let i=0;i<keys.length;i++)for(let j=i+1;j<keys.length;j++){
    if(groups.get(keys[i]).kind===groups.get(keys[j]).kind)continue;
    const key=JSON.stringify([keys[i],keys[j]]);
    if(!edges.has(key))edges.set(key,{source:keys[i],target:keys[j],family_ids:[]});
    edges.get(key).family_ids.push(id);
   }
  }
  return {entities:[...groups.values()].sort((a,b)=>a.label.localeCompare(b.label,'fr')),links:[...edges.values()]};
 }
 function entityPoint(entity,points,shapes){
  let name='';
  if(entity.kind==='city')name=Object.keys(points||{}).find(c=>norm(c)===norm(entity.label));
  else{
   const label=' '+norm(entity.label)+' ';
   name=Object.keys(points||{}).sort((a,b)=>b.length-a.length).find(c=>label.includes(' '+norm(c)+' '));
  }
  const point=points?.[name];
  if(!Array.isArray(point)||point.length!==2||!point.every(x=>Number.isFinite(Number(x))))return null;
  if(shapes&&(!shapes[entity.region]||!base.withinShape(point,shapes[entity.region].p)))return null;
  return point.map(Number);
 }
 function entityAnchor(entity,points,shapes){
  const point=entityPoint(entity,points,shapes);if(point)return {point,basis:'city'};
  const shape=entity.kind==='control'&&shapes?.[entity.region];
  if(!shape)return {point:null,basis:'unlocated'};
  const center=[shape.x??shape.box?.[0]+shape.box?.[2]/2,shape.y??shape.box?.[1]+shape.box?.[3]/2];
  return center.every(Number.isFinite)?{point:center,basis:'region'}:{point:null,basis:'unlocated'};
 }
 function directionLinks(m,points,shapes){
  const grouped=new Map(),links=[];
  for(const entity of m.entities.filter(e=>e.kind==='control'&&shapes?.[e.region])){
   if(!grouped.has(entity.label))grouped.set(entity.label,[]);grouped.get(entity.label).push(entity);
  }
  for(const entities of grouped.values()){
   const [first,...others]=entities;
   for(const other of others)if(other.region!==first.region)links.push({source:first.key,target:other.key,label:first.label,regions:[first.region,other.region]});
  }
  return links;
 }
 const locationLabel=entity=>entity.location_basis==='region'?'Repère régional · siège non localisé':entity.location_basis==='unlocated'?'Région à préciser':'Repère de ville';
 function markerName(entity){
  return entity.kind==='control'?entity.label.replace(/^Direction spécialisée de contrôle fiscal/,'Contrôle fiscal').replace(/^Pôle de contrôle et d[’']expertise/,'Pôle de contrôle'):entity.label;
 }
 function entityTooltip(entity){
  return `<strong>${E(entity.label)}</strong><dl><div><dt>Dossiers</dt><dd>${entity.families}</dd></div><div><dt>Enjeu suivi</dt><dd>${E(money(entity.tracked))}</dd></div><div><dt>Avec document</dt><dd>${entity.pdf} / ${entity.families}</dd></div></dl><small>${entity.kind==='control'?E(entity.region)+' · '+locationLabel(entity):entity.kind==='city'?'Ville':E(kinds[entity.kind].one)} · chiffres de ce repère</small>`;
 }
 function regionLabels(shapes,region='',scale=1){
  return Object.entries(shapes||{}).filter(([name])=>!region||region===name).map(([name,s])=>{
   const lines=[];let line='';
   for(const word of name.replace(/-/g,'- ').split(' ')){
    if(line.length+word.length>20&&line){lines.push(line.trim());line=''}line+=word+' ';
   }
   if(line)lines.push(line.trim());
   return `<text class="biRegionName" x="${s.x??s.box[0]+s.box[2]/2}" y="${s.y??s.box[1]+s.box[3]/2}" text-anchor="middle" style="font-size:${12*scale}px;stroke-width:${3*scale}px">${lines.map((l,i)=>`<tspan x="${s.x??s.box[0]+s.box[2]/2}" dy="${i?14*scale:-(lines.length-1)*7*scale}">${E(l.replace(/- /g,'-'))}</tspan>`).join('')}</text>`;
  }).join('');
 }
 function exploreAttributes(e){return `data-map-explore="${E(e.key)}"`}
 function symbol(kind,x,y,s){
  if(kind==='city')return `<circle cx="${x}" cy="${y}" r="${4*s}"/>`;
  if(kind==='sie')return `<rect x="${x-4*s}" y="${y-4*s}" width="${8*s}" height="${8*s}" rx="${s}"/>`;
  if(kind==='control')return `<path d="M${x} ${y-5*s}l${5*s} ${5*s}l${-5*s} ${5*s}l${-5*s} ${-5*s}Z"/>`;
  return `<path d="M${x} ${y-5*s}l${5*s} ${9*s}h${-10*s}Z"/>`;
 }
 function placement(entities,points,shapes,view){
  const s=view[2]/580,occupied=[],placed=[],regionalSlots=new Map();
  const ordered=[...entities].sort((a,b)=>(a.kind==='city'?0:1)-(b.kind==='city'?0:1)||a.label.localeCompare(b.label,'fr'));
  for(const entity of ordered){
   const location=entityAnchor(entity,points,shapes);let anchor=location.point;if(!anchor)continue;
   entity.location_basis=location.basis;
   if(entity.kind==='control'&&location.basis==='region'){
    const index=regionalSlots.get(entity.region)||0;regionalSlots.set(entity.region,index+1);
    const offset=[[0,0],[12,0],[-12,0],[0,12],[0,-12],[10,10],[-10,-10]][index%7];
    const candidate=[anchor[0]+offset[0]*s,anchor[1]+offset[1]*s];
    if(base.withinShape(candidate,shapes[entity.region].p))anchor=candidate;
   }
   const label=markerName(entity),name=label.length>36?label.slice(0,34)+'…':label;
   const width=Math.min(210,Math.max(22,name.length*6.1))*s,height=16*s;
   let position=null;
   for(const dy of [-7,-25,12,-43,30,-61,48,-79,66,-97,84,-115,102,-133,120]){
    for(const side of [1,-1]){
     const x=side>0?anchor[0]+11*s:anchor[0]-width-11*s,y=anchor[1]+dy*s;
     const box={left:x-6*s,right:x+width+4*s,top:y-height,bottom:y+4*s};
     if(box.left<view[0]+3*s||box.right>view[0]+view[2]-3*s||box.top<view[1]||box.bottom>view[1]+view[3])continue;
     if(occupied.some(b=>box.left<b.right&&box.right>b.left&&box.top<b.bottom&&box.bottom>b.top))continue;
     position={x,y,side};occupied.push(box);break;
    }
    if(position)break;
   }
   // Crowded entities retain a marker and an accessible full name in the directory.
   const fixed=entity.kind==='city'||entity.kind==='control';
   const x=fixed?anchor[0]:position?position.x-7*s:anchor[0]+({sie:7,tribunal:0}[entity.kind]||0)*s;
   const y=fixed?anchor[1]:position?position.y-4*s:anchor[1]+({sie:7,tribunal:-8}[entity.kind]||0)*s;
   placed.push({entity,anchor,x,y,label:position?{...position,name}:null});
  }
  return placed;
 }
 function regionCamera(shapes,region){
  const b=shapes?.[region]?.box;
  return b?[b[0]-b[2]*.15,b[1]-b[3]*.15,b[2]*1.3,b[3]*1.3]:[25,25,580,590];
 }
 function render(data,shapes,points,overrides=choices){
  const region=data.filters?.region||'',city=data.filters?.city||'',b=shapes[region]?.box;
  const baseView=regionCamera(shapes,region);
  let view=[...baseView];const center=city?entityPoint({kind:'city',label:city,region},points,shapes):null;
  if(city&&center)view=base.zoomBox(baseView,[center[0]-view[2]/2,center[1]-view[3]/2,view[2],view[3]],2);
  const layers=layerDefaults(region,overrides),m=model(data),visible=m.entities.filter(e=>layers[e.kind]),s=view[2]/580;
  const positions=placement(visible,points,shapes,view),byKey=new Map(positions.map(p=>[p.entity.key,p]));
  const mode=typeof state!=='undefined'?state.biMapMode:'tracked',max=Math.max(1,...(data.regions||[]).map(r=>Number(mode==='families'?r.families:r.amounts?.[mode])||0));
  const geometry=Object.entries(shapes).filter(([n])=>!region||n===region).map(([n,g])=>{
   const r=(data.regions||[]).find(r=>r.region===n),value=Number(mode==='families'?r?.families:r?.amounts?.[mode])||0;
   return `<g class="frRegion bi-l${value?Math.max(1,Math.ceil(4*value/max)):0}" data-bi-map-region="${E(n)}" data-action="bi-filter-region" data-region="${E(n)}" role="button" tabindex="0" aria-label="${E(n)}, explorer la région"><path d="${g.p}"/><title>${E(n)}</title></g>`;
  }).join('');
  const coverage=directionLinks(m,points,shapes).filter(l=>byKey.has(l.source)&&byKey.has(l.target));
  const coverageHtml=coverage.map(l=>{const a=byKey.get(l.source),b=byKey.get(l.target);return `<line class="biDependencyLine biDirectionCoverageLine" data-source="${E(l.source)}" data-target="${E(l.target)}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"><title>Même libellé · ${E(l.label)} · ${l.regions.map(E).join(' / ')}</title></line>`}).join('');
  const connections=(region?m.links.filter(l=>byKey.has(l.source)&&byKey.has(l.target)).map(l=>{
   const a=byKey.get(l.source),b=byKey.get(l.target);
   return `<line class="biDependencyLine" data-source="${E(l.source)}" data-target="${E(l.target)}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"/>`;
  }).join(''):'')+coverageHtml;
  const unlocated=visible.filter(e=>e.kind==='control'&&!byKey.has(e.key));
  unlocated.forEach(e=>e.location_basis='unlocated');
  const missingCities=visible.filter(e=>e.kind==='city'&&!byKey.has(e.key));
  const missingCityList=missingCities.length?`<details class="biUnlocatedDirections"><summary>Localisations à préciser · ${missingCities.length}</summary>${missingCities.map(e=>`<button type="button" class="btn secondary small" data-map-entity="${E(e.key)}" data-entity-kind="city" ${exploreAttributes(e)}>${E(e.label)} · ${e.families} dossier(s)</button>`).join('')}</details>`:'';
  const unlocatedHtml=unlocated.length?`<section class="biUnlocatedDirections" aria-label="Directions sans région identifiée"><b>Région à préciser</b><div>${unlocated.map(e=>`<button type="button" class="biUnlocatedMarker" data-direction-marker="true" data-map-entity="${E(e.key)}" data-entity-kind="control" data-location-basis="unlocated" data-map-focus="${E(e.key)}"><i aria-hidden="true">◆</i><span>${E(e.label)}</span><small>${e.families} dossier(s)</small></button>`).join('')}</div></section>`:'';
  const directionLegend=layers.control?`<div class="biDirectionLegend"><span><i class="biDirectionLegendPoint" aria-hidden="true">◆</i>${positions.filter(p=>p.entity.kind==='control').length} repère(s) · ${unlocated.length} à localiser</span><span><i class="biDirectionLegendDash" aria-hidden="true"></i>Même libellé dans plusieurs régions</span></div>`:'';
  const markers=positions.map(p=>{
   const e=p.entity,l=p.label;
   return `<g class="biEntityMarker ${e.kind==='city'?'biCityMarker':''}" data-map-entity="${E(e.key)}" data-entity-kind="${e.kind}" ${e.kind==='control'?'data-direction-marker="true"':''} data-location-basis="${e.location_basis}" data-region="${E(e.region)}" data-city="${e.kind==='city'?E(e.label):''}" ${e.kind==='control'?`data-map-focus="${E(e.key)}"`:exploreAttributes(e)} role="button" tabindex="0" aria-label="${E(e.label)} · ${kinds[e.kind].one} · ${e.families} dossier(s)">${e.kind!=='city'?`<line class="biAnchorLeader" x1="${p.anchor[0]}" y1="${p.anchor[1]}" x2="${p.x}" y2="${p.y}"/>`:''}<circle class="biEntityHit" cx="${p.x}" cy="${p.y}" r="${11*s}"/>${symbol(e.kind,p.x,p.y,s)}${l?`<line class="biEntityLeader" x1="${p.x}" y1="${p.y}" x2="${l.x}" y2="${l.y}"/><text class="biEntityName" x="${l.x}" y="${l.y}" style="font-size:${12*s}px;stroke-width:${3*s}px">${E(l.name)}</text>`:''}<title>${E(e.label)}</title></g>`;
  }).join('');
  const any=Object.values(layers).some(Boolean),k=data.kpis||{},zoomIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/></svg>';
  const directory=any?Object.entries(kinds).filter(([kind])=>layers[kind]).map(([kind,info])=>{
   const entities=visible.filter(e=>e.kind===kind);
   return `<section class="biDirectoryGroup"><h4><i class="biLayerSymbol ${kind}" aria-hidden="true">${info.symbol}</i>${info.label}<span>${entities.length}</span></h4>${entities.map(e=>`<button type="button" class="biEntityRow" data-map-entity="${E(e.key)}" data-entity-kind="${e.kind}" data-map-focus="${E(e.key)}"><span><b>${E(e.label)}</b><small>${e.kind==='control'?E(e.region)+' · '+locationLabel(e):entityPoint(e,points,shapes)?`${e.families} dossier(s)`:'Ville non localisée · '+e.families+' dossier(s)'}</small></span><em>${e.families}</em></button>`).join('')||'<p class="biDirectoryEmpty">Aucun organisme renseigné.</p>'}</section>`;
  }).join(''):`<section class="biDirectoryGroup"><h4>Régions</h4>${Object.keys(shapes).map(n=>{const r=(data.regions||[]).find(r=>r.region===n);return `<button class="biEntityRow" data-action="bi-filter-region" data-region="${E(n)}"><span><b>${E(n)}</b></span><em>${Number(r?.families)||0}</em></button>`}).join('')}</section>`;
  last={data,shapes,points,model:m};
  return `<section class="biGeoPanel biLayeredMap"><div class="biGeoHeader"><div>${region?'<button class="btn secondary small" data-action="bi-map-back-france">← France</button>':''}<h3>${E(city||region||'France · régions')}</h3></div><label class="biLayerColor">Colorer par <select id="biMapMode">${[['tracked','Enjeu suivi'],['families','Dossiers'],['active','Actif'],['secured','Sécurisé'],['redressed','Refusé / redressé']].map(([v,t])=>`<option value="${v}"${mode===v?' selected':''}>${t}</option>`).join('')}</select></label></div><div class="biGeoKpis">${[['Dossiers',k.families??data.families?.length??0],['Enjeu suivi',money(k.tracked)],['Sécurisé',money(k.secured)],['Avec document',k.pdf_families||0]].map(([l,v])=>`<div><small>${l}</small><b>${E(v)}</b></div>`).join('')}</div><div class="biMapLayerBar" role="group" aria-label="Éléments visibles sur la carte"><span>Couches</span>${Object.entries(kinds).map(([kind,info])=>`<label class="biMapLayerChoice ${kind}"><input type="checkbox" data-map-layer="${kind}" ${layers[kind]?'checked':''}><i class="biLayerSymbol ${kind}" aria-hidden="true">${info.symbol}</i><span>${info.label}</span></label>`).join('')}<button type="button" class="btn ghost small" data-map-regions>Régions seules</button></div><div class="biMapWorkspace"><div class="biMapCanvas"><div class="biMapZoomTools" role="group" aria-label="Zoom de la carte"><button type="button" data-map-zoom="in" aria-label="Zoomer">${zoomIcon}<span>+</span></button><button type="button" data-map-zoom="out" ${city&&center?'':'disabled'} aria-label="Dézoomer">${zoomIcon}<span>−</span></button><button type="button" data-map-zoom="reset">Recentrer</button><output class="biMapZoomLevel" aria-live="polite">${Math.round(580/view[2]*100)} %</output></div><div class="franceMap biFranceMap biGeographicMap"><svg viewBox="${view.join(' ')}" data-base-view="${baseView.join(' ')}" data-zoom-reference="580" data-region-focus="${E(region)}" class="${city&&center?'biMapMagnified':''}" role="group" tabindex="0" aria-label="${E(region?'Carte de '+region:'Carte de France, régions et organismes')}">${geometry}<g class="biRegionLabels"${any?' hidden':''}>${regionLabels(shapes,region,s)}</g><g class="biDependencies" aria-hidden="true">${connections}</g><g class="biEntityMarkers">${markers}</g></svg></div>${directionLegend}${missingCityList}${unlocatedHtml}<p class="biMapLocationNote">${visible.some(e=>e.kind!=='city')?(layers.control?'Directions : repères de ville ou de région, pas adresses exactes. Pointillés : même libellé dans plusieurs régions.':'Services : repères de ville, pas adresses exactes. Liens : dossiers en commun.'):'Les couleurs représentent le portefeuille affiché.'}</p></div><aside class="biMapDirectory" aria-label="Régions et repères du périmètre"><label class="biDirectorySearch"><span>Rechercher ${any?'un repère':'une région'}</span><input type="search" data-map-directory-search placeholder="${any?'Ville, SIE, direction, TA…':'Nom de région'}"></label><div class="biDirectoryResults">${directory}</div><div class="biMapEntityDetail" aria-live="polite"><b>Liens dans les dossiers</b><p>Choisissez un repère pour voir ses liens.</p></div></aside></div></section>`;
 }
 function details(entity,m){
  const links=m.links.filter(l=>l.source===entity.key||l.target===entity.key);
  const peers=entity.kind==='control'?m.entities.filter(e=>e.kind==='control'&&e.label===entity.label&&e.key!==entity.key):[];
  const regions=peers.length?`<h4>Même libellé · autres régions</h4>${peers.map(e=>`<button type="button" class="biEntityRelation" data-map-focus="${E(e.key)}"><span>${E(e.region||'Région à préciser')}</span><b>${e.families}</b></button>`).join('')}`:'';
  return `<div class="biEntityDetailHead"><span class="biLayerSymbol ${entity.kind}" aria-hidden="true">${kinds[entity.kind].symbol}</span><b>${E(entity.label)}</b><button type="button" class="btn ghost small" data-map-clear-focus aria-label="Revoir tous les repères" title="Revoir tous les repères">×</button></div><p>${entity.families} dossier(s) · ${E(money(entity.tracked))}</p>${entity.kind==='control'?`<p class="biEntityLocation">${E(entity.region)} · ${locationLabel(entity)}</p>`:''}<button type="button" class="btn secondary small" ${exploreAttributes(entity)}>Explorer ce périmètre →</button>${regions}<h4>Liens dans les dossiers</h4>${links.map(l=>{
   const other=m.entities.find(e=>e.key===(l.source===entity.key?l.target:l.source));
   return `<button type="button" class="biEntityRelation" data-map-focus="${E(other.key)}"><i class="biLayerSymbol ${other.kind}" aria-hidden="true">${kinds[other.kind].symbol}</i><span>${E(other.label)}</span><b>${l.family_ids.length}</b></button>`;
  }).join('')||'<p>Aucun lien renseigné dans ce périmètre.</p>'}`;
 }
 const api={model,entityPoint,entityAnchor,directionLinks,entityTooltip,regionLabels,regionCamera,render,layerDefaults};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.BIMapLayers=api;
 if(!root.document||!base)return;
 base.mapPanel=render;
 const doc=root.document,current=()=>typeof state!=='undefined'?state:root.state;
 function panel(){return doc.querySelector('.biLayeredMap')}
 function hideTip(){if(tooltip)tooltip.hidden=true;if(tipTarget)tipTarget.removeAttribute('aria-describedby');tipTarget=null}
 function highlight(key){
  const host=panel();if(!host||!last)return;
  const related=new Set([key]);
  for(const l of last.model.links)if(l.source===key||l.target===key){related.add(l.source);related.add(l.target)}
  const selected=last.model.entities.find(e=>e.key===key);
  if(selected?.kind==='control')for(const entity of last.model.entities)if(entity.kind==='control'&&entity.label===selected.label)related.add(entity.key);
  host.classList.toggle('biMapHasFocus',!!key);
  host.querySelectorAll('[data-map-entity]').forEach(n=>{n.classList.toggle('biEntityRelated',!!key&&related.has(n.dataset.mapEntity));n.classList.toggle('biEntitySelected',!!key&&n.dataset.mapEntity===key)});
  host.querySelectorAll('.biDependencyLine').forEach(n=>n.classList.toggle('biLinkActive',!!key&&(n.classList.contains('biDirectionCoverageLine')?related.has(n.dataset.source)&&related.has(n.dataset.target):n.dataset.source===key||n.dataset.target===key)));
 }
 function focusEntity(key){
  const entity=last?.model.entities.find(e=>e.key===key);if(!entity)return;
  focused=key;highlight(key);const host=panel();host.querySelector('.biMapEntityDetail').innerHTML=details(entity,last.model);
 }
 function rebuild(){
  const host=panel();if(!host||!last)return;
  const svg=host.querySelector('.biGeographicMap>svg'),view=svg.getAttribute('viewBox');
  const {data,shapes,points}=last;host.outerHTML=render(data,shapes,points);hideTip();
  const next=panel(),nextSvg=next.querySelector('.biGeographicMap>svg');nextSvg.setAttribute('viewBox',view);
  const b=nextSvg.dataset.baseView.split(' ').map(Number),v=view.split(' ').map(Number),ratio=b[2]/v[2];
  next.querySelector('.biMapZoomLevel').textContent=Math.round(580/v[2]*100)+' %';
  next.querySelector('[data-map-zoom="in"]').disabled=ratio>=7.99;next.querySelector('[data-map-zoom="out"]').disabled=ratio<=1.001;
  nextSvg.classList.toggle('biMapMagnified',ratio>1.001);if(focused)focusEntity(focused);
 }
 function save(){try{root.localStorage?.setItem(preference,JSON.stringify(choices))}catch{}}
 function position(event,node){
  if(!tooltip||tooltip.hidden||!node)return;
  const box=tooltip.getBoundingClientRect(),r=node.getBoundingClientRect(),p=base.clampTooltip({x:event.clientX??r.right,y:event.clientY??r.top},box,{width:root.innerWidth,height:root.innerHeight});
  tooltip.style.left=p.left+'px';tooltip.style.top=p.top+'px';
 }
 function showTip(node,event){
  if(event.pointerType==='touch'||!last)return;
  const entity=last.model.entities.find(e=>e.key===node.dataset.mapEntity);if(!entity)return;
  hideTip();if(!tooltip){tooltip=doc.createElement('div');tooltip.id='bi-entity-preview';tooltip.className='biRegionPreview';tooltip.setAttribute('role','tooltip');doc.body.append(tooltip)}
  tooltip.innerHTML=entityTooltip(entity)+base.procedureTooltip(last.data.families.filter(f=>entity.family_ids.includes(String(f.family_id||f.id))));tooltip.hidden=false;tipTarget=node;node.setAttribute('aria-describedby',tooltip.id);position(event,node);highlight(entity.key);
 }
 doc.addEventListener('change',event=>{const input=event.target.closest?.('[data-map-layer]');if(!input)return;choices[input.dataset.mapLayer]=input.checked;save();rebuild();panel()?.querySelector(`[data-map-layer="${input.dataset.mapLayer}"]`)?.focus()});
 doc.addEventListener('input',event=>{if(!event.target.matches?.('[data-map-directory-search]'))return;const q=norm(event.target.value);panel().querySelectorAll('.biEntityRow').forEach(b=>{b.hidden=!norm(b.textContent).includes(q)})});
 doc.addEventListener('pointerover',event=>{const node=event.target.closest?.('[data-map-entity]');if(node&&node!==event.relatedTarget?.closest?.('[data-map-entity]'))showTip(node,event)});
 doc.addEventListener('pointermove',event=>{if(tipTarget===event.target.closest?.('[data-map-entity]'))position(event,tipTarget)});
 doc.addEventListener('pointerout',event=>{if(tipTarget&&tipTarget===event.target.closest?.('[data-map-entity]')&&tipTarget!==event.relatedTarget?.closest?.('[data-map-entity]')){hideTip();highlight(focused)}});
 doc.addEventListener('focusin',event=>{const n=event.target.closest?.('[data-map-entity]');if(n)showTip(n,event)});
 doc.addEventListener('focusout',event=>{if(tipTarget===event.target.closest?.('[data-map-entity]')){hideTip();highlight(focused)}});
 doc.addEventListener('keydown',event=>{
  if(event.key==='Escape'){hideTip();highlight(focused);return}
  const node=event.target.closest?.('g[data-map-entity]');if(node&&['Enter',' '].includes(event.key)){event.preventDefault();event.stopPropagation();node.dispatchEvent(new root.MouseEvent('click',{bubbles:true}))}
 },true);
 doc.addEventListener('click',async event=>{
  if(event.target.closest?.('[data-map-clear-focus]')){focused='';hideTip();highlight('');panel().querySelector('.biMapEntityDetail').innerHTML='<b>Liens dans les dossiers</b><p>Choisissez un repère pour voir ses liens.</p>';panel().querySelector('[data-map-directory-search]')?.focus();return}
  if(event.target.closest?.('[data-map-regions]')){choices={city:false,sie:false,control:false,tribunal:false};save();focused='';rebuild();return}
  const focus=event.target.closest?.('[data-map-focus]');if(focus){hideTip();focusEntity(focus.dataset.mapFocus);return}
  const button=event.target.closest?.('[data-map-explore]');if(!button)return;
  const entity=last?.model.entities.find(e=>e.key===button.dataset.mapExplore);if(!entity)return;
  const st=current(),f={...st.biFilters};
  if(entity.kind==='city')st.biFilters=base.cityFilters(f,{city:entity.label,region:entity.region});
  else{
   if(entity.region&&entity.region!==f.region){f.region=entity.region;f.city='';f.sie='';f.control_direction='';f.tribunal=''}
   if(entity.kind==='sie'){f.city='';f.sie=entity.label}else f[kinds[entity.kind].field]=entity.label;
   st.biFilters=f;
  }
  focused=entity.key;hideTip();
  try{await (typeof renderBI==='function'?renderBI():root.renderBI());focusEntity(entity.key)}catch(error){if(typeof showPageError==='function')showPageError(error,'Chargement de la carte');else throw error}
 });
 root.addEventListener?.('scroll',hideTip,true);root.addEventListener?.('resize',hideTip);
})(typeof window!=='undefined'?window:globalThis);
