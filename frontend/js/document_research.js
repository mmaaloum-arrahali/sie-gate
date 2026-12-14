(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 function searchParams(query,c={},options={}){
  const params=new URLSearchParams({q:query,limit:'30',offset:String(options.offset||0)});
  if(options.all){params.set('scope','portfolio');return params}
  params.set('scope','selection');params.set('family_ids',(c.family_id?[c.family_id]:c.family_ids||[]).join(','));
  if(c.process_key){params.set('documents_scope','selection');params.set('document_ids',(c.documents||[]).map(d=>d.id).join(','))}
  if(c.years?.length===1)params.set('fiscal_year',c.years[0]);
  return params;
 }
 const workflowHtml=(c={},options={})=>{const disabled=c.loading||options.busy?' disabled':'';return `<button type="button" data-research-open${disabled}>Fouille documentaire</button><button type="button" data-research-facts${disabled}>Analyser les documents</button><button type="button" data-research-learning${disabled}>Apprentissages locaux</button>`};
 const api={searchParams,workflowHtml};if(typeof module!=='undefined'&&module.exports)module.exports=api;root.SIEGateResearch=api;
 if(!root.document)return;
 const doc=root.document,dialog=doc.querySelector('#digibotAssistantDialog');if(!dialog)return;
 const currentContext=()=>dialog.open&&root.SIEGateAssistant.context()?root.SIEGateAssistant.context():root.SIEGateNavigation.context();
 const drafts=new Map();let scope='',request=0,last=null;
 dialog.querySelector('.assistantSuggestions').insertAdjacentHTML('afterend',`<details class="documentResearchPanel"><summary>Rechercher dans les pièces</summary><form id="documentResearchForm"><label><span>Mots clés ou expression entre guillemets</span><input type="search" name="query" required minlength="2" maxlength="300" placeholder="Ex. NEXUS dépenses"></label><label class="researchScope"><input type="checkbox" name="all"> Tout le portefeuille</label><button type="submit">Rechercher</button></form><p data-research-status role="status" aria-live="polite"></p><div data-research-results></div><div class="researchPagination"></div></details>`);
 const form=doc.querySelector('#documentResearchForm'),panel=form.closest('details');
 function stateDraft(){return {query:form.elements.query.value,all:form.elements.all.checked}}
 async function search(offset=0){
  const c=currentContext(),who=API.profile().id,q=form.elements.query.value.trim(),all=form.elements.all.checked,n=++request;
  if(q.length<2){form.reportValidity();return}
  drafts.set(c.scope_key,stateDraft());form.querySelector('[type=submit]').disabled=true;panel.querySelector('[data-research-status]').textContent='Recherche dans les pages indexées…';
  try{
   const data=await API.call('/api/documents/search?'+searchParams(q,c,{all,offset}),{cacheTtl:0,timeout:30000});
   if(n!==request||currentContext().scope_key!==c.scope_key||API.profile().id!==who)return;
   last={data,query:q,all};
   panel.querySelector('[data-research-status]').textContent=`${data.total_matches} page(s) correspondante(s) · ${data.indexed_documents} document(s) indexé(s)${data.unindexed_documents?' · '+data.unindexed_documents+' à indexer':''}`;
   panel.querySelector('[data-research-results]').innerHTML=data.items.map(i=>`<article class="researchHit"><div><b>${E(i.company||'Dossier à préciser')}</b><small>${E(i.filename)} · page ${Number(i.page_no)} · ${i.review_status==='validated'?'Document validé':'Faits à vérifier'}</small></div><blockquote>${E(i.excerpt)}</blockquote><div><button type="button" data-research-page="${Number(i.document_id)}" data-page="${Number(i.page_no)}">Lire la page</button><button type="button" data-research-analyze="${Number(i.document_id)}">Analyser / corriger les faits</button><button type="button" data-research-family="${E(i.family_id)}">Dossier</button></div></article>`).join('')||'<p>Aucun passage correspondant. Essayez moins de mots clés, ou ouvrez les documents à indexer dans la bibliothèque.</p>';
   panel.querySelector('.researchPagination').innerHTML=`<button type="button" data-research-offset="${Math.max(0,data.offset-data.limit)}"${data.offset?'':' disabled'}>←</button><span>${data.total_matches?data.offset+1:0}–${data.offset+data.items.length} / ${data.total_matches}</span><button type="button" data-research-offset="${data.offset+data.limit}"${data.offset+data.limit<data.total_matches?'':' disabled'}>→</button>`;
  }catch(error){if(n===request){panel.querySelector('[data-research-status]').textContent=error.status===404?'Relancez SIE Gate pour activer la fouille documentaire.':error.message;panel.querySelector('[data-research-results]').innerHTML='';}}
  finally{if(n===request)form.querySelector('[type=submit]').disabled=false}
 }
 form.addEventListener('submit',event=>{event.preventDefault();void search()});
 form.addEventListener('input',()=>drafts.set(scope,stateDraft()));
 function contextChanged(event){
  event={detail:currentContext()};
  if(scope===event.detail.scope_key)return;scope=event.detail.scope_key;request++;last=null;
  const d=drafts.get(scope)||{query:'',all:false};form.elements.query.value=d.query;form.elements.all.checked=d.all;
  form.querySelector('[type=submit]').disabled=!!event.detail.loading;form.elements.query.disabled=!!event.detail.loading;panel.querySelector('[data-research-results]').innerHTML='';panel.querySelector('[data-research-status]').textContent='';panel.querySelector('.researchPagination').innerHTML='';
 }
 root.addEventListener('sie:context-change',contextChanged);root.addEventListener('sie:assistant-context-change',contextChanged);
 doc.addEventListener('click',event=>{
  const open=event.target.closest('[data-research-open]');if(open){panel.open=true;form.elements.query.focus();panel.scrollIntoView({block:'nearest'});return}
  const offset=event.target.closest('[data-research-offset]');if(offset&&last){void search(Number(offset.dataset.researchOffset));return}
  const facts=event.target.closest('[data-research-facts]');if(facts){const c=currentContext();dialog.close();root.modal(`<div class="eyebrow">Faits documentaires</div><h2>Analyser les pièces importées</h2><p>Ouvrez une pièce pour revoir les informations détectées, leurs passages sources et les corrections du consultant.</p><div class="researchDocumentPicker">${(c.documents||[]).map(d=>`<button type="button" class="btn secondary" data-action="open-document-analysis" data-id="${d.id}">${E(d.filename)} →</button>`).join('')||'<p>Aucune pièce dans ce périmètre.</p>'}</div><button type="button" class="btn secondary" data-workspace-nav="import">Actualiser la dataroom</button>`);return}
  if(event.target.closest('[data-research-learning]')){const c=currentContext();dialog.close();if(c.family_id)void root.openFamily(c.family_id,'analysis');else void root.route('learning');return}
  const page=event.target.closest('[data-research-page]'),analyze=event.target.closest('[data-research-analyze]'),family=event.target.closest('[data-research-family]');
  if(page){dialog.close();root.viewDocument(Number(page.dataset.researchPage),page.dataset.page)}
  if(analyze){dialog.close();void root.openDocumentAnalysis(Number(analyze.dataset.researchAnalyze)).catch(e=>root.toast(e.message))}
  if(family){dialog.close();void root.openFamily(family.dataset.researchFamily,'documents')}
 });
})(typeof window!=='undefined'?window:globalThis);
