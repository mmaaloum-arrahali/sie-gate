(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 function effective(items,{process='',event=null}={}){
  const scopes=event!==null?[['event',String(event)]]:[];if(process)scopes.push(['process',process]);scopes.push(['family','']);
  for(const [type,key] of scopes){const hit=items.find(a=>a.scope_type===type&&a.scope_key===key);if(hit)return {...hit,inherited:type!==scopes[0][0]}}
  return {consultant_name:'',scope_type:'',inherited:false};
 }
 const api={effective};if(typeof module!=='undefined'&&module.exports)module.exports=api;root.SIEGateAssignments=api;
 if(!root.document||!root.IPBox)return;
 const doc=root.document;let family=null,items=[],people=[],generation=0;
 function button(type,key,label,context={}){const assignee=effective(items,context);return `<button type="button" class="consultantAssignee" data-assignment-type="${type}" data-assignment-key="${E(key)}"><span>${E(label)}</span><b>${E(assignee.consultant_name||'À attribuer')}</b>${assignee.inherited?'<small>hérité du dossier / parcours</small>':''}<i aria-hidden="true">✎</i></button>`}
 function paint(){
  if(!family||state.view!=='family'||state.currentFamily!==family.id)return;
  const host=doc.querySelector('.consultantResponsibility');if(!host)return;
  host.innerHTML=button('family','','Consultant du dossier')+'<span>Les interlocuteurs de l’administration restent renseignés séparément.</span>';
  const p=root.IPBoxProcessNavigator?.selected(family.id),nav=doc.querySelector('.processNavigator');
  nav?.querySelector('.consultantSelectedProcess')?.remove();
  if(p)nav.insertAdjacentHTML('beforeend',`<div class="consultantSelectedProcess">${button('process',p.key,'Consultant du parcours '+p.type,{process:p.key})}</div>`);
  doc.querySelectorAll('[data-consultant-event]').forEach(e=>e.remove());
  const instances=root.IPBoxProcessNavigator?.instances(family)||[];
  const unmatched=items.filter(a=>a.scope_type==='process'&&!instances.some(p=>p.key===a.scope_key));
  if(unmatched.length)host.insertAdjacentHTML('beforeend',`<details class="consultantUnmatched"><summary>${unmatched.length} affectation(s) de parcours à rapprocher</summary><p>Ces affectations restent conservées après une consolidation. Réaffectez le consultant au parcours actuel avant de retirer l’ancien rattachement.</p>${unmatched.map(a=>`<button type="button" class="consultantAssignee" data-assignment-type="process" data-assignment-key="${E(a.scope_key)}"><b>${E(a.consultant_name)}</b><span>Ancien rattachement · consulter / retirer</span></button>`).join('')}</details>`);
  doc.querySelectorAll('[data-action="edit-event"]').forEach(edit=>{const id=Number(edit.dataset.id),process=instances.find(p=>p.event_ids.includes(id));edit.insertAdjacentHTML('afterend',`<span data-consultant-event="${id}">${button('event',String(id),'Consultant du jalon',{process:process?.key||'',event:id})}</span>`)});
 }
 async function mount(f){
  family=f;items=f.consultant_assignments||[];const n=++generation;
  const head=doc.querySelector('.consultantCaseHeader');if(!head)return;
  head.querySelector('.consultantResponsibility')?.remove();head.insertAdjacentHTML('beforeend','<div class="consultantResponsibility"></div>');paint();
  try{const data=await API.call('/api/families/'+encodeURIComponent(f.id)+'/assignments',{cacheTtl:0});if(n!==generation||state.currentFamily!==f.id)return;items=data.assignments;people=data.consultants||[];paint()}
  catch{if(n===generation&&doc.querySelector('.consultantResponsibility'))doc.querySelector('.consultantResponsibility>span').textContent='Relancez SIE Gate pour activer les affectations de consultants.'}
 }
 root.IPBox.extend('renderFamilyModal',function(next,f,...args){const out=next(f,...args);void mount(f);return out},{id:'consultant_assignments',mode:'around'});
 doc.addEventListener('change',event=>{if(event.target.matches('[data-navigator-select],[data-navigator-filter]'))queueMicrotask(paint)});
 doc.addEventListener('click',event=>{
  const b=event.target.closest('[data-assignment-type]');if(!b||!family)return;event.preventDefault();
  const fid=family.id,type=b.dataset.assignmentType,key=b.dataset.assignmentKey,explicit=items.find(a=>a.scope_type===type&&a.scope_key===key);
  root.modal(`<div class="eyebrow">Consultant en charge</div><h2>${E(family.company_display)}</h2><p>${type==='family'?'Responsable du dossier':type==='process'?'Responsable de ce parcours uniquement':'Responsable de ce jalon uniquement'}</p><form id="consultantAssignmentForm"><label class="field"><span>Consultant</span><input name="consultant_name" maxlength="150" value="${E(explicit?.consultant_name||'')}" list="consultantNames" placeholder="Nom du consultant"><datalist id="consultantNames">${people.map(p=>`<option value="${E(p.display_name)}"></option>`).join('')}</datalist></label><label class="field"><span>Note (facultative)</span><textarea name="note" maxlength="3000" rows="2">${E(explicit?.note||'')}</textarea></label><p class="muted">${type==='family'?'Un champ vide retire l’affectation du dossier.':'Un champ vide reprend le responsable du dossier ou du parcours.'}</p><p data-assignment-status role="status"></p><div class="formActions"><button type="submit" class="btn">Enregistrer l’affectation</button><button type="button" class="btn secondary" data-action="close-modal">Annuler</button></div></form>`);
  const form=doc.querySelector('#consultantAssignmentForm');form.onsubmit=async e=>{e.preventDefault();const submit=form.querySelector('[type=submit]');submit.disabled=true;const name=form.elements.consultant_name.value.trim(),person=people.find(p=>p.display_name===name);
   try{const data=await API.json('POST','/api/families/'+encodeURIComponent(fid)+'/assignments',{scope_type:type,scope_key:key,consultant_name:name,consultant_id:person?.id||'',note:form.elements.note.value});if(state.currentFamily===fid){items=data.assignments;paint()}root.closeModal();root.toast?.('Affectation enregistrée')}
   catch(error){if(form.isConnected){form.querySelector('[data-assignment-status]').textContent=error.status===404?'Relancez SIE Gate pour activer cette fonction.':error.message;submit.disabled=false}}
  };
 });
})(typeof window!=='undefined'?window:globalThis);
