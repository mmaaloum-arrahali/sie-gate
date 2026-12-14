/* Écran Qualité : fiabilité du corpus (ce qui est établi, ce qui reste à arbitrer). Aucune correction n'est faite ici. */
(()=>{
 'use strict';
 const statusLabel={etabli:'Établi',a_traiter:'À traiter'};
 const kindLabel={conflit:'Conflit',annee_a_verifier:'Exercice à vérifier',annee_a_preciser:'Année à préciser',comble:'Comblé depuis la pièce'};
 const eur=n=>n==null?'—':new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR',maximumFractionDigits:0}).format(Number(n));
 function reconciliationHtml(items){
  if(!items.length)return '';
  const shown=items.slice(0,14);
  return `<div class="reconcile"><h3>Montants à rapprocher des pièces</h3>
   <p class="corpusNote">Un montant « comblé » vient d'une pièce curatée ; un « conflit » n'est jamais écrasé : ouvrez le dossier pour arbitrer.</p>
   <ul>${shown.map(p=>`<li class="${esc(p.kind)}"><span class="corpusChip">${esc(kindLabel[p.kind]||p.kind)}</span>
     <button type="button" class="linkBtn" data-action="open-family" data-id="${esc(p.family_id)}">${esc(p.company||p.family_id)}</button>
     <span>${esc(p.fiscal_year||'exercice ?')}</span><span>pièce ${eur(p.piece_amount)} · suivi ${eur(p.tracker_amount)}</span><small>${esc(p.note||'')}</small></li>`).join('')}</ul>
   ${items.length>shown.length?`<p class="corpusNote">+ ${items.length-shown.length} autre(s) point(s) à examiner.</p>`:''}</div>`;
 }
 IPBox.extend('renderQuality',async function(next,...args){
  const out=await next(...args);
  if(state.view!=='quality')return out;
  try{
   const d=await API.call('/api/corpus-reliability',{cacheTtl:15000,timeout:15000});
   const host=document.querySelector('#content');if(!host||state.view!=='quality'||host.querySelector('.corpusReliability'))return out;
   const card=document.createElement('section');card.className='corpusReliability';card.setAttribute('aria-label','Fiabilité du corpus');
   card.innerHTML=`<div class="eyebrow">Fiabilité du corpus métier</div>
    <p class="corpusNote">Ce qui est établi se lit tel quel ; ce qui est « à traiter » ne doit pas fonder une conclusion. ${esc(d.method||'')}</p>
    <ul>${(d.rows||[]).map(r=>`<li class="${esc(r.status)}"><span class="corpusLabel">${esc(r.label)}</span><b>${Number(r.ok)}/${Number(r.of)}</b><span class="corpusChip">${esc(statusLabel[r.status]||r.status)}</span><small>${esc(r.detail||'')}</small></li>`).join('')}</ul>${reconciliationHtml(d.reconciliation||[])}`;
   const head=host.querySelector('.pageHead,header,h1');
   if(head&&head.parentElement===host)head.insertAdjacentElement('afterend',card);else host.prepend(card);
  }catch(e){console.warn('[IPBox] fiabilité du corpus',e)}
  return out;
 },{id:'corpus_reliability',mode:'around'});
})();
