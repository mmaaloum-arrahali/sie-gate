/* DigiBot Leyton : authentification sur le site externe, échange via copier/coller,
   validation des citations par IPBox et confirmation métier exclusivement humaine. */
(()=>{
  const escapeHtml = s => typeof esc==='function' ? esc(String(s??'')) : String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let aiDoc=null,aiResult=null;
  const request=(url,data,timeout=15000)=> API.call(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),cacheTtl:0,timeout,retries:0});
  const status=(msg,err=false)=>{const n=document.getElementById('localAiStatus');if(n){n.textContent=msg;n.className='aiStatus '+(err?'error':'');}};
  const panel=id=>`<section class="localAiPanel" id="localAiPanel" data-document-id="${Number(id)}">
    <header class="localAiTitle"><div><div class="eyebrow">Analyse documentaire · DigiBot Leyton</div><h3>Consulter, qualifier et vérifier les pièces</h3><p>Un seul espace pour le document, les consignes et la revue des fondements. La décision humaine reste obligatoire.</p></div><span class="aiPrivacy">Revue intégrée IPBox</span></header>
    <div class="digibotReadyStrip"><div><b>Document du dossier</b><small>La pièce d’origine et les instructions sont préparées ensemble. Aucune donnée n’est envoyée automatiquement à DigiBot.</small></div><div class="digibotReadyActions"><button class="btn secondary small" data-action="digibot-view-file">Afficher la pièce ici</button><a class="btn secondary small" download href="/api/documents/${Number(id)}/file">Récupérer le PDF</a></div></div><div class="digibotDocumentView" id="digibotDocumentView" hidden><iframe title="Consultation de la pièce dans IPBox" loading="lazy" data-pdf-url="/api/documents/${Number(id)}/file"></iframe></div>
    <div class="digibotManaged"><b>Analyse par DigiBot Leyton</b><p>DigiBot examine les passages extraits de cette pièce. IP Boussole vérifie ensuite chaque citation.</p><label><input type="checkbox" data-digibot-pages> Joindre les pages originales en images (scans, tableaux, mise en page). Envoi par lots de deux pages.</label><div class="digibotManagedButtons"><button type="button" class="btn secondary small" data-managed-digibot="open">Connexion SSO Leyton</button><button type="button" class="btn small" data-managed-digibot="send" disabled>Analyser la pièce</button></div><p id="digibotManagedStatus" role="status"></p></div>
    <div class="aiStatus" id="localAiStatus" role="status"></div><div id="localAiResults"></div>
    <div id="ipboxCuratedFindings"></div>
  </section>`;
  const prepared=new WeakMap();
  window.documentReview={
    prompt: panel=>prepared.get(panel),
    batch:(panel,first)=>request('/api/ai/digibot/pages',{document_id:Number(panel.dataset.documentId),first},60000),
    async verify(panel,response,first=null,previous=[]){
      const result=await request('/api/ai/digibot/import',{document_id:Number(panel.dataset.documentId),response,...(first?{first}:{})},30000);
      if(!panel.isConnected)return;
      const batches=[...previous,result];
      aiResult={...result};
      for(const key of ['faits','motifs_retenus_candidats','mentions_contextuelles','propositions_exclues'])aiResult[key]=batches.flatMap(b=>b[key]||[]);
      if(batches.length>1){aiResult.decision='Analyse par lots';aiResult.conclusion=batches.map((b,i)=>'Lot '+(i+1)+' · '+b.conclusion).join(' / ')}
      renderResult(aiResult);
      status('Analyse terminée.');return result;
    }
  };
  document.addEventListener('change',event=>{
    if(!event.target.matches('[data-digibot-pages]'))return;
    const panel=event.target.closest('.localAiPanel');
    panel.querySelector('[data-managed-digibot="send"]').disabled=!event.target.checked&&!prepared.get(panel);
  });
  function injectPanel(docId){
    const modal=document.getElementById('modalBody');
    if(!modal||!modal.querySelector('[data-document-review]'))return;
    aiDoc=Number(docId);aiResult=null;
    const heading=modal.querySelector('.caseHeader');
    if(heading)heading.insertAdjacentHTML('afterend',panel(aiDoc));
    else modal.insertAdjacentHTML('afterbegin',panel(aiDoc));
    showCurated(aiDoc);preparePrompt(aiDoc).catch(e=>status((e?.detail||e?.message||'Texte indisponible')+' · Pour un scan ou un tableau, cochez « Joindre les pages originales en images ».',true));
  }
  async function showCurated(id){
    const host=document.getElementById('ipboxCuratedFindings');if(!host)return;
    try{
      const d=await API.call('/api/ai/ipbox/curated?document_id='+Number(id),{cacheTtl:0});
      if(!d.available){host.replaceChildren();return;}
      host.innerHTML=`<h3>Constats documentés dans IP Boussole</h3><article class="curatedDocCard"><div class="curatedDocHeader"><div><b>${escapeHtml(d.document_role)} · ${escapeHtml(d.fiscal_scheme)}</b><small>Exercice(s) : ${escapeHtml(d.fiscal_years||'à qualifier')} · ${escapeHtml(d.dated||'')}</small></div><a class="btn secondary small" href="${d.file_url}" target="_blank" rel="noopener">Voir la source</a></div><p>${escapeHtml(d.procedural_fact)}</p><p class="curatedDocSummary">${escapeHtml(d.analysis_summary)}</p><div class="curatedTagRow">${(d.findings_json||[]).map(x=>`<span>${escapeHtml(x.theme)} · p.${Number(x.page)}</span>`).join('')}</div>${(d.inconsistencies_json||[]).map(x=>`<p class="warningBanner">${escapeHtml(x.detail)}</p>`).join('')}<small>Propositions basées sur les documents fournis, non sur une session DigiBot. Validation humaine nécessaire.</small></article>`;
    }catch(err){host.innerHTML='<div class="aiNoFinding">Lecture des constats indisponible.</div>'}
  }
  async function preparePrompt(id){
    status('Lecture des passages et des conclusions…');
    const d=await request('/api/ai/digibot/prepare',{document_id:id},60000);
    if(!document.getElementById('localAiPanel')||Number(document.getElementById('localAiPanel').dataset.documentId)!==id)return;
    const panel=document.getElementById('localAiPanel');
    prepared.set(panel,d.prompt||'');
    panel.querySelector('[data-managed-digibot="send"]').disabled=!d.prompt?.trim()&&!panel.querySelector('[data-digibot-pages]').checked;
    status(`${d.pages_preparees||0} page(s) prête(s) à analyser.`);
  }
  IPBox.extend('openDocumentAnalysis',async function(next,id){const out=await next(id);injectPanel(id);return out;},{id:'ai_document',mode:'around'});
  function resultCard(it,i,isCandidate){
    const level=it.niveau==='principal'?'Fondement principal proposé':it.niveau==='secondaire'?'Fondement secondaire proposé':'Mention non retenue comme rejet';
    return `<article class="aiFinding ${isCandidate?'aiCandidate':'aiMention'}"><div class="aiFindingHead"><span>${escapeHtml(it.categorie)}</span><b>${escapeHtml(level)}</b></div><h4>${escapeHtml(it.motif)}</h4><blockquote>« ${escapeHtml(it.citation)} »</blockquote><div class="aiFindingMeta"><span>Page ${Number(it.page)}</span><span>Passage retrouvé dans la pièce</span><span>Validation humaine obligatoire</span></div>${it.raison?`<p>${escapeHtml(it.raison)}</p>`:''}${isCandidate?`<button class="btn secondary small" data-action="ai-propose" data-index="${i}">Proposer ce motif à la revue</button>`:''}</article>`;
  }
  function renderResult(d){
    const host=document.getElementById('localAiResults');if(!host)return;
    const motifs=d.motifs_retenus_candidats||[],mentions=d.mentions_contextuelles||[],rejected=d.propositions_exclues||[];
    host.innerHTML=`<div class="aiResultSummary"><div><small>Résultat importé de DigiBot · vérifié localement</small><b>${escapeHtml(d.decision||'Décision à qualifier')}</b><p>${escapeHtml(d.conclusion||'')}</p></div>${motifs.length?`<div><strong>${motifs.length}</strong><span>motif(s) à examiner</span></div>`:''}</div>
      ${(d.faits||[]).map(x=>`<article><b>${escapeHtml(x.categorie)}</b><p>${escapeHtml(x.observation)}</p><blockquote>${escapeHtml(x.citation)}</blockquote><small>p. ${Number(x.page)} · ${x.source_verifiee?'Citation retrouvée dans le texte':'Lecture visuelle à vérifier sur la pièce'}</small></article>`).join('')}
      ${motifs.length?`<h4>Fondements à confirmer</h4><div class="aiFindings">${motifs.map((x,i)=>resultCard(x,i,true)).join('')}</div>`:''}
      ${mentions.length?`<details class="aiContext"><summary>${mentions.length} mention(s) contextuelle(s) — hors statistique de rejet</summary>${mentions.map((x,i)=>resultCard(x,i,false)).join('')}</details>`:''}
      ${rejected.length?`<details class="aiContext"><summary>${rejected.length} citation(s) écartée(s) — source non vérifiable</summary>${rejected.map(x=>`<p>${escapeHtml(x.motif)} : ${escapeHtml(x.raison)}</p>`).join('')}</details>`:''}
      ${motifs.length?`<div class="aiHumanReview"><b>Revue humaine obligatoire</b><span>Une proposition reste non confirmée tant que la source, la procédure, l’exercice et le fondement ne sont pas validés dans IPBox.</span></div>`: ''}`;
  }
  document.addEventListener('click',async event=>{
    const btn=event.target.closest('[data-action]');if(!btn)return;
    const action=btn.dataset.action;
    if(!['digibot-prepare','ai-propose','digibot-view-file'].includes(action))return;
    event.preventDefault();event.stopPropagation();
    if(!document.getElementById('localAiPanel'))return;
    try{
      if(action==='digibot-view-file'){
        const v=document.getElementById('digibotDocumentView');if(v){v.hidden=!v.hidden;const iframe=v.querySelector('iframe');if(!v.hidden&&!iframe.src)iframe.src=iframe.dataset.pdfUrl;}return;
      }
      if(action==='digibot-prepare'){
        btn.disabled=true;
        try{await preparePrompt(aiDoc)}finally{btn.disabled=false}
        return;
      }
      if(action==='ai-propose'){
        const i=Number(btn.dataset.index),x=aiResult?.motifs_retenus_candidats?.[i];
        if(!x||!aiDoc||!x.source_verifiee)return;
        btn.disabled=true;
        await request(`/api/documents/${aiDoc}/evidence`,{category:'__other__',custom_category:x.categorie,submotive:x.motif,excerpt:x.citation,page_no:x.page,confidence:.65});
        btn.textContent='Ajouté à la revue · non validé';
        status('Motif proposé. La confirmation se fait dans la revue documentaire habituelle.');
      }
    }catch(e){status(e?.message||'Opération indisponible',true);btn.disabled=false;}
  },true);

  // Fiche simplifiée d'après la logique procédure → administration → finance → pièces.
  // Aucun enchaînement de procédure n'est simulé : chaque voie demeure distincte.
  function dossierOverview(f){
    const s=f.snapshot||{},ys=f.finance?.years||[],threads=journeyThreads(f),docs=f.documents||[];
    const ipbox=ys.reduce((n,y)=>n+Number(y.ipbox_result||0),0),isClaimed=ys.reduce((n,y)=>n+Number(y.is_gain_claimed||0),0);
    const latest=latestJourney(f),actions=(f.qualification?.next_actions||[]),priority=f.priority||{},focus=priority.label&&priority.category!=='ok'?priority:actions[0]||priority;
    const motifs=(f.motifs||[]),leading=motifs.filter(m=>/principal/i.test(String(m.importance||m.role||m.priority||''))),secondary=motifs.filter(m=>!leading.includes(m));
    const main=[...new Set(leading.concat(secondary)
      .filter(m=>['confirmed','validated'].includes(m.human_status))
      .map(m=>[m.category,m.submotive?.trim()||m.fact].map(v=>String(v||'').trim()).filter(Boolean).join(' · '))
      .filter(Boolean))];
    const cards=[['Procédure',threads.length===1?threads[0].label:threads.length?`${threads.length} voies distinctes`:'À qualifier',latest?.current?.label||'Étape actuelle à qualifier'],
      ['Administration',f.control_direction||f.derived_sie||'À qualifier',[f.derived_city,f.derived_region].filter(Boolean).join(' · ')],
      ['Gain d’IS réclamé',isClaimed?moneyCompact(isClaimed):'À qualifier','Distinct du résultat IP BOX'],
      ['Documents',String(docs.length),`${docs.filter(d=>d.assignment_status==='manual').length} affectation(s) confirmée(s)`]];
    return `<div class="aiDossierOverview"><div class="aiDossierTiles">${cards.map(([a,b,c])=>`<div class="aiDossierTile"><small>${escapeHtml(a)}</small><b>${escapeHtml(b)}</b><span>${escapeHtml(c)}</span></div>`).join('')}</div>
       ${ipbox?`<div class="aiFinancialSeparation"><b>Résultat IP BOX enregistré :</b> ${moneyCompact(ipbox)} <span>Ce montant n’est pas additionné aux gains d’IS.</span></div>`:''}
       <div class="aiOverviewColumns"><section class="aiProcessOverview"><div class="aiOverviewHeading"><div><span class="eyebrow">Parcours procédural</span><h3>Où en est le dossier ?</h3></div><button class="btn secondary small" data-action="family-tab" data-tab="case">Voir toutes les étapes</button></div>
       ${threads.length?threads.map(t=>{const phases=threadProcesses(f,t),cur=phases.find(p=>p.id===t.current_process_id)||phases[phases.length-1];return `<article class="aiProcessItem"><div class="aiProcessDot"></div><div><b>${escapeHtml(t.label||'Processus')}</b><span>${escapeHtml(cur?.current?.label||t.current?.label||'Étape à qualifier')}</span><small>${escapeHtml((t.years||[]).join(' · ')||'Exercice non précisé')}${cur?.current?.date?' · '+escapeHtml(dateFr(cur.current.date)):''}</small></div><button class="btn ghost small" data-action="family-tab" data-tab="case">Voir la chronologie</button></article>`}).join(''):'<p>Aucun parcours suffisamment qualifié.</p>'}
       <button class="btn secondary small" data-action="add-event" data-id="${escapeHtml(f.id)}">+ Ajouter un jalon</button></section>
       <section class="aiFocusOverview"><span class="eyebrow">Prochaine action</span><h3>${escapeHtml(focus.label||'Revoir la situation')}</h3><p>${escapeHtml(focus.basis||focus.reasons?.[0]||'Compléter uniquement les éléments utiles à la décision.')}</p><button class="btn small" data-action="family-tab" data-tab="${escapeHtml(familyActionTab(focus.tab))}">Ouvrir l’étape concernée</button><div class="aiProofSummary"><b>Preuves</b><span>${docs.length} pièce(s) rattachée(s) · ${docs.filter(d=>d.assignment_status==='manual').length} affectation(s) vérifiée(s)</span><button class="btn ghost small" data-action="family-tab" data-tab="documents">Consulter / analyser les documents</button></div></section></div>
       ${main.length?`<section class="aiMotiveOverview"><div class="aiOverviewHeading"><div><span class="eyebrow">Motifs · lecture de travail</span><h3>Fondements à confirmer</h3></div><button class="btn secondary small" data-action="family-tab" data-tab="analysis">Ouvrir les motifs</button></div><p>Un motif mentionné dans le suivi n’est pas automatiquement le fondement retenu dans la décision.</p><div class="aiMotifTags">${main.map(label=>`<span>${escapeHtml(label)}</span>`).join('')}</div></section>`:''}</div>`;
  }
  IPBox.extend('consultantOverviewHtml',dossierOverview,{id:'ai_document',mode:'replace'});
})();
