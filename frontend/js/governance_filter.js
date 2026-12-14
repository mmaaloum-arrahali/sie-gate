/* Gouvernance documentaire — recherche et pagination sans coupure arbitraire.
 * Jamais de suppression automatisée; ouvre uniquement la fiche pour revue. */
(function(){
 const escX=v=>typeof esc==='function'?esc(String(v??'')):String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const norm=x=>String(x||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
 const state={q:'',type:'',severity:'',region:'',year:'',page:0,size:25,showResolved:false};
 const opts=(values,chosen,label)=>'<option value="">'+label+'</option>'+values.map(x=>'<option value="'+escX(x)+'" '+(x===chosen?'selected':'')+'>'+escX(x)+'</option>').join('');
 function filtered(){const all=window.IPBoxGovernanceRadar?.items||[];return all.filter(x=>{
   if(!state.showResolved&&x.resolution&&x.resolution.decision!=='pending')return false;
   if(state.q&&!norm([x.company,x.detail,x.sie,x.kind,...(x.evidence||[])].join(' ')).includes(norm(state.q)))return false;
   if(state.type&&x.kind!==state.type)return false;
   if(state.severity&&x.severity!==state.severity)return false;
   if(state.region&&x.region!==state.region)return false;
   if(state.year&&!(x.years||[]).map(String).includes(state.year))return false;
   return true;
 });}
 function row(x){
   const done=x.resolution&&x.resolution.decision!=='pending';
   const event=x.kind.startsWith('jalon')||x.kind==='etape_contradictoire';
   return '<article class="anomalyItem '+(done?'reviewed':'')+'"><div><small>'+escX(x.kind.replaceAll('_',' '))+' · '+escX(x.severity)+'</small><b>'+escX(x.company)+'</b><p>'+escX(x.detail)+'</p><small class="govIssueScope">'+[x.region,x.sie,(x.years||[]).join(' · ')].filter(Boolean).map(escX).join(' · ')+'</small><details><summary>Sources concernées ('+(x.record_ids||[]).length+')</summary>'+(x.evidence||[]).map(t=>'<small class="anomalyEvidence">'+escX(t)+'</small>').join('')+'</details>'+(done?'<small class="govIssueScope">Revue : '+escX(x.resolution.decision.replaceAll('_',' '))+' · '+escX(x.resolution.note||'')+'</small>':'')+'</div><div class="govIssueActions">'+(event&&x.record_ids?.length?'<button class="btn secondary small" data-action="edit-event" data-id="'+Number(x.record_ids[0])+'" data-family="'+escX(x.family_id)+'">Modifier le jalon</button>':'')+(x.kind.startsWith('commentaire')&&x.record_ids?.length?'<button class="btn secondary small" data-issue-edit-comment="'+Number(x.record_ids[0])+'">Corriger le commentaire</button>':'')+'<button class="btn secondary small" data-action="open-family" data-id="'+escX(x.family_id)+'">Ouvrir dossier</button>'+(done?'<button class="btn ghost small" data-issue-decision="pending" data-sig="'+escX(x.signature)+'">Réouvrir</button>':'<button class="btn secondary small" data-issue-decision="duplicate_display" data-sig="'+escX(x.signature)+'">Regrouper à l’écran</button><button class="btn ghost small" data-issue-decision="legitimate" data-sig="'+escX(x.signature)+'">Répétition légitime</button>')+'</div></article>';
 }

 function view(){const host=document.querySelector('.governanceAlerts');if(!host)return;const d=window.IPBoxGovernanceRadar||{items:[],count:0,by_type:{}};
 const all=d.items||[];
 const values=(field)=>[...new Set(all.map(x=>x[field]).filter(Boolean))].sort((a,b)=>String(a).localeCompare(String(b),'fr'));
 const years=[...new Set(all.flatMap(x=>(x.years||[]).map(String)))].sort();
 const types=values('kind'),severity=values('severity'),regions=values('region');
 const data=filtered(),pages=Math.max(1,Math.ceil(data.length/state.size));state.page=Math.max(0,Math.min(pages-1,state.page));const start=state.page*state.size;
 host.innerHTML=`<div class="sectionHead"><div><h2>Contrôle des jalons, commentaires et incohérences</h2><p>${escX(d.method_note)} Aucune ligne n’est supprimée automatiquement.</p></div></div>
 ${d.count>all.length?`<div class="warningBanner">${d.count-all.length} signalement(s) non chargés : le plafond serveur est atteint. Cette liste est partielle.</div>`:''}
 <div class="govFilters"><label>Rechercher une entreprise ou une anomalie<input data-gov-filter="q" placeholder="Société, texte, SIE…" value="${escX(state.q)}" /></label><label>Nature<select data-gov-filter="type">${opts(types,state.type,'Toutes les natures')}</select></label><label>Priorité<select data-gov-filter="severity">${opts(severity,state.severity,'Tous les niveaux')}</select></label><label>Région<select data-gov-filter="region">${opts(regions,state.region,'Toutes les régions')}</select></label><label>Exercice<select data-gov-filter="year">${opts(years,state.year,'Tous les exercices')}</select></label><button class="btn secondary small" data-gov-reset>Effacer les filtres</button></div>
 <div class="govResultSummary"><button class="btn secondary small govBatchAction" data-gov-batch-group>Regrouper toutes les répétitions strictes à l’écran</button><label class="govShowReviewed"><input type="checkbox" data-gov-resolved ${state.showResolved?'checked':''}> Inclure les signalements déjà traités</label><b>${data.length}</b> signalement(s) correspondant aux filtres, sur <b>${d.count}</b> · <span>Page ${state.page+1}/${pages}</span></div>
 <div class="anomalyList">${data.slice(start,start+state.size).map(row).join('')||'<div class="successBanner">Aucun signalement avec ces filtres.</div>'}</div>
 <div class="govPagination"><button class="btn secondary small" data-gov-page="prev" ${state.page===0?'disabled':''}>← Précédent</button><span>${data.length?`${start+1}–${Math.min(data.length,start+state.size)} / ${data.length}`:'0 résultat'}</span><button class="btn secondary small" data-gov-page="next" ${state.page>=pages-1?'disabled':''}>Suivant →</button></div>`;
 }
 window.renderIPBoxGovernanceRadar=view;
 document.addEventListener('input',e=>{if(e.target.matches('[data-gov-filter="q"]')){state.q=e.target.value;state.page=0; const pos=state.q.length;view(); const el=document.querySelector('[data-gov-filter="q"]');if(el){el.focus();el.setSelectionRange(pos,pos)}}});
 document.addEventListener('change',e=>{const el=e.target.closest('[data-gov-filter]');if(!el||el.dataset.govFilter==='q')return;state[el.dataset.govFilter]=el.value;state.page=0;view()});
 document.addEventListener('change',e=>{if(e.target.matches('[data-gov-resolved]')){state.showResolved=e.target.checked;state.page=0;view()}});
 document.addEventListener('click',async e=>{
    const btn=e.target.closest('[data-issue-edit-comment]');if(!btn)return;
    e.preventDefault();e.stopPropagation();const sid=Number(btn.dataset.issueEditComment);
    try{
      const src=await API.call('/api/source-records/'+sid,{cacheTtl:0});
      const raw=src.comments_display??src.comments??'';
      const dialog=document.createElement('dialog');dialog.className='sourceCorrectionDialog';
      dialog.innerHTML='<form method="dialog"><h3>Corriger le commentaire du suivi</h3><p>La correction remplace le texte dans les vues de travail. Le commentaire original reste conservé pour l’audit.</p><textarea class="sourceCorrectionText" rows="9"></textarea><div class="formActions"><button value="cancel" class="btn secondary">Annuler</button><button type="button" class="btn" id="saveSourceCorrection">Enregistrer la correction</button></div></form>';
      document.body.appendChild(dialog);dialog.querySelector('textarea').value=raw;
      dialog.addEventListener('close',()=>dialog.remove());dialog.showModal();
      dialog.querySelector('#saveSourceCorrection').onclick=async()=>{
        const b=dialog.querySelector('#saveSourceCorrection');b.disabled=true;
        try{await API.json('POST','/api/source-records/'+sid+'/comment-correction',{corrected_comment:dialog.querySelector('textarea').value});
          dialog.close();window.IPBoxGovernanceRadar=await window.ipboxLoadAnomalies(0);view();}
        catch(ex){b.disabled=false;alert('Correction non enregistrée : '+(ex.message||ex))}
      };
    }catch(ex){alert('Impossible d’ouvrir ce commentaire : '+(ex.message||ex))}
 });
 document.addEventListener('click',async e=>{const action=e.target.closest('[data-issue-decision]');if(!action)return;
    e.preventDefault();e.stopPropagation();if(action.disabled)return;
    const sig=action.dataset.sig,decision=action.dataset.issueDecision;
    let note='';if(decision==='duplicate_display')note='Réunion d’affichage uniquement : les sources restent inchangées.';
    else if(decision==='legitimate')note='Répétition légitime : plusieurs occurrences justifiées.';
    action.disabled=true;
    try{await API.json('POST','/api/governance/anomalies/review',{signature:sig,decision,note});
      const d=window.IPBoxGovernanceRadar;const item=d?.items?.find(x=>x.signature===sig);
      if(item)item.resolution=decision==='pending'?null:{decision,note};view();
    }catch(err){action.disabled=false;alert('Correction non enregistrée : '+(err.message||err))}
 });
 document.addEventListener('click',async e=>{
    const btn=e.target.closest('[data-gov-batch-group]');if(!btn)return;
    e.preventDefault();e.stopPropagation();
    const allowed=new Set(['jalon_identique','commentaire_repete','motif_duplique']);
    const items=filtered().filter(x=>allowed.has(x.kind));
    if(!items.length)return alert('Aucune répétition strictement identique à regrouper dans les filtres actuels.');
    if(!confirm(`Regrouper à l’affichage ${items.length} répétition(s) stricte(s) ? Les sources et données fiscales resteront intactes. Les répétitions multi-exercices restent à traiter individuellement.`))return;
    btn.disabled=true;try{
      const resp=await API.json('POST','/api/governance/anomalies/batch-review',{decision:'duplicate_display',signatures:items.map(x=>x.signature)});
      const review={decision:'duplicate_display',note:'Regroupement collectif de présentation, sources préservées.'};
      for(const item of items)item.resolution=review;
      view();if(typeof toast==='function')toast(`${resp.updated} groupe(s) rapproché(s) sans suppression`);
    }catch(err){btn.disabled=false;alert('Regroupement impossible : '+(err.message||err))}
 });
 document.addEventListener('click',e=>{const reset=e.target.closest('[data-gov-reset]'),nav=e.target.closest('[data-gov-page]');if(reset){e.preventDefault();Object.assign(state,{q:'',type:'',severity:'',region:'',year:'',page:0});view()}if(nav){e.preventDefault();state.page+=nav.dataset.govPage==='next'?1:-1;view()}});
})();
