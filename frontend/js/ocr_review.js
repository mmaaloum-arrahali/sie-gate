(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 function qualityHtml(structured){
  const q=structured?.extraction_quality;if(!q)return '';
  return `<details class="ocrQualityReview"${q.review_pages?.length?' open':''}><summary>Lecture des pages · ${Number(q.pages_with_text)||0} / ${Number(q.page_count)||0} avec texte${q.review_pages?.length?' · '+q.review_pages.length+' à vérifier':''}</summary><div class="ocrPageReadings">${(q.pages||[]).map(p=>`<div class="ocrPageReading ${p.needs_review?'weak':''}"><b>Page ${Number(p.page)||0}</b><span>${p.mode==='native'?'Texte natif':'Lecture OCR'} · ${Number(p.characters)||0} caractères</span><small>${p.confidence!==null&&p.confidence!==undefined?'Indice de lecture '+Math.round(p.confidence*100)+' %':'Indice de lecture non mesuré'}${p.needs_review?' · vérifier la page':''}</small></div>`).join('')}</div></details>`;
 }
 function sourcesHtml(item,documentId,documentLink){
  if(!item.sources?.length)return '';
  return `<details class="ocrFieldSources"><summary>Passages source · ${item.sources.length}</summary>${item.sources.map(s=>`<div class="ocrFieldSource"><b>Page ${Number(s.page)||0}</b><p>${E(s.passage)}</p>${documentLink(documentId,String(s.page),'Voir la page')}</div>`).join('')}</details>`;
 }
 function financialHtml(structured,documentId,familyId,documentLink){
  const candidates=structured.financial_candidates||[];if(!candidates.length)return '';
  const groups=new Map();
  for(const candidate of candidates){const key=JSON.stringify([candidate.page,candidate.fiscal_year,candidate.amount,candidate.kind]);if(!groups.has(key))groups.set(key,{...candidate});else if((candidate.passage||'').length>(groups.get(key).passage||'').length)groups.get(key).passage=candidate.passage}
  const money=v=>new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR',maximumFractionDigits:2}).format(Number(v)||0);
  return `<section class="ocrFinancialReview"><div class="sectionHead mini"><div><h3>Montants détectés · à rapprocher</h3><p>Vérifiez la nature du montant et son exercice avant de l’inscrire dans le dossier.</p></div>${familyId?`<button type="button" class="btn secondary small" data-action="open-family-tab" data-id="${E(familyId)}" data-tab="decisions">Qualifier dans le dossier</button>`:''}</div>${[...groups.values()].map(c=>`<article><div><b>${E(money(c.amount))}</b><span>${E(c.fiscal_year||'Exercice à qualifier')}</span></div><small>${E(c.label||c.kind)}</small>${c.passage?`<p>${E(c.passage)}</p>`:''}${c.page?documentLink(documentId,String(c.page),'Voir la page'):''}</article>`).join('')}</section>`;
 }
 function retryHtml(analysis){
  if(!analysis.can_reread||analysis.review_status!=='auto'||analysis.validation_pack?.info_proposals?.some(p=>p.status==='human_reviewed')||analysis.proposals?.some(p=>p.status==='confirmed'||p.status==='rejected'))return '';
  return `<div class="ocrReread"><button type="button" class="btn secondary small" data-action="retry-document-analysis" data-id="${Number(analysis.document_id)}">Relancer la lecture du PDF</button><small>Recalcule les propositions non validées.</small></div>`;
 }
 const api={qualityHtml,sourcesHtml,financialHtml,retryHtml};if(typeof module!=='undefined'&&module.exports)module.exports=api;root.IPBoxOCRReview=api;
 function protectDraft(event){
  if(!event.target.closest?.('#modalBody'))return;
  if(event.type==='click'?!event.target.closest('[data-action="pick-passage"]'):!event.target.matches('input,textarea,select'))return;
  const button=root.document.querySelector('#modalBody .ocrReread [data-action="retry-document-analysis"]');
  if(button){button.disabled=true;button.title='Enregistrez vos corrections avant de relancer la lecture.'}
 }
 root.document?.addEventListener('input',protectDraft);
 root.document?.addEventListener('change',protectDraft);
 root.document?.addEventListener('click',protectDraft,true);
})(typeof window!=='undefined'?window:globalThis);
