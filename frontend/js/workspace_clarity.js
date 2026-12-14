/* Present a short decision path; keep secondary evidence accessible on demand. */
(()=>{'use strict';
const e=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

IPBox.extend('openActorDetail',async function(next,kind,value){
  await next(kind,value);
  const body=document.querySelector('#modalBody');if(!body||!body.querySelector('.actorDetailHead'))return;
  const header=body.querySelector('.actorDetailHead');
  if(state.currentFamily && state.view==='family'){
    const back=document.createElement('button');back.className='btn secondary small actorReturnToDossier';
    back.dataset.action='open-family';back.dataset.id=state.currentFamily;back.textContent='← Revenir au dossier en cours';
    header.prepend(back);
  }
  // Historical aliases are already available from the API. Do not repeat the
  // same SIE as a map chip immediately below its own title.
  if(kind==='sie'){
    const ctx=body.querySelector('.actorContext');
    if(ctx){const spans=[...ctx.querySelectorAll(':scope > span')];for(const s of spans)if(/^SIE\s*\/\s*services/i.test(s.textContent.trim()))s.remove();if(!ctx.textContent.trim())ctx.remove();}
  }
  const quick=body.querySelector('.actorQuickAccess');
  if(quick&&header){header.after(quick);quick.classList.add('compactQuickAccess')}
  const kpis=body.querySelector('.actorDetailKpis');
  if(kpis&&kpis.children.length>3){
    const extra=document.createElement('details');extra.className='compactMore';extra.innerHTML='<summary>Autres indicateurs financiers et de qualité</summary>';
    const grid=document.createElement('div');grid.className='actorDetailKpis actorDetailKpisWide';
    [...kpis.children].slice(3).forEach(n=>grid.append(n));extra.append(grid);kpis.after(extra)
  }
  // Full analyses are secondary. Nothing is discarded: one click expands them.
  for(const section of [...body.querySelectorAll('.actorProfileSection, .actorDetailHead ~ .section')]){
    if(section.id==='actorDossierAccess'||section.id==='actorDocumentAccess')continue;
    const head=section.querySelector('.sectionHead h3');if(!head)continue;
    const details=document.createElement('details');details.className='compactMore';
    const summary=document.createElement('summary');summary.textContent=head.textContent.trim();details.append(summary);
    section.before(details);details.append(section)
  }
},{id:'workspace_clarity',mode:'around'});

IPBox.extend('renderLearning',async function(next,...args){
  await next(...args);
  if(state.view!=='learning')return;
  const host=document.querySelector('#content .acceptanceSection');if(!host)return;
  try{
    const reg=state.globalFilters?.region||'';
    const data=await API.call('/api/knowledge/questions?region='+encodeURIComponent(reg),{cacheTtl:30000,timeout:15000});
    if(!host.isConnected)return;
    const panel=document.createElement('details');panel.className='compactMore requestDashboard';
    panel.innerHTML=`<summary>Questions DIC / CF · ${data.validated||0} validée(s), ${data.proposals||0} à examiner</summary>
      <p>${e(data.method_note||'')}</p>
      <div class="requestThemeTags">${(data.themes||[]).map(x=>`<span>${e(x.theme)} · ${e(x.scheme)} · ${x.families} dossier(s) validé(s)</span>`).join('')||'<span>Aucun apprentissage confirmé : les propositions restent à vérifier</span>'}</div>
      <div class="requestDashboardList">${(data.items||[]).slice(0,30).map(x=>`<article><div><b>${e(x.company)}</b><small>p.${x.page} · ${e(x.theme)} · ${e(x.scheme)}</small><p>${e(x.passage)}</p></div><div class="questionActionRow"><small>${e(x.validation)}</small><button class="btn secondary small" data-action="open-document-analysis" data-id="${Number(x.document_id)}">Pièce</button>${x.validation==='non validé'?`<button class="btn small" data-request-review="${e(x.signature)}" data-document="${Number(x.document_id)}" data-verdict="confirmed">Valider</button><button class="btn ghost small" data-request-review="${e(x.signature)}" data-document="${Number(x.document_id)}" data-verdict="dismissed">Écarter</button>`:''}</div></article>`).join('')}</div>
      ${(data.needs_reading||[]).length?`<p>${data.needs_reading.length} document(s) à lire manuellement (texte absent ou aucune demande complète détectée).</p>`:''}`;
    const h=host.querySelector('h3');if(h)h.before(panel);else host.prepend(panel);
  }catch{ /* The acceptance review remains usable without this diagnostic. */ }
},{id:'workspace_clarity',mode:'around'});
document.addEventListener('click',async ev=>{
 const b=ev.target.closest('[data-request-review]');if(!b)return;
 ev.preventDefault();ev.stopImmediatePropagation();
 const verdict=b.dataset.verdict||'',did=Number(b.dataset.document),signature=b.dataset.requestReview;
 const note=window.prompt(verdict==='confirmed'?'Justification et page vérifiée (12 caractères minimum)':'Pourquoi écarter cette question ? (12 caractères minimum)');
 if(note===null)return;
 if(note.trim().length<12){toast('La justification doit comporter au moins 12 caractères.');return}
 try{
  await API.call('/api/knowledge/questions/review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({document_id:did,signature,verdict,note}),cacheTtl:0});
  toast(verdict==='confirmed'?'Question confirmée et tracée':'Question écartée et tracée');
  await window.renderLearning();
 }catch(err){toast(err.message||'Enregistrement impossible')}
},true);
})();
