(function(root){
 'use strict';if(!root.document||!root.IPBox)return;
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 root.IPBox.extend('renderBIBody',function(next,data){
  const result=next(data);if(state.biLens!=='motifs')return result;
  const items=(data.families||[]).filter(f=>state.biFilters.axis||state.biFilters.motif||f.learning||f.motif);
  const host=document.querySelector('#biAnalysisPanel');if(!host||host.querySelector('[data-bi-motif-sources]'))return result;
  const scope=[state.biFilters.region,state.biFilters.axis,state.biFilters.motif].filter(Boolean).join(' · ');
  host.insertAdjacentHTML('beforeend',`<section class="matrixDossierDetails"><header><div><h2>Dossiers concernés · ${items.length}</h2><p>${E(scope||'Dossiers avec motifs documentés dans le périmètre affiché')}</p></div><label><span>Rechercher dans ces dossiers</span><input type="search" data-matrix-search placeholder="Société, SIE…"></label></header><div class="matrixDossierRows">${items.map(f=>`<article data-matrix-family="${E(f.family_id)}"><div><b>${E(f.company)}</b><small>${E([f.region,f.sie,(f.years||[]).join(', ')].filter(Boolean).join(' · '))}</small><p>${E(f.motif||'Motifs à consulter dans les pièces')}</p></div><div><button type="button" class="btn secondary small" data-action="open-family" data-id="${E(f.family_id)}">Dossier</button><button type="button" class="btn secondary small" data-action="open-family-tab" data-id="${E(f.family_id)}" data-tab="analysis">Tous les motifs</button><button type="button" class="btn secondary small" data-action="open-family-tab" data-id="${E(f.family_id)}" data-tab="documents">Pièces</button></div></article>`).join('')||'<p>Aucun dossier avec ce motif dans le périmètre sélectionné.</p>'}</div></section>`);
  return result;
 },{id:'matrix_drilldown',mode:'around'});
 document.addEventListener('input',event=>{if(event.target.matches('[data-matrix-search]')){const q=event.target.value.toLocaleLowerCase('fr');event.target.closest('.matrixDossierDetails').querySelectorAll('[data-matrix-family]').forEach(r=>r.hidden=!r.textContent.toLocaleLowerCase('fr').includes(q))}});
})(typeof window!=='undefined'?window:globalThis);
