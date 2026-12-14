/* Dossier : lecture canonique exercice × voie. Complément non destructif.
 * La matrice utilise exclusivement /api/procedures/annual et ne déduit rien du statut familial. */
(()=>{
 'use strict';
 const types=[['RPC','Réclamation RPC'],['DIC','DIC'],['CF','Contrôle fiscal'],['CONTENTIEUX','TA / CAA'],['RESCRIT','Rescrit']];
 let serial=0;
 let activeFamily=null;
 const E=x=>esc(String(x??''));
 const validYear=y=>/^20\d{2}$/.test(String(y));
 const build=(family,years)=>{
  const fromFinance=(family.consolidated_years||[]).map(x=>String(x.fiscal_year||'')).filter(validYear);
  const keys=[...new Set([...Object.keys(years).filter(validYear),...fromFinance])].sort();
  if(!keys.length)return '<p class="ihMatrixFoot">Aucun exercice suffisamment qualifié pour établir une matrice procédurale.</p>';
  const visibleTypes=types.filter(([type])=>Object.values(years).some(rows=>Array.isArray(rows)&&rows.some(x=>x.type===type)));
  if(!visibleTypes.length)return '<p class="ihMatrixFoot">Aucune procédure rattachée aux exercices de ce dossier. Les décisions restent accessibles via le bouton Décisions / anomalies.</p>';
  const header='<tr><th scope="col">Exercice fiscal</th>'+visibleTypes.map(x=>`<th scope="col">${E(x[1])}</th>`).join('')+'</tr>';
  const row=year=>{
   const ps=Array.isArray(years[year])?years[year]:[];
   return '<tr><th scope="row">'+E(year)+'</th>'+visibleTypes.map(([type,label])=>{
    const matches=ps.filter(x=>x.type===type),doc=matches.some(x=>x.status==='confirmed');
    if(!matches.length)return '<td><span class="ihAbsent" title="Aucun rattachement identifié pour cet exercice ; absence réelle non démontrée">—</span></td>';
    return `<td><button type="button" class="ihPresent ${doc?'ihDocumented':''}" data-ih-annual-year="${E(year)}" data-ih-annual-type="${E(type)}" title="${doc?'Rattachement constaté dans une pièce validée':'Rattachement issu du suivi, pièce à confirmer'}">${doc?'Pièce':'Suivi'}${matches.length>1?` · ${matches.length} voies`:''}</button></td>`;
   }).join('')+'</tr>';
  };
  return `<div class="ihAnnualMatrixScroll"><table><thead>${header}</thead><tbody>${keys.map(row).join('')}</tbody></table></div>
   <p class="ihMatrixFoot"><b>Pièce</b> : procédure et exercice présents dans une pièce validée. <b>Suivi</b> : rattachement opérationnel à confirmer. <b>—</b> : aucune voie explicitement rattachée, ce qui ne prouve pas l’absence de procédure. Les RPC, DIC, CF et recours restent indépendants.</p><div class="ihMatrixDetail" id="ihMatrixDetail" aria-live="polite"></div>`;
 };
 const render=async(f,requestId)=>{
  const pane=document.querySelector('#content .familyWorkspace .consultantTabPane[data-pane="case"]');
  if(!pane)return;
  const container=document.createElement('section');container.className='ihAnnualMatrix';container.setAttribute('aria-label','Matrice des exercices et procédures');container.dataset.ihFamily=String(f.id);
  container.innerHTML='<h3>Procédures par exercice</h3><p>Vérifier d’abord ce tableau avant de lire la chronologie : une procédure présente en 2023 ne qualifie pas automatiquement 2021 ou 2022.</p><div class="ihLoading" role="status">Vérification des rattachements annuels…</div>';
  const lead=pane.querySelector('.consolidatedProcessesPrimary')||pane.querySelector('.sectionHead');if(lead)lead.insertAdjacentElement('afterend',container);else pane.prepend(container);
  try{
   const d=await API.call('/api/procedures/annual?family_id='+enc(f.id),{cacheTtl:0,timeout:25000});
   if(requestId!==serial||state.currentFamily!==f.id||!container.isConnected)return;
   const years=d.years||{};container.innerHTML='<h3>Procédures par exercice</h3><p>Un statut de suivi sur une autre année ne devient jamais une voie procédurale de cet exercice. Cliquez sur une cellule pour en voir la provenance.</p>'+build(f,years);
   container.__annualData=years;
   window.IPBoxFront?.enhance(container);
  }catch(err){if(requestId!==serial||!container.isConnected)return;
   container.innerHTML=`<h3>Procédures par exercice</h3><p role="alert">Matrice indisponible : ${E(err.message||'Erreur de chargement')}. La chronologie existante reste accessible ci-dessous.</p><button class="btn secondary" data-ih-matrix-retry="${E(f.id)}">Réessayer</button>`;
  }
 };
 IPBox.extend('renderFamilyModal',function(next,f,tab){const result=next(f,tab),requestId=++serial;
  if(!f?.id)return result;
  activeFamily=f;
  void render(f,requestId);
  return result;
 },{id:'annual_matrix',mode:'around'});
 document.addEventListener('click',ev=>{
  const retry=ev.target.closest('[data-ih-matrix-retry]');
  if(retry){ev.preventDefault();const f=activeFamily;if(f && f.id===state.currentFamily){const id=++serial;document.querySelector('.ihAnnualMatrix')?.remove();void render(f,id);}else toast('Rouvrez le dossier pour recharger la matrice.');return;}
  const cell=ev.target.closest('[data-ih-annual-year][data-ih-annual-type]');if(!cell)return;
  ev.preventDefault();ev.stopPropagation();
  const host=cell.closest('.ihAnnualMatrix'),year=cell.dataset.ihAnnualYear,type=cell.dataset.ihAnnualType;
  const rows=host?.__annualData?.[year]||[],matches=rows.filter(x=>x.type===type),detail=host?.querySelector('#ihMatrixDetail');
  if(!detail)return;
  const label=types.find(x=>x[0]===type)?.[1]||type;
  const caseIds=new Set(matches.flatMap(x=>x.case_ids||[]).map(String)),docs=(activeFamily?.documents||[]).filter(d=>caseIds.has(String(d.case_id))&&Number.isSafeInteger(Number(d.id))&&Number(d.id)>0);
  const sourceIds=[...new Set(matches.flatMap(x=>x.source_record_ids||[]).map(Number).filter(id=>Number.isSafeInteger(id)&&id>0))];
  detail.innerHTML=`<div class="ihMatrixExplain"><strong>${E(year)} · ${E(label)}</strong>${matches.map(x=>`<p><b>${x.status==='confirmed'?'Lien documenté':'Lien du suivi à confirmer'}</b> · ${E(x.evidence_basis||'Origine non qualifiée')} · ${Number(x.event_ids?.length||0)} jalon(s), ${Number(x.case_ids?.length||0)} pièce(s) validée(s). ${E(x.warning||'')}</p>`).join('')}<div class="moduleEvidenceLinks"><button type="button" data-action="family-tab" data-tab="case" data-module-procedure="${E(type)}" data-module-year="${E(year)}" class="btn secondary small">Voir ce parcours →</button>${docs.map(d=>`<button type="button" data-action="family-tab" data-tab="documents" data-module-document="${Number(d.id)}" class="btn secondary small">${E(d.filename||'Consulter la pièce source')}</button>`).join('')}${sourceIds.map(id=>`<button type="button" data-action="timeline-open-source" data-id="${id}" class="btn secondary small">Ligne de suivi #${id}</button>`).join('')}<button type="button" data-action="family-tab" data-tab="documents" class="btn secondary small">Tous les documents →</button></div></div>`;
  host.querySelectorAll('[data-ih-annual-year]').forEach(x=>x.setAttribute('aria-pressed',String(x===cell)));
 },true);
})();
