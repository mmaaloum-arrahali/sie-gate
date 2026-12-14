/* Activity sectors and rejection observations: pure views of the BI server projection. */
(function(root){
 'use strict';
 const E=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const N=value=>Number.isFinite(Number(value))?Math.max(0,Number(value)):0;
 const count=value=>Math.floor(N(value));
 const F=value=>new Intl.NumberFormat('fr-FR',{maximumFractionDigits:0}).format(N(value));
 const ids=values=>[...new Set((Array.isArray(values)?values:[]).map(String))];
 const palette=['#1d4ed8','#047857','#6d28d9','#0e7490','#b45309','#be123c','#4338ca','#3f6212','#a21caf','#9f1239','#334155','#115e59','#854d0e','#1e40af','#7e22ce','#9a3412','#166534','#0369a1'];
 const sectorCodes=['62','58','64','70','26','63','71','33','28','46','79','74','01','27','10','59','60','73'];
 const axes=[['technical','Technique'],['financial','Financier'],['procedural','Procédural']];
 const dossiers=n=>`${F(n)} dossier${n===1?'':'s'}`;
 const motifs=n=>`${F(n)} motif${n===1?'':'s'}`;
 const percent=(n,total)=>total?new Intl.NumberFormat('fr-FR',{maximumFractionDigits:1}).format(100*n/total)+' %':'0 %';
 function color(key){const index=sectorCodes.indexOf(String(key).split(':').pop());if(index>=0)return palette[index];let hash=2166136261;for(const c of String(key))hash=Math.imul(hash^c.charCodeAt(0),16777619)>>>0;return palette[hash%palette.length]}
 function catalogueLabel(version,code,kind,fallback){
  const rows=root.SIEGateReferenceData?.activities?.[version]?.[kind]||[];
  return rows.find(item=>item.code===code)?.label||fallback;
 }
 function model(data){
  const source=data?.sector_bi||{},summary=source.summary||{};
  const sectors=(source.sectors||[]).map(s=>({...s,key:String(s.key||''),label:String(catalogueLabel(s.version,s.code,'divisions',s.label)||'Activité à qualifier'),families:count(s.families),family_ids:ids(s.family_ids),color:color(s.key),activities:Array.isArray(s.activities)?s.activities.map(a=>({...a,label:catalogueLabel(s.version,a.code,'activities',a.label)})):[],regions:Array.isArray(s.regions)?s.regions:[]})).filter(s=>s.key&&s.families>0).sort((a,b)=>b.families-a.families||a.label.localeCompare(b.label,'fr'));
  const unknownIds=ids(source.unclassified_family_ids),unclassified=count(summary.unclassified??unknownIds.length),classified=count(summary.classified??sectors.reduce((s,x)=>s+x.families,0));
  return {sectors,unclassified_family_ids:unknownIds,summary:{families:count(summary.families??classified+unclassified),classified,unclassified,sectors:count(summary.sectors??sectors.length)}};
 }
 function sectorTiles(data){
  const m=model(data),items=m.sectors.map(s=>({...s}));
  if(m.summary.unclassified)items.push({key:'__unclassified__',label:'Activité à qualifier',families:m.summary.unclassified,family_ids:m.unclassified_family_ids,color:'#626f83',activities:[],regions:[],unclassified:true});
  items.sort((a,b)=>b.families-a.families||a.key.localeCompare(b.key));
  const tiles=[];
  // Balanced binary partition: every tile keeps exactly its share of the area.
  function partition(list,x,y,width,height){
   if(!list.length)return;
   if(list.length===1){tiles.push({...list[0],x,y,width,height});return}
   const sum=list.reduce((s,t)=>s+t.families,0);let index=1,first=list[0].families;
   while(index<list.length-1&&Math.abs(first+list[index].families-sum/2)<Math.abs(first-sum/2)){first+=list[index].families;index++}
   const share=first/sum;
   if(width>=height){partition(list.slice(0,index),x,y,width*share,height);partition(list.slice(index),x+width*share,y,width*(1-share),height)}
   else{partition(list.slice(0,index),x,y,width,height*share);partition(list.slice(index),x,y+height*share,width,height*(1-share))}
  }
  partition(items,0,0,100,100);return tiles;
 }
 const codeLabel=s=>s.code&&s.version?`${s.version} · ${s.code}`:s.code?String(s.code):'';
 function selectAttrs(s,region){return `data-action="bi-sector-select" data-sector="${E(s.key)}"${region!==undefined?` data-region="${E(region)}"`:''}`}
 function dossierButton(s){return `<button type="button" class="biSectorDossiers" data-action="bi-sector-dossiers" data-sector="${E(s.key)}" aria-label="Voir les ${E(dossiers(s.families))} : ${E(s.label)}">Dossiers <span aria-hidden="true">↗</span></button>`}
 function sectorIcon(s){
  const code=String(s.code||s.key?.split(':').pop()||'');
  const path=code==='62'||code==='63'?'<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8m-4-4v4M9 8l-3 3 3 3m6-6 3 3-3 3"/>':code==='58'||code==='59'||code==='60'?'<path d="M12 5v16M3 4l9 2 9-2v15l-9 2-9-2z"/>':code==='64'?'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v7c0 4 16 4 16 0V5M4 12v6c0 4 16 4 16 0v-6"/>':code==='01'?'<path d="M5 20C3 6 10 3 21 3c0 12-5 18-16 17zm0 0L17 7"/>':['26','27','28','33','10'].includes(code)?'<path d="M3 21V9l6 3V9l6 3V3h4l2 18zM7 16v2m5-2v2m5-2v2"/>':'<rect x="3" y="6" width="18" height="15" rx="2"/><path d="M8 6V3h8v3M3 12h18m-9 0v4"/>';
  return `<svg class="biSectorIcon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${path}</svg>`;
 }
 const compositionAttrs=s=>`data-action="bi-sector-composition" data-sector="${E(s.key)}"`;
 function mosaic(data,compact){
  const m=model(data),tiles=sectorTiles(data),selected=String(data?.filters?.sector||'');
  if(!tiles.length)return '<div class="biSectorEmpty">Aucun secteur d’activité dans ce périmètre.</div>';
  return `<div class="biSectorMosaic${compact?' is-compact':''}" role="group" aria-label="Carte des secteurs. La surface de chaque secteur représente son nombre de dossiers.">${tiles.map(s=>`<button type="button" class="biSectorTile${s.unclassified?' is-unclassified':''}" ${compositionAttrs(s)} aria-pressed="${selected===s.key}" aria-label="${E(s.label)} : ${E(dossiers(s.families))}, ${percent(s.families,m.summary.families)}. Voir les codes NAF complets et les dossiers de ce secteur." title="${E(s.label)}${codeLabel(s)?' · '+E(codeLabel(s)):''} — ${E(dossiers(s.families))} · ${percent(s.families,m.summary.families)}" data-small="${s.width*s.height<500}" style="--sector-color:${s.color};left:${s.x}%;top:${s.y}%;width:${s.width}%;height:${s.height}%"><span class="biSectorTileCode">${s.unclassified?"?":E(s.code||s.key.split(":").pop())}</span><span class="biSectorTileName">${E(s.label)}</span><b>${F(s.families)}</b><span class="biSectorTileShare">${percent(s.families,m.summary.families)}</span></button>`).join('')}</div>`;
 }
 function legend(data){
  const m=model(data),items=[...m.sectors];
  if(m.summary.unclassified)items.push({key:'__unclassified__',label:'Activité à qualifier',families:m.summary.unclassified,color:'#626f83',unclassified:true});
  const max=Math.max(1,...items.map(s=>s.families));
  return `<div class="biSectorLegend" aria-label="Secteurs et dossiers">${items.map(s=>`<div class="biSectorLegendRow${s.unclassified?' is-unclassified':''}" style="--sector-color:${s.color}"><button type="button" class="biSectorRank" ${compositionAttrs(s)} aria-pressed="${String(data?.filters?.sector||'')===s.key}"><span class="biSectorRankLabel">${sectorIcon(s)}<strong><span class="biSectorDivision">${s.unclassified?"À qualifier":E(s.code||s.key.split(":").pop())}</span>${E(s.label)}</strong></span><span class="biSectorRankMeta"><b>${F(s.families)}</b><small>${percent(s.families,m.summary.families)}</small></span><span class="biSectorRankTrack" aria-hidden="true"><i style="width:${100*s.families/max}%"></i></span>${codeLabel(s)?`<small class="biSectorCode">${E(codeLabel(s))}</small>`:''}</button>${dossierButton(s)}</div>`).join('')}</div>`;
 }
 function geography(m){
  const regions=[...new Set(m.sectors.flatMap(s=>s.regions.map(r=>String(r.region||'À qualifier'))))].sort((a,b)=>a.localeCompare(b,'fr'));
  if(!regions.length||!m.sectors.length)return '';
  const max=Math.max(1,...m.sectors.flatMap(s=>s.regions.map(r=>count(r.families))));
  return `<div class="biSectorGeography"><h3>Implantation des secteurs</h3><p>Nombre de dossiers par région et secteur. Les cellules vides ne contiennent aucun dossier.</p><div class="biSectorTableScroll" tabindex="0" role="region" aria-label="Tableau des secteurs par région"><table class="biSectorGeoTable"><thead><tr><th scope="col">Région</th>${m.sectors.map(s=>`<th scope="col"><span title="${E(s.label)}">${E(s.label)}</span></th>`).join('')}</tr></thead><tbody>${regions.map(region=>`<tr><th scope="row">${E(region)}</th>${m.sectors.map(s=>{const n=count(s.regions.find(r=>String(r.region||'À qualifier')===region)?.families);return `<td>${n?`<button type="button" ${selectAttrs(s,region)} style="--heat:${.08+.52*n/max}" title="${E(region)} : ${E(dossiers(n))} · ${E(s.label)}" aria-label="${E(region)} : ${E(dossiers(n))} · ${E(s.label)}">${F(n)}</button>`:'<span class="biSectorZero" aria-label="Aucun dossier">—</span>'}</td>`}).join('')}</tr>`).join('')}</tbody></table></div></div>`;
 }
 function details(m){
  if(!m.sectors.length)return '';
  return `<details class="biSectorDetails"><summary>Activités NAF et répartition régionale <span aria-hidden="true">⌄</span></summary><div class="biSectorDetailGrid">${m.sectors.map(s=>`<article><div class="biSectorDetailHead"><h3><i style="background:${s.color}" aria-hidden="true"></i>${E(s.label)}</h3><b>${E(dossiers(s.families))}</b></div>${codeLabel(s)?`<p class="biSectorCode">${E(codeLabel(s))}</p>`:''}<ul>${s.activities.map(a=>`<li><span>${a.code?`<small>${E(a.code)}</small> `:''}${E(a.label||'Activité à qualifier')}</span><b>${F(a.families)}</b></li>`).join('')||'<li><span>Aucune sous-activité renseignée.</span></li>'}</ul>${dossierButton(s)}</article>`).join('')}</div>${geography(m)}</details>`;
 }
 function previewHTML(data){
  if(!sectorTiles(data).length)return '';
  return `<section class="card"><div class="sectionHead"><h3>Secteurs d’activité</h3><button type="button" class="btn secondary small" data-action="bi-lens" data-lens="sectors">Voir les secteurs</button></div>${mosaic(data,true)}${legend(data)}</section>`;
 }
 function html(data){
  const m=model(data);
  return `<section class="section biSectorBI" aria-label="Cartographie des secteurs d’activité"><div class="biSectorHead"><div><span class="biSectorEyebrow">ACTIVITÉS DU PÉRIMÈTRE</span><h2>Carte des secteurs d’activité</h2><p>Chaque surface représente des dossiers. Choisissez un secteur pour explorer son périmètre.</p></div><div class="biSectorMetrics"><div><b>${F(m.summary.classified)}<small> / ${F(m.summary.families)}</small></b><span>dossiers classés</span></div><div><b>${F(m.summary.sectors)}</b><span>secteurs identifiés</span></div><div><b>${F(m.summary.unclassified)}</b><span>activités à qualifier</span></div></div></div><div class="biSectorLayout"><div class="biSectorMapPanel">${mosaic(data,false)}<p class="biSectorCaption">Surface = nombre de dossiers · couleurs = secteurs d’activité</p></div>${legend(data)}</div>${details(m)}</section>`;
 }
 function compositionHTML(data,key){
  const m=model(data),unknown=key==='__unclassified__',sector=m.sectors.find(s=>s.key===key);
  if(!unknown&&!sector)return '<div class="biSectorEmpty">Ce secteur n’est plus présent dans le périmètre affiché.</div>';
  const members=unknown?m.unclassified_family_ids:sector.family_ids;
  const groups=unknown?[]:sector.activities;
  const familyLink=f=>`<button type="button" class="biSectorMember" data-action="open-family-tab" data-id="${E(f.family_id??f.id)}" data-tab="documents">${E(f.company||'Dossier')} <span aria-hidden="true">↗</span></button>`;
  const memberRows=values=>{const wanted=new Set(ids(values));return (data?.families||[]).filter(f=>wanted.has(String(f.family_id??f.id))).map(familyLink).join('')||'<p>Les dossiers ne sont pas disponibles dans cette projection.</p>'};
  return `<section class="biSectorComposition"><span class="biSectorEyebrow">COMPOSITION DU SECTEUR · ${E(unknown?'Activité manquante':codeLabel(sector))}</span><h2>${E(unknown?'Activité à qualifier':sector.label)}</h2><p>${E(dossiers(members.length))} · ${unknown?'Codes NAF à compléter sur justificatifs.':groups.length+' code(s) NAF représenté(s) dans le périmètre affiché.'}</p>${groups.map(a=>`<details class="biSectorActivity" open><summary><code>${E(a.code)}</code><strong>${E(a.label||'Désignation à compléter')}</strong><b>${E(dossiers(a.families))}</b></summary><div class="biSectorMembers">${memberRows(a.family_ids)}</div></details>`).join('')}${unknown||!groups.length?`<div class="biSectorMembers">${memberRows(members)}</div>`:''}<button type="button" class="biSectorPreviewAction" data-action="bi-sector-apply" data-sector="${E(key)}">Filtrer la cartographie sur ce secteur →</button></section>`;
 }
 function matrixAttrs(row,label,dimension){return dimension==='sector'?`data-action="bi-sector-rejection-cell" data-sector="${E(row.key)}" data-axis="${E(label)}"`:`data-action="bi-rejection-cell" data-region="${E(row.region)}" data-axis="${E(label)}"`}
 function rowLabel(row,dimension){return dimension==='sector'?String(row.label||'Activité à qualifier'):String(row.region||'Région à qualifier')}
 function matrixCell(row,key,label,max,dimension){
  const n=count(row[key]),familyCount=ids(row[key+'_family_ids']).length;
  return `<button type="button" class="biRejectionCell ${key}" ${matrixAttrs(row,label,dimension)} style="--heat:${familyCount ? .08+.36*familyCount/max : 0}" aria-label="${E(rowLabel(row,dimension))} · ${E(label)} : ${E(dossiers(familyCount))} · ${E(motifs(n))}" title="${E(dossiers(familyCount))} · ${E(motifs(n))}"${n?'':' disabled'}><b>${F(familyCount)}</b><small>${E(motifs(n))}</small></button>`;
 }
 function matrixHTML(data,options){
  const dimension=options?.dimension==='sector'?'sector':'region',isSector=dimension==='sector',dimensionLabel=isSector?'secteur d’activité':'région';
  const matrix=(isSector?data?.rejection_sector_matrix:data?.rejection_region_matrix)||{},rows=matrix.rows||[],s=matrix.summary||{},total=count(s.total??rows.reduce((sum,r)=>sum+count(r.total),0)),unassigned=count(s.unassigned??rows.reduce((sum,r)=>sum+count(r.unassigned),0));
  const max=Math.max(1,...rows.flatMap(r=>axes.map(([key])=>ids(r[key+'_family_ids']).length)));
  const keys=[...axes.map(([key])=>key),'unassigned'];
  const distinct=(items,fields)=>new Set(items.flatMap(item=>fields.flatMap(key=>ids(item[key+'_family_ids'])))).size;
  return `<section class="section biRejectionMatrix${isSector?' by-sector':''}" aria-label="Matrice des motifs de rejet par ${dimensionLabel}"><div class="biSectorHead"><div><span class="biSectorEyebrow">OBSERVATIONS SUR PIÈCE</span><h2>Motifs de rejet par ${dimensionLabel}</h2><p>Technique, financier et procédural : ouvrez une cellule pour retrouver les faits et leurs sources.</p></div><div class="biRejectionScope"><b>${E(dossiers(distinct(rows,keys)))}</b><span>${E(motifs(total))}</span></div></div>${rows.length?`<div class="biRejectionTableWrap"><table class="biRejectionTable"><thead><tr><th scope="col">${isSector?'Secteur d’activité':'Région'}</th>${axes.map(([key,label])=>`<th scope="col" class="${key}"><i aria-hidden="true"></i>${label}</th>`).join('')}<th scope="col">Total<br><small>dossiers</small></th></tr></thead><tbody>${rows.map(r=>`<tr><th scope="row">${E(rowLabel(r,dimension))}</th>${axes.map(([key,label])=>`<td>${matrixCell(r,key,label,max,dimension)}</td>`).join('')}<td class="biRejectionTotal"><b>${F(distinct([r],keys))}</b>${count(r.unassigned)?`<small>dont ${F(r.unassigned)} à qualifier</small>`:''}</td></tr>`).join('')}</tbody><tfoot><tr><th scope="row">Dossiers distincts</th>${axes.map(([key])=>`<td>${F(distinct(rows,[key]))}</td>`).join('')}<td>${F(distinct(rows,keys))}</td></tr></tfoot></table></div>`:'<div class="biSectorEmpty">Aucun motif documenté dans ce périmètre.</div>'}<p class="biRejectionNote">Un motif appartient à un seul axe. Un dossier peut figurer dans plusieurs axes avec des motifs différents ; les nombres de dossiers ne s’additionnent pas. Le total inclut les motifs à qualifier.</p>${unassigned?`<div class="biRejectionUnassigned"><div><b>${E(motifs(unassigned))} à qualifier</b><p>L’objet du rejet reste à préciser sur pièce.</p></div><div>${rows.filter(r=>count(r.unassigned)).map(r=>`<button type="button" ${matrixAttrs(r,'À qualifier',dimension)}><span>${E(rowLabel(r,dimension))}</span><b>${F(r.unassigned)}</b><small>${E(dossiers(ids(r.unassigned_family_ids).length))}</small></button>`).join('')}</div></div>`:''}</section>`;
 }
 function sectorMatrixHTML(data){return matrixHTML(data,{dimension:'sector'})}
 function evidenceHTML(m,family,showLabel=true){
  const id=Number(m.id??m.motive_id),documents=(m.documents||[]).filter(d=>Number.isSafeInteger(Number(d.id))&&Number(d.id)>0),label=m.display_label||m.navigation?.display_label||m.source_category||m.category||'Motif à qualifier';
  return `<article class="biSectorEvidence">${showLabel?`<strong>${E(label)}</strong>`:''}${m.source_category&&m.source_category!==label?`<small>Libellé source : ${E(m.source_category)}</small>`:''}${m.submotive?`<p>${E(m.submotive)}</p>`:''}${m.fact?`<p>${E(m.fact)}</p>`:''}<div class="biSectorEvidenceActions">${m.pages?`<span>Pages : ${E(m.pages)}</span>`:''}${Number.isSafeInteger(id)&&id>0?`<button type="button" data-action="edit-motif" data-id="${id}" data-family="${E(family)}">Corriger le motif</button>`:''}${documents.map(d=>`<a href="/api/documents/${Number(d.id)}/file" target="_blank" rel="noopener noreferrer">${d.role==='context'?'Contexte · ':''}${E(d.filename||'Pièce source')} ↗</a>`).join('')}</div></article>`;
 }
 function groupedEvidence(items,fid){
  const groups=new Map();
  for(const m of items){const label=m.display_label||m.navigation?.display_label||m.source_category||m.category||'Motif à qualifier';
   if(!groups.has(label))groups.set(label,[]);groups.get(label).push(m);
  }
  return [...groups].map(([label,records])=>`<section><h4>${E(label)}</h4>${records.map(m=>evidenceHTML(m,fid,false)).join('')}</section>`).join('');
 }
 function activityLabel(activity){return activity&&typeof activity==='object'?[activity.label,activity.code,activity.version].filter(Boolean).join(' · '):String(activity||'')}
 function drilldownHTML(data,options){
  const o=options||{},familyIds=new Set(ids(o.family_ids)),motifIds=Array.isArray(o.motif_ids)?new Set(ids(o.motif_ids)):null,rows=(data?.families||[]).filter(f=>familyIds.has(String(f.family_id??f.id)));
  return `<section class="biSectorDrilldown"><span class="biSectorEyebrow">DOSSIERS ET PIÈCES SOURCES</span><h2>${E(o.title||'Dossiers du périmètre')}</h2><p class="biSectorCaption">${E(dossiers(rows.length))}${motifIds?' · observations sélectionnées':''}</p><div class="biSectorDrilldownList">${rows.map(f=>{const fid=f.family_id??f.id,evidence=(f.motif_evidence||[]).filter(m=>!motifIds||motifIds.has(String(m.id??m.motive_id)));return `<article class="biSectorDossier"><header><div><h3>${E(f.company||'Dossier')}</h3><p>${[activityLabel(f.activity),f.region,(f.years||[]).join(' · ')].filter(Boolean).map(E).join(' · ')}</p></div><button type="button" data-action="open-family-tab" data-id="${E(fid)}" data-tab="analysis">Ouvrir le dossier ↗</button></header>${groupedEvidence(evidence,fid)}${motifIds&&!evidence.length?'<p class="biSectorCaption">L’observation sélectionnée n’est pas disponible dans cette projection. Ouvrez le dossier pour consulter ses sources.</p>':''}</article>`}).join('')||'<div class="biSectorEmpty">Aucun dossier dans cette sélection.</div>'}</div></section>`;
 }
 const api={previewHTML,compositionHTML,html,matrixHTML,sectorMatrixHTML,drilldownHTML,model,sectorTiles};
 root.SIEGateSectorBI=api;
 if(typeof module==='object'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
