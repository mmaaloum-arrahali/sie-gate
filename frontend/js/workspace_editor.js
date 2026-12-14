/* Dynamic family workspace: human edits never mutate imported source rows. */
(() => {
  'use strict';
  const api=(method,url,data)=>API.call(url,{method,body:JSON.stringify(data||{}),headers:{'Content-Type':'application/json'},cacheTtl:0});
  const esc2=s=>String(s??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  let editorFamily='';
  const root=()=>document.querySelector('#content .familyWorkspace');
  
  IPBox.extend('renderFamilyModal',function(next,f,...rest){
    const result=next(f,...rest),host=root();
    if(!host)return result;
    // The edit action lives with the year, milestone or comment it changes;
    // there is no second, competing global editor in the identity header.
    const pane=host.querySelector('[data-pane="case"]');
    if(pane){
      const section=document.createElement('section');
      section.className='caseCommentWorkspace';
      section.innerHTML=`<div class="caseCommentHead"><div><h3>Commentaires et corrections</h3><p>Modifier les commentaires ici, sans écraser les données d’origine.</p></div><button class="btn secondary small" type="button" data-editor-action="new-note" data-fid="${esc2(f.id)}">+ Ajouter</button></div><div class="caseCommentEntries" data-editor-comments="${esc2(f.id)}"><small>Chargement des commentaires…</small></div>`;
      const ref=pane.querySelector('.annualTrustView');
      if(ref)ref.after(section);else pane.appendChild(section);
      get(f.id).then(d=>{
        if(!section.isConnected)return;
        const box=section.querySelector('.caseCommentEntries');
        const notes=(d.notes||[]).map(note=>window.SIEComments.editorNote(note,f));
        window.SIEComments.mountStageNotes(host,f,d.notes);
        const historical=d.family?.user_comments?[`<article class="caseCommentItem"><div><b>Commentaire de dossier</b><p>${esc2(d.family.user_comments)}</p></div><button class="btn secondary small" data-editor-action="edit-family-comment" data-fid="${esc2(f.id)}">Modifier</button></article>`]:[];
        const seen=new Set();const source=(d.source_comments||[]).filter(x=>{const key=String(x.display_comment||'').trim().replace(/\s+/g,' ').toLowerCase();if(!key||seen.has(key))return false;seen.add(key);return true}).slice(0,15).map(x=>`<article class="caseCommentItem"><div><b>${API.profile().role==='admin'?'Suivi source':'Commentaire'} · ${esc2(x.fiscal_years||'exercice à préciser')}</b><p>${esc2(x.display_comment)}</p>${API.profile().role==='admin'?`<small>Texte source conservé · ${esc2(x.source_name||'')}</small>`:''}</div><button class="btn secondary small" data-editor-action="edit-source-comment" data-fid="${esc2(f.id)}" data-source="${Number(x.id)}">Corriger</button></article>`);
        box.innerHTML=[...notes,...historical,...source].join('')||'<p class="empty compact">Aucun commentaire pour ce dossier. Vous pouvez en ajouter un ici.</p>';
      }).catch(e=>{if(section.isConnected)section.querySelector('.caseCommentEntries').textContent='Commentaires indisponibles : '+e.message});
    }
    return result;
  },{id:'workspace_editor',mode:'around'});
  async function get(fid){const d=await API.call('/api/families/'+encodeURIComponent(fid)+'/editor',{cacheTtl:0});if(d.error)throw new Error(d.detail||d.error);return d;}
  async function open(fid){editorFamily=fid;const d=await get(fid);showEditor(d);}
  function amount(v){return v===null||v===undefined?'Non renseigné':Number(v).toLocaleString('fr-FR',{maximumFractionDigits:2})+' €';}
  function showEditor(d){
    const y=d.years||[],n=d.notes||[],fid=editorFamily;
    modal(`<div class="editorDialog"><div class="eyebrow">Édition de dossier · données humaines traçables</div><h2>${esc2(d.family?.company_display||'Dossier')}</h2>
      <p class="muted">Les données du suivi et les documents d’origine ne sont jamais effacés. Les exercices du suivi restent accessibles même sans chiffrage. Les corrections et les commentaires sont conservés avec leur provenance.</p>
      <section class="editorSection"><div class="editorSectionHeader"><h3>Exercices et enjeux</h3><button class="btn secondary small" data-editor-action="new-year">+ Ajouter une année</button></div>
      ${y.length?`<div class="editorYearList">${y.map(v=>`<div class="editorYear"><div><b>${esc2(v.fiscal_year)}</b><small>Gain d’IS réclamé : ${amount(v.is_gain_claimed)} · Résultat IP BOX : ${amount(v.ipbox_result)}</small><small>${esc2(v.source_label||'À documenter')}${!v.has_financial_row?' · AUCUN montant financier saisi':''}</small></div><div class="editorActions"><button class="btn secondary small" data-editor-action="edit-year" data-year="${esc2(v.fiscal_year)}">Modifier enjeux</button><button class="btn ghost small" data-editor-action="remove-year" data-year="${esc2(v.fiscal_year)}">Masquer</button></div></div>`).join('')}</div>`:'<p class="empty">Aucun exercice encore renseigné.</p>'}</section>
      <section class="editorSection"><div class="editorSectionHeader"><h3>Commentaires du consultant</h3><button class="btn secondary small" data-editor-action="new-note">+ Ajouter un commentaire</button></div>
      ${(n||[]).map(v=>`<article class="editorNote"><div><b>${esc2(v.fiscal_year||'Dossier entier')}</b><small>${esc2(v.author||'Consultant')} · ${esc2(v.updated_at||v.created_at||'')}</small></div><p>${esc2(v.text)}</p><div class="editorActions"><button class="btn ghost small" data-editor-action="edit-note" data-note="${v.id}">Modifier</button><button class="btn ghost small" data-editor-action="remove-note" data-note="${v.id}">Supprimer</button></div></article>`).join('')||'<p class="empty">Aucun commentaire utilisateur enregistré.</p>'}
      ${d.family?.user_comments?`<div class="editorNote"><b>Commentaire de dossier</b><p>${esc2(d.family.user_comments)}</p><button class="btn secondary small" data-editor-action="edit-family-comment">Modifier</button></div>`:''}${(d.source_comments||[]).filter(v=>v.display_comment).slice(0,30).map(v=>`<div class="editorNote"><b>Source · ${esc2(v.fiscal_years||'Exercice à préciser')}</b><p>${esc2(v.display_comment)}</p><button class="btn secondary small" data-editor-action="edit-source-comment" data-source="${v.id}">Corriger sans écraser la source</button></div>`).join('')}</section>
      <div class="formActions"><button class="btn" data-editor-action="finish">Revenir au dossier</button></div></div>`,true);
  }
  async function noteForm(id){const d=await get(editorFamily);const n=(d.notes||[]).find(v=>String(v.id)===String(id))||{};
    const pdf=window.SIEComments.pdfNoteDraft(n);
    modal(`<div class="eyebrow">${id?'Corriger':'Ajouter'} un commentaire</div><h2>${esc2(d.family?.company_display||'Dossier')}</h2><div class="formGrid"><label class="field"><span>Exercice (facultatif)</span><select id="editorNoteYear"><option value="">Tous les exercices</option>${(d.years||[]).map(y=>`<option value="${esc2(y.fiscal_year)}" ${n.fiscal_year===y.fiscal_year?'selected':''}>${esc2(y.fiscal_year)}</option>`).join('')}</select></label><label class="field span2"><span>Commentaire</span><textarea id="editorNoteText" rows="6" placeholder="Nouvelle information, décision ou commentaire à enregistrer…">${esc2(pdf?.body||n.text||'')}</textarea>${pdf?`<small>Pages citées dans le PDF · ${pdf.pages.join(', ')}</small>`:''}</label></div><div class="formActions"><button id="editorSaveNote" class="btn">Enregistrer</button><button class="btn secondary" data-editor-action="finish">Annuler</button></div>`);
    document.querySelector('#editorSaveNote').onclick=async()=>{try{await api('POST',`/api/families/${encodeURIComponent(editorFamily)}/editor/notes${id?'/'+id:''}`,{text:window.SIEComments.saveNoteText(pdf,document.querySelector('#editorNoteText').value),fiscal_year:document.querySelector('#editorNoteYear').value});toast('Commentaire enregistré');await openFamily(editorFamily,'quality')}catch(e){toast(e.message)}};
  }
  function yearForm(){modal(`<div class="eyebrow">Dossier · Nouvel exercice</div><h2>Ajouter une année fiscale</h2><p class="muted">Une année créée manuellement ne reçoit aucun montant par défaut : inconnu n’est pas égal à zéro.</p><div class="formGrid"><label class="field"><span>Année fiscale</span><input id="editorNewYear" type="number" min="2000" max="2099" placeholder="2023"></label><label class="field span2"><span>Note</span><textarea id="editorNewYearNote" placeholder="Pourquoi ajouter cet exercice ?"></textarea></label></div><div class="formActions"><button class="btn" id="editorSaveYear">Créer l'exercice</button><button class="btn secondary" data-editor-action="finish-year">Annuler</button></div>`);
    document.querySelector('#editorSaveYear').onclick=async()=>{try{const year=document.querySelector('#editorNewYear').value;await api('POST',`/api/families/${encodeURIComponent(editorFamily)}/editor/years`,{year,note:document.querySelector('#editorNewYearNote').value});toast('Exercice créé · renseignez les enjeux');await editFinance(editorFamily,year)}catch(e){toast(e.message)}};
  }

  async function familyCommentForm(){
    const d=await get(editorFamily);
    modal(`<div class="eyebrow">Commentaire du dossier</div><h2>Corriger le commentaire</h2><p class="muted">La modification n’altère pas les commentaires originaux des trackers.</p><label class="field"><span>Commentaire</span><textarea id="editorFamilyComment" rows="7">${esc2(d.family?.user_comments||'')}</textarea></label><div class="formActions"><button class="btn" id="saveFamilyComment">Enregistrer</button><button class="btn secondary" data-editor-action="finish">Annuler</button></div>`);
    document.querySelector('#saveFamilyComment').onclick=async()=>{try{await api('POST',`/api/families/${encodeURIComponent(editorFamily)}/update`,{user_comments:document.querySelector('#editorFamilyComment').value});toast('Commentaire du dossier corrigé');await openFamily(editorFamily,'quality')}catch(e){toast(e.message)}};
  }
  async function sourceCommentForm(sid){
    const source=await API.call(`/api/source-records/${Number(sid)}`,{cacheTtl:0});
    if(source.error)throw Error(source.detail||source.error);
    modal(`<div class="eyebrow">Correction d’un commentaire</div><h2>Modifier le commentaire affiché</h2><p class="muted">Le texte original reste conservé. Seule la version présentée dans les vues de travail est corrigée.</p><label class="field"><span>Commentaire corrigé</span><textarea rows="8" id="editorSourceComment">${esc2(source.comments_display??source.comments??'')}</textarea></label><details><summary>Afficher le texte original</summary><p>${esc2(source.comments||'')}</p></details><div class="formActions"><button class="btn" id="saveSourceComment">Enregistrer la correction</button><button class="btn secondary" data-editor-action="finish">Annuler</button></div>`);
    document.querySelector('#saveSourceComment').onclick=async()=>{try{await api('POST',`/api/source-records/${Number(sid)}/comment-correction`,{corrected_comment:document.querySelector('#editorSourceComment').value});toast('Commentaire corrigé, source préservée');await openFamily(editorFamily,'quality')}catch(e){toast(e.message)}};
  }
  document.addEventListener('click',async e=>{const b=e.target.closest('[data-editor-action]');if(!b)return;e.preventDefault();e.stopPropagation();const act=b.dataset.editorAction;if(b.dataset.fid)editorFamily=b.dataset.fid;else if(!editorFamily&&state.currentFamily)editorFamily=state.currentFamily;try{
    if(act==='open')await open(b.dataset.fid||editorFamily);
    if(act==='finish')await openFamily(editorFamily,'quality');
    if(act==='finish-year')await openFamily(editorFamily,'decisions');
    if(act==='import-here'){await window.openContextualUpload(b.dataset.fid||editorFamily);}
    if(act==='new-note')await noteForm();
    if(act==='edit-family-comment')await familyCommentForm();
    if(act==='edit-source-comment')await sourceCommentForm(b.dataset.source);
    if(act==='edit-note')await noteForm(b.dataset.note);
    if(act==='remove-note'){if(confirm('Archiver ce commentaire ? Il restera traçable dans la base.')){await api('POST',`/api/families/${encodeURIComponent(editorFamily)}/editor/notes/${b.dataset.note}`,{action:'delete'});toast('Commentaire archivé');await openFamily(editorFamily,'quality')}}
    if(act==='new-year')yearForm();
    if(act==='edit-year')await editFinance(editorFamily,b.dataset.year);
    if(act==='remove-year'){if(confirm(`Masquer l'exercice ${b.dataset.year} du suivi de ce dossier ? Les pièces et les données sources seront conservées.`)){await api('POST',`/api/families/${encodeURIComponent(editorFamily)}/editor/years/${b.dataset.year}`,{action:'delete'});toast('Exercice masqué');await open(editorFamily)}}
  }catch(ex){toast(ex.message)}},true);
  // Make assignment of every PDF explicit, after reading the PDF and suggesting the existing client.
  
  IPBox.extend('stageImportFiles',function(next,files){next(files);for(const file of files){if(!/\.pdf$/i.test(file.name))continue;const i=(state.importFiles||[]).findIndex(x=>x.file===file);if(i<0)continue;const it=state.importFiles[i];if(!it.family_id&&state.importFamilyDefault)it.family_id=state.importFamilyDefault;if(it.matchRequested)continue;it.matchRequested=true;const form=new FormData();form.append('file',file);API.call('/api/documents/match-preview',{method:'POST',body:form,timeout:45000}).then(r=>{it.match=r;const best=r.candidates?.[0];if(!it.family_id&&best?.score>=.90&&!r.ambiguous)it.family_id=best.family_id; if(state.view==='import')renderImportStaging()}).catch(()=>{it.match={candidates:[],needs_user_confirmation:true};if(state.view==='import')renderImportStaging()})}},{id:'workspace_editor',mode:'around'});
  
  IPBox.extend('renderImportStaging',function(next){next();for(const [i,it] of (state.importFiles||[]).entries()){
    if(!/\.pdf$/i.test(it.file.name))continue;const r=document.querySelector(`[data-import-index="${i}"]`);if(!r)continue;
    const select=r.querySelector('select[data-import-field="family_id"]');if(select){select.options[0].textContent='Sélectionner un client existant';if(it.match?.candidates?.length){
      for(const c of it.match.candidates){let o=[...select.options].find(x=>x.value===c.family_id);if(o){o.textContent=`★ ${c.company} · ${Math.round(c.score*100)} % (${c.basis})`;}}
    }select.add(new Option('＋ Créer une nouvelle entité (confirmation explicite)','__create__'));select.value=it.family_id||'';}
    const m=document.createElement('div');m.className='editorMatchHint';m.innerHTML=it.match?`Rapprochement : ${it.match.candidates?.length?it.match.candidates.slice(0,3).map(c=>`${esc2(c.company)} (${Math.round(c.score*100)} %)`).join(' · '):'aucun client suffisamment proche trouvé'} · <b>Vérifiez le choix avant import.</b>`:'Recherche du dossier existant…';r.appendChild(m);
  }},{id:'workspace_editor',mode:'around'});
  
  IPBox.extend('runPreparedImport',async function(next){const pending=(state.importFiles||[]).filter(x=>/\.pdf$/i.test(x.file.name)&&!x.family_id);if(pending.length){toast('Affectez chaque PDF à un dossier existant ou choisissez explicitement une nouvelle entité.');return;}for(const x of (state.importFiles||[]))if(x.family_id==='__create__'){x.create_new=true;x.family_id='';}return next()},{id:'workspace_editor',mode:'around'});
})();
