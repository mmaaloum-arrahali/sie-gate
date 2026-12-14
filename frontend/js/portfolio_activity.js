(function(root){
 'use strict';
 if(!root.document||!root.IPBox)return;
 const doc=root.document,E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let request=0;
 async function mount(){
  if(state.view!=='family'||!state.currentFamily)return;
  const id=state.currentFamily,host=doc.querySelector('.connectedDossierActions')||doc.querySelector('.consultantTabs');
  if(!host||doc.querySelector('.portfolioActivity'))return;
  const n=++request;
  const node=doc.createElement('div');node.className='portfolioActivity';node.dataset.family=id;host.after(node);
  try{const {activity:a}=await API.call('/api/families/'+encodeURIComponent(id)+'/activity',{cacheTtl:0});if(n!==request||!node.isConnected)return;
   node.innerHTML=`<span>${a?`<b>${E(a.code)}</b> · ${E(a.label)} <small>(${E(a.version)})</small>`:'Secteur d’activité à renseigner'}</span><button type="button" class="btn secondary small" data-activity-edit="${E(id)}">${a?'Modifier l’activité':'Renseigner l’activité'}</button>`;
  }catch(error){if(node.isConnected)node.textContent=error.message}
 }
 async function edit(id,{code='',version=''}={}){
  const data=await API.call('/api/families/'+encodeURIComponent(id)+'/activity',{cacheTtl:0}),a=code?{...data.activity,code,version:version||'NAFRev2'}:data.activity;
  root.modal(`<h2>Activité du dossier</h2><p>Choisissez un secteur et une sous-activité. Vous gardez la main sur le code retenu.</p><form id="activityForm"><div class="formGrid"><label class="field"><span>Nomenclature</span><select name="version"><option value="NAFRev2">NAF rév. 2 · jusqu’à fin 2026</option><option value="NAF2025">NAF 2025 · dès janvier 2027</option></select></label><label class="field"><span>Retrouver par SIREN exact</span><div class="activityLookup"><input name="siren" inputmode="numeric" maxlength="9" placeholder="9 chiffres"><button type="button" class="btn secondary small" data-activity-lookup>Rechercher</button></div></label><label class="field span2"><span>Secteur</span><select name="division"></select></label><label class="field span2"><span>Sous-activité / code NAF</span><input name="code" list="activityCodes" value="${E(a?.code||'')}" placeholder="Code ou libellé" autocomplete="off"><datalist id="activityCodes"></datalist><small data-activity-label></small></label></div><p role="status" data-activity-status></p><div class="formActions"><button class="btn" type="submit">Enregistrer</button><button class="btn secondary" type="button" data-activity-clear>Retirer le code</button></div></form>`,true);
  const form=doc.querySelector('#activityForm');form.elements.version.value=a?.version||'NAFRev2';
  const known=(state.options?.families||[]).find(f=>f.id===id);form.elements.siren.value=known?.siren||'';
  let cat=null,seq=0;
  function showCodes(){const division=form.elements.division.value;form.querySelector('datalist').innerHTML=cat.activities.filter(x=>!division||x.division===division).map(x=>`<option value="${E(x.code)}">${E(x.label)}</option>`).join('');label()}
  function label(){const value=form.elements.code.value.trim().toUpperCase(),item=cat?.activities.find(x=>x.code===value);form.querySelector('[data-activity-label]').textContent=item?.label||'Le code sera vérifié avant enregistrement.'}
  async function load(){const token=++seq;form.querySelector('[data-activity-status]').textContent='Chargement des activités…';const result=await root.SIEGateReferences.catalogue(form.elements.version.value);if(!form.isConnected||token!==seq)return;cat=result;form.elements.division.innerHTML='<option value="">Tous les secteurs</option>'+cat.divisions.map(x=>`<option value="${E(x.code)}">${E(x.code+' · '+x.label)}</option>`).join('');form.elements.division.value=cat.activities.find(x=>x.code===form.elements.code.value)?.division||'';showCodes();form.querySelector('[data-activity-status]').textContent=''}
  form.elements.version.onchange=()=>void load().catch(report);form.elements.division.onchange=showCodes;form.elements.code.oninput=label;
  function report(e){if(form.isConnected)form.querySelector('[data-activity-status]').textContent=e.message}
  form.querySelector('[data-activity-lookup]').onclick=async event=>{const button=event.currentTarget,version=form.elements.version.value,siren=form.elements.siren.value;button.disabled=true;try{const result=await API.json('POST','/api/activities/lookup',{siren});if(!form.isConnected||form.elements.siren.value!==siren)return;form.elements.code.value=result.code;label();form.querySelector('[data-activity-status]').textContent=`${result.company} · code proposé ${result.code}. Vérifiez la nomenclature et confirmez avec « Enregistrer ».`;}catch(e){report(e)}finally{if(button.isConnected)button.disabled=false}};
  form.querySelector('[data-activity-clear]').onclick=()=>{form.elements.code.value='';label()};
  form.onsubmit=async event=>{event.preventDefault();const button=form.querySelector('[type=submit]');button.disabled=true;try{await API.json('POST','/api/families/'+encodeURIComponent(id)+'/activity',{code:form.elements.code.value,version:form.elements.version.value});API.invalidate();root.closeModal();root.toast('Activité enregistrée');await root.openFamily(id,'overview')}catch(e){report(e);button.disabled=false}};
  await load();
 }
 doc.addEventListener('click',event=>{const b=event.target.closest('[data-activity-edit]');if(b)void edit(b.dataset.activityEdit,{code:b.dataset.activityCode||'',version:b.dataset.activityVersion||''}).catch(e=>root.toast(e.message))});
 root.addEventListener('sie:context-change',()=>void mount());
})(window);
