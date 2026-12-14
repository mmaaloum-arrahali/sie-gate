/* Linked territory / sector exploration. Counts and drilldowns share source dossier IDs. */
(function(root){
 'use strict';
 const E=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const list=value=>Array.isArray(value)?value:[];
 const id=value=>value===null||value===undefined?'':String(value);
 const ids=values=>[...new Set(list(values).map(id).filter(Boolean))].sort();
 const F=value=>new Intl.NumberFormat('fr-FR',{maximumFractionDigits:0}).format(value);
 const dossiers=n=>`${F(n)} dossier${n===1?'':'s'}`;
 const regionOf=family=>String(family.region||'Non localisé');
 const sectorKey=value=>value==='unclassified'?'__unclassified__':String(value||'');
 const compare=(a,b)=>a.localeCompare(b,'fr');
 function familiesById(data){
  const rows=new Map();
  for(const family of list(data?.families)){const key=id(family?.family_id??family?.id);if(key&&!rows.has(key))rows.set(key,family)}
  return rows;
 }
 function model(data,options){
  const o=options||{},source=o.baseline||data||{},rows=familiesById(source),current=familiesById(data);
  const filters={...data?.filters,...o.filters},region=String(filters.region||''),sector=sectorKey(filters.sector),sectorMap=new Map(),regionMap=new Map();
  const validIds=values=>ids(values).filter(key=>rows.has(key));
  for(const [key,family] of rows){const name=regionOf(family);if(!regionMap.has(name))regionMap.set(name,[]);regionMap.get(name).push(key)}
  for(const item of list(source.sector_bi?.sectors)){
   const key=sectorKey(item?.key);if(!key)continue;
   const previous=sectorMap.get(key);
   sectorMap.set(key,{key,label:String(item.label||key),code:String(item.code||''),version:String(item.version||''),family_ids:validIds([...(previous?.family_ids||[]),...list(item.family_ids)])});
  }
  const unknown=validIds(source.sector_bi?.unclassified_family_ids);
  if(unknown.length||sector==='__unclassified__')sectorMap.set('__unclassified__',{key:'__unclassified__',label:'Activité à qualifier',code:'',version:'',family_ids:unknown});
  if(region&&!regionMap.has(region))regionMap.set(region,[]);
  if(sector&&!sectorMap.has(sector)){
   const option=list(source.filter_options?.sectors).find(item=>String(item.value??item.key)===sector);
   sectorMap.set(sector,{key:sector,label:String(option?.label||sector),code:String(option?.code||''),version:String(option?.version||''),family_ids:[]});
  }
  const regionIds=region?new Set(regionMap.get(region)||[]):null,sectorIds=sector?new Set(sectorMap.get(sector)?.family_ids||[]):null;
  const regions=[...regionMap].map(([name,values])=>{const all=ids(values),selected=sectorIds?all.filter(key=>sectorIds.has(key)):all;return {region:name,family_ids:selected,families:selected.length,baseline_families:all.length,selected:region===name}}).sort((a,b)=>compare(a.region,b.region));
  const sectors=[...sectorMap.values()].map(item=>{const selected=regionIds?item.family_ids.filter(key=>regionIds.has(key)):item.family_ids;return {...item,baseline_family_ids:item.family_ids,baseline_families:item.family_ids.length,family_ids:selected,families:selected.length,selected:sector===item.key}}).sort((a,b)=>b.baseline_families-a.baseline_families||compare(a.label,b.label)||compare(a.key,b.key));
  const cells=regions.flatMap(r=>{const all=new Set(regionMap.get(r.region)||[]);return sectors.map(s=>{const selected=s.baseline_family_ids.filter(key=>all.has(key));return {region:r.region,sector:s.key,family_ids:selected,families:selected.length,selected:region===r.region&&sector===s.key}})});
  const familyIds=[...rows.keys()].filter(key=>(!regionIds||regionIds.has(key))&&(!sectorIds||sectorIds.has(key))&&current.has(key)).sort();
  return {filters:{region,sector},regions,sectors,cells,family_ids:familyIds,families:familyIds.length,baseline_families:rows.size};
 }
 function selection(data,options){return model(data,options).family_ids}
 const regionAttrs=name=>`data-action="bi-cross-region" data-region="${E(name)}"`;
 const sectorAttrs=key=>`data-action="bi-cross-sector" data-sector="${E(key)}"`;
 function regionButton(r){return `<button type="button" ${regionAttrs(r.region)} aria-pressed="${r.selected}" title="${E(r.region)} · ${E(dossiers(r.families))}"><span>${E(r.region)}</span><b>${F(r.families)}</b></button>`}
 function mapHTML(m,shapes){
  const by=new Map(m.regions.map(r=>[r.region,r])),max=Math.max(1,...m.regions.map(r=>r.families));
  const paths=Object.entries(shapes).map(([name,g])=>{
   const r=by.get(name)||{region:name,families:0,selected:m.filters.region===name},level=r.families?Math.max(1,Math.ceil(4*r.families/max)):0;
   const x=Number(g.x),y=Number(g.y),coordinates=Number.isFinite(x)&&Number.isFinite(y);
   return `<g class="biCrossRegion heat-${level}${r.selected?' is-selected':''}" role="button" tabindex="0" ${regionAttrs(name)} data-a11y-enhanced="1" aria-pressed="${r.selected}" aria-label="${E(name)} · ${E(dossiers(r.families))}. ${r.selected?'Retirer le filtre région':'Filtrer cette région'}"><path d="${E(g.p)}"/><title>${E(name)} · ${E(dossiers(r.families))}</title>${coordinates?`<text x="${x}" y="${y+5}" text-anchor="middle" aria-hidden="true">${F(r.families)}</text>`:''}</g>`;
  }).join('');
  const outside=m.regions.filter(r=>!Object.hasOwn(shapes,r.region));
  return `<div class="biCrossMapPanel"><div class="biCrossPanelTitle"><span class="biCrossStep">1</span><div><h3>Choisir une région</h3><p>${m.filters.sector?'Dossiers du secteur sélectionné':'Dossiers de tous les secteurs'}</p></div></div>${paths?`<svg class="biCrossFrance" viewBox="25 25 580 590" role="group" aria-label="Filtrer directement sur la carte de France">${paths}</svg><div class="biCrossMapLegend"><span>0</span><i></i><span>${F(max)} dossiers</span></div>`:'<p class="biCrossMapUnavailable">Choisissez une région ci-dessous.</p>'}${outside.length?`<div class="biCrossOutside" aria-label="Régions sans polygone">${outside.map(regionButton).join('')}</div>`:''}${paths?`<details class="biCrossRegionList"><summary>Choisir une région dans la liste</summary><div>${m.regions.map(regionButton).join('')}</div></details>`:''}</div>`;
 }
 function sectorsHTML(m){
  const max=Math.max(1,...m.sectors.map(s=>s.families));
  return `<div class="biCrossSectorsPanel"><div class="biCrossPanelTitle"><span class="biCrossStep">2</span><div><h3>Choisir un secteur</h3><p>${m.filters.region?`Dossiers en ${E(m.filters.region)}`:'Dossiers dans toutes les régions'}</p></div></div><div class="biCrossSectorList" aria-label="Filtrer directement par secteur">${m.sectors.map(s=>`<button type="button" class="biCrossSector${s.selected?' is-selected':''}${s.key==='__unclassified__'?' is-unclassified':''}" ${sectorAttrs(s.key)} aria-pressed="${s.selected}" aria-label="${E(s.label)} · ${E(dossiers(s.families))}. ${s.selected?'Retirer le filtre secteur':'Filtrer ce secteur'}"><span class="biCrossSectorName">${E(s.label)}${s.code?`<small>${E([s.version,s.code].filter(Boolean).join(' · '))}</small>`:''}</span><b>${F(s.families)}</b><span class="biCrossSectorTrack" aria-hidden="true"><i style="width:${100*s.families/max}%"></i></span></button>`).join('')||'<p class="biCrossEmpty">Aucun secteur dans ce périmètre.</p>'}</div></div>`;
 }
 function matrixHTML(m){
  if(!m.regions.length||!m.sectors.length)return '';
  const max=Math.max(1,...m.cells.map(c=>c.families)),by=new Map(m.cells.map(c=>[JSON.stringify([c.region,c.sector]),c]));
  return `<div class="biCrossMatrixPanel"><div class="biCrossPanelTitle"><span class="biCrossStep">3</span><div><h3>Explorer les croisements</h3><p>Une cellule sélectionne la région et le secteur ensemble. Chaque nombre compte des dossiers distincts.</p></div></div><div class="biCrossTableScroll" tabindex="0" role="region" aria-label="Dossiers par région et secteur, tableau défilant"><table class="biCrossTable"><caption>Tous les croisements du périmètre, avant la sélection région et secteur</caption><thead><tr><th scope="col">Région × secteur</th>${m.sectors.map(s=>`<th scope="col" class="${s.selected?'is-selected':''}"><button type="button" ${sectorAttrs(s.key)} aria-pressed="${s.selected}">${E(s.label)}${s.code?`<small>${E(s.code)} · ${E(s.version)}</small>`:''}</button></th>`).join('')}</tr></thead><tbody>${m.regions.map(r=>`<tr class="${r.selected?'is-selected':''}"><th scope="row"><button type="button" ${regionAttrs(r.region)} aria-pressed="${r.selected}">${E(r.region)}</button></th>${m.sectors.map(s=>{const c=by.get(JSON.stringify([r.region,s.key]));return `<td class="${r.selected||s.selected?'is-in-scope':''}"><button type="button" class="biCrossCell${c.selected?' is-selected':''}${c.families?'':' is-zero'}" data-action="bi-cross-cell" data-region="${E(r.region)}" data-sector="${E(s.key)}" aria-pressed="${c.selected}" aria-label="${E(r.region)} · ${E(s.label)} · ${E(dossiers(c.families))}. Filtrer ce croisement" title="${E(r.region)} · ${E(s.label)} · ${E(dossiers(c.families))}" style="--cross-heat:${c.families ? .12+.38*c.families/max : 0}">${F(c.families)}</button></td>`}).join('')}</tr>`).join('')}</tbody></table></div><div class="biCrossMatrixLegend"><span><i></i>Intensité = nombre de dossiers</span><span>Les lignes et colonnes sélectionnées restent repérées.</span></div></div>`;
 }
 function html(data,options){
  const o=options||{},m=model(data,o),shapes=o.shapes||root.SIEFranceGeo?.regions||{},selectedSector=m.sectors.find(s=>s.selected),active=!!(m.filters.region||m.filters.sector);
  const chips=`<span class="biCrossChip"><small>Région</small><b>${E(m.filters.region||'Toutes les régions')}</b>${m.filters.region?'<button type="button" data-action="bi-cross-clear" data-dimension="region" aria-label="Retirer le filtre région">×</button>':''}</span><span class="biCrossTimes" aria-hidden="true">×</span><span class="biCrossChip"><small>Secteur</small><b>${E(selectedSector?.label||'Tous les secteurs')}</b>${m.filters.sector?'<button type="button" data-action="bi-cross-clear" data-dimension="sector" aria-label="Retirer le filtre secteur">×</button>':''}</span>`;
  return `<section class="section biTerritorySectorCross" aria-label="Exploration croisée des territoires et des secteurs"><div class="biCrossHead"><div><span class="biCrossEyebrow">EXPLORATION CROISÉE</span><h2>Où sont les dossiers de chaque secteur ?</h2><p>Cliquez sur la carte et les secteurs, ou choisissez directement leur intersection dans le tableau.</p></div><button type="button" class="biCrossReset" data-action="bi-cross-clear" data-dimension="all"${active?'':' disabled'}>Réinitialiser le croisement</button></div><div class="biCrossSelection">${chips}</div><div class="biCrossResult" role="status" aria-live="polite"><div><b>${F(m.families)}</b><span>${m.families===1?'dossier dans la sélection':'dossiers dans la sélection'}<small>${F(m.baseline_families)} dossiers avant ce croisement</small></span></div><button type="button" class="biCrossDossiers" data-action="bi-cross-dossiers" data-region="${E(m.filters.region)}" data-sector="${E(m.filters.sector)}"${m.families?'':' disabled'}>Voir les dossiers <span aria-hidden="true">↗</span></button></div>${!m.families?`<p class="biCrossEmpty" role="status">${active?'Aucun dossier dans ce croisement. Choisissez une autre région ou un autre secteur, ou retirez un filtre.':'Aucun dossier dans ce périmètre. Ajustez les filtres pour explorer les territoires et secteurs.'}</p>`:''}<div class="biCrossExplorers">${mapHTML(m,shapes)}${sectorsHTML(m)}</div><p class="biCrossHelp">La carte suit le secteur choisi ; les secteurs suivent la région choisie. Cliquez à nouveau sur une sélection pour la retirer. Les autres filtres du périmètre restent actifs.</p>${matrixHTML(m)}</section>`;
 }
 const api={model,selection,html};
 root.SIEGateTerritorySectorCross=api;
 if(typeof module==='object'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
