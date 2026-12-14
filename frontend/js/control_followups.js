/* RPC/DIC before a control: chronological observations, with explicit source limits. */
(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fold=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 const date=v=>/^\d{4}-\d{2}-\d{2}$/.test(v||'')?v.slice(8,10)+'/'+v.slice(5,7)+'/'+v.slice(0,4):'Date à préciser';
 const years=v=>Array.isArray(v)&&v.length?v.join(' · '):'Exercices à préciser';
 function selectItems(items,filters={}){
  const words=fold(filters.query).trim().split(/\s+/).filter(Boolean);
  return (items||[]).filter(x=>{
   if(filters.kind&&x.from_type!==filters.kind||filters.status&&x.status!==filters.status)return false;
   if(filters.scope==='shared'&&!x.shared_years?.length)return false;
   if(filters.scope==='different'&&(x.shared_years?.length||!x.from_years?.length||!x.to_years?.length))return false;
   const text=fold([x.company,x.from_type,x.from_date,x.to_date,...(x.from_years||[]),...(x.to_years||[])].join(' '));
   return words.every(word=>text.includes(word));
  });
 }
 function evidenceHtml(e){
  const did=Number(e.document_id),page=Number(e.page),role={earlier_request:'Demande antérieure',control_opening:'Ouverture du contrôle',explicit_link:'Lien entre les procédures'}[e.role]||'Source';
  const source=did>0?`<a href="/api/documents/${encodeURIComponent(did)}/file${page>0?'#page='+Math.floor(page):''}" target="_blank" rel="noopener">${E(e.filename||'Pièce source')}${page>0?' · p. '+Math.floor(page):''} ↗</a>`:`<span>Suivi structuré${e.source_name?' · '+E(e.source_name):''}</span>`;
  return `<li><b>${role}</b>${source}${e.quote?`<blockquote>${E(e.quote)}</blockquote>`:''}</li>`;
 }
 function itemsHtml(items=[]){
  return items.map(x=>{
   const explicit=x.status==='documented_link';
   const scope=x.shared_years?.length?'Exercices communs : '+years(x.shared_years):x.from_years?.length&&x.to_years?.length?'Exercices distincts ; la succession ne prouve pas un même différend.':'Exercices à préciser avant de rapprocher les procédures.';
   return `<article class="controlFollowupCard"><header><h3>${E(x.company||'Dossier')}</h3><span class="controlFollowupStatus${explicit?' documented':''}">${explicit?'Lien explicitement mentionné':'Succession chronologique à examiner'}</span></header><div class="controlFollowupSequence"><div><b>${E(x.from_type||'RPC / DIC')}</b><time>${E(date(x.from_date))}</time><small>${E(years(x.from_years))}</small></div><span aria-hidden="true">→</span><div><b>Contrôle fiscal</b><time>${E(date(x.to_date))}</time><small>${E(years(x.to_years))}</small></div></div><p class="controlFollowupScope">${E(scope)}</p>${x.explanation?`<p>${E(x.explanation)}</p>`:''}<footer>${x.family_id?`<button type="button" class="btn secondary small" data-action="open-family-tab" data-id="${E(x.family_id)}" data-tab="case">Ouvrir le parcours</button>`:''}<details><summary>Dates et sources du rapprochement</summary><ul>${(x.evidence||[]).map(evidenceHtml).join('')||'<li>Sources documentaires à compléter ; ne pas conclure à un déclenchement.</li>'}</ul></details></footer></article>`;
  }).join('')||'<p class="controlFollowupEmpty">Aucun enchaînement répondant à ces critères.</p>';
 }
 function bodyHtml(data){
  const s=data.summary||{};
  return `<header class="controlFollowupHeading"><h2>RPC / DIC suivies d’un contrôle fiscal</h2><p>${E(s.families??new Set((data.items||[]).map(x=>x.family_id)).size)} dossiers identifiés · ${E(s.links??data.items?.length??0)} enchaînements</p></header><p class="controlFollowupMethod">${E(data.method_note||'La succession des dates ne démontre pas qu’une déclaration ou une réclamation a provoqué le contrôle. Le lien n’est signalé comme explicite que lorsqu’une source le mentionne.')}</p><div class="controlFollowupFilters"><label>Dossier ou exercice<input type="search" data-followup-filter="query" placeholder="Société, année…"></label><label>Avant le contrôle<select data-followup-filter="kind"><option value="">RPC et DIC</option><option>RPC</option><option>DIC</option></select></label><label>Exercices<select data-followup-filter="scope"><option value="">Tous</option><option value="shared">Au moins un exercice commun</option><option value="different">Exercices distincts</option></select></label><label>Nature du lien<select data-followup-filter="status"><option value="">Toutes</option><option value="documented_link">Lien explicite</option><option value="chronological_followup">Succession chronologique</option></select></label></div><p data-followup-count role="status">${E(data.items?.length||0)} enchaînements affichés</p><div data-followup-results>${itemsHtml(data.items)}</div>`;
 }
 const api={itemsHtml,selectItems,bodyHtml};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;root.SIEGateControlFollowups=api;
 if(!root.document||!root.IPBox)return;
 const doc=root.document;let generation=0,inventory=null;
 api.open=async()=>{
  const n=++generation;root.modal(`<section class="controlFollowupsDialog" data-control-followups-dialog="${n}"><h2>RPC / DIC suivies d’un contrôle fiscal</h2><p role="status">Recherche des enchaînements…</p></section>`,true);
  try{
   const data=await root.API.call('/api/workspace/control-followups',{cacheTtl:15000,timeout:20000});
   const host=doc.querySelector(`[data-control-followups-dialog="${n}"]`);if(n!==generation||!host)return;
   inventory=data;host.innerHTML=bodyHtml(data);
  }catch(error){const host=doc.querySelector(`[data-control-followups-dialog="${n}"]`);if(n===generation&&host)host.innerHTML=`<h2>Enchaînements indisponibles</h2><p>${E(error.message)}</p><button type="button" class="btn" data-open-control-followups>Réessayer</button>`}
 };
 root.IPBox.extend('renderFamilyModal',function(next,f,...args){
  const result=next(f,...args),items=f.journeys?.control_followups||[];
  const pane=doc.querySelector('.moduleWorkspace .consultantTabPane[data-pane="case"]');
  if(!pane||!items.length)return result;
  pane.querySelector('.controlFollowupsFamily')?.remove();
  const section=doc.createElement('section');section.className='controlFollowupsFamily';
  section.innerHTML=`<h2>Un contrôle est observé après une RPC / DIC</h2><p class="controlFollowupMethod">Ces procédures restent distinctes. Les dates et les sources précisent ce qui peut être rapproché.</p>${itemsHtml(items.map(x=>({...x,family_id:f.id,company:f.company_display||f.company})))}<button type="button" class="btn secondary small" data-open-control-followups>Voir les autres dossiers concernés</button>`;
  const navigator=pane.querySelector('.processNavigator');if(navigator)navigator.after(section);else pane.prepend(section);
  return result;
 },{id:'control_followups',mode:'around'});
 function filter(event){
  const input=event.target.closest('[data-followup-filter]'),host=input?.closest('[data-control-followups-dialog]');if(!host||!inventory)return;
  const filters=Object.fromEntries([...host.querySelectorAll('[data-followup-filter]')].map(e=>[e.dataset.followupFilter,e.value]));
  const selected=selectItems(inventory.items,filters);host.querySelector('[data-followup-results]').innerHTML=itemsHtml(selected);host.querySelector('[data-followup-count]').textContent=selected.length+' enchaînements affichés';
 }
 doc.addEventListener('input',filter);doc.addEventListener('change',filter);
 doc.addEventListener('click',event=>{if(event.target.closest('[data-control-followups-dialog] [data-action="open-family-tab"]'))root.closeModal?.()},true);
 doc.addEventListener('click',event=>{if(event.target.closest('[data-open-control-followups]'))void api.open()});
})(typeof window!=='undefined'?window:globalThis);
