(function(root){
 'use strict';
 const E=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fold=value=>String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 const countLabel=n=>n+' dossier'+(n>1?'s':'');
 function menuModel(entries=[],current='',{known=true,currentLabel=current}={}){
  const found=new Map();
  for(const row of Array.isArray(entries)?entries:[]){const count=Number(row?.count);if(typeof row?.value!=='string'||!row.value||!Number.isInteger(count)||count<=0||found.has(row.value))continue;found.set(row.value,{value:row.value,label:String(row.label||row.value),count})}
  const result=[...found.values()].sort((a,b)=>b.count-a.count||a.label.localeCompare(b.label,'fr'));
  if(current&&!found.has(current))result.push({value:current,label:currentLabel||current,count:known?0:null,currentOnly:true});
  return result;
 }
 function optionsHTML(rows,current='',{emptyLabel='Choisir'}={}){return `<option value="">${E(emptyLabel)}</option>`+rows.map(row=>`<option value="${E(row.value)}"${row.value===current?' selected':''}>${E(row.label+(row.count===null?'':' · '+countLabel(row.count)))}</option>`).join('')}
 function catalogueMatches(catalogues,query='',{version='NAFRev2',limit}={}){
  const text=fold(query).trim(),code=text.replace(/[^0-9a-z]/g,'');
  return catalogues.filter(cat=>cat.version===version).flatMap(cat=>cat.activities.map(item=>({...item,version:cat.version}))).filter(item=>!text||fold(item.label).includes(text)||fold(item.code).includes(text)||(code&&item.code.replace(/[^0-9a-z]/gi,'').toLowerCase().includes(code))).slice(0,limit|| (text?60:12));
 }
 function choicePatch(kind,value){
  value=String(value||'').trim();if(!value||value.length>250)throw Error('Renseignez une valeur de 1 à 250 caractères.');
  if(kind==='activity'){const match=/^(NAFRev2|NAF2025):(\d{2})\.\d{2}[A-Z]$/.exec(value);if(!match)throw Error('Choisissez un code NAF du catalogue.');return {sector:match[1]+':'+match[2],activity:value}}
  if(kind==='region')return {region:value,city:'',sie:''};
  if(kind==='city')return {city:value,sie:''};
  if(kind==='sie')return {sie:value};
  throw Error('Critère non reconnu.');
 }
 function accepts(data,filters){const same=(a,b)=>String(a||'')===String(b||'');return ['region','city','sie','sector','activity','naf_version','exclude'].every(key=>same(data?.filters?.[key],filters[key]))&&same(data?.procedure,filters.procedure)&&same(data?.year,filters.year)}
 const api={menuModel,optionsHTML,catalogueMatches,choicePatch,accepts};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;root.SIEGateDiscovery=api;
 if(!root.document)return;
 const doc=root.document,fields=[['region','regions','Région'],['city','cities','Ville'],['sie','sies','SIE'],['sector','sectors','Secteur'],['activity','activities','Code NAF']];
 api.attach=function({node,getContext,getFilters,onChoose,catalogues=[],selectors={},endpoint='/api/local-context/options'}){
  let sequence=0,lastSignature='',data=null,cats=catalogues;
  const selector=key=>selectors[key]||(['region','city','sie'].includes(key)?`[data-local-geo=${key}]`:`[data-local-${key}]`);
  function currentLabel(key,value){if(!['sector','activity'].includes(key))return value;const [version,code]=String(value||'').split(':'),cat=cats.find(c=>c.version===version),item=(key==='sector'?cat?.divisions:cat?.activities)?.find(x=>x.code===code);return item?code+' · '+item.label:value}
  function render(known){
   const context=getContext();
   for(const [key,facet] of fields){
    const control=node.querySelector(selector(key));if(!control)continue;
    const rows=menuModel(data?.facets?.[facet],context[key]||'',{known,currentLabel:currentLabel(key,context[key])});
    if(control.tagName==='SELECT'){
     const emptyLabel=key==='region'?'Choisir une région':key==='sector'?'Choisir un secteur':key==='activity'?'Toutes les sous-activités':'Tous';
     control.innerHTML=optionsHTML(rows,context[key]||'',{emptyLabel});control.value=context[key]||'';
     control.disabled=key==='activity'?!context.sector&&!context.activity:false;
    }else{
     const list=node.querySelector('#'+control.getAttribute('list'));if(list)list.innerHTML=rows.filter(row=>row.count>0).map(row=>`<option value="${E(key==='activity'&&control.hasAttribute('data-brief-activity')?row.value.split(':')[1]||row.value:row.value)}" label="${E(row.label+' · '+countLabel(row.count))}"></option>`).join('');
    }
    const hint=node.querySelector(`[data-discovery-count=${key}]`);if(hint){const row=rows.find(row=>row.value===context[key]),positive=rows.filter(row=>row.count>0).length;hint.textContent=!known?'Volumes en cours de chargement…':row?countLabel(row.count)+' dans ce périmètre':positive+' choix avec des dossiers'}
   }
   const hint=node.querySelector('[data-local-activity-status]');
   if(hint&&known){const missing=Number(data?.unclassified?.activity||0),any=(data?.facets?.sectors||[]).length;hint.innerHTML=(!any?'Aucun secteur renseigné dans ce périmètre. ':'')+(missing?E(countLabel(missing)+' sans activité renseignée. '):'')+(missing||!any?(context.family_id?`<button type="button" class="textBtn" data-activity-edit="${E(context.family_id)}">Renseigner l’activité de ce dossier</button>`:'<button type="button" class="textBtn" data-exploration-continue>Choisir un dossier à qualifier →</button>'):'')}
  }
  for(const [key,,label] of fields){
   const control=node.querySelector(selector(key));if(!control)continue;const holder=control.closest('label');
   if(control.hasAttribute?.('data-brief-city')&&!control.getAttribute('list')){const list=doc.createElement('datalist');list.id='missionBriefCityOptions-'+(node.closest('#missionIntakeForm')?'control':'rpc');control.setAttribute('list',list.id);control.after(list)}
   if(!holder||holder.querySelector('[data-discovery-count]'))continue;
   holder.insertAdjacentHTML('beforeend',`<small class="discoveryChoiceSummary" data-discovery-count="${key}"></small>${key==='sector'?'':`<button type="button" class="discoveryAdd" data-discovery-add="${key}">+ ${key==='activity'?'Rechercher un autre code NAF':'Ajouter '+(key==='region'?'une région':key==='city'?'une ville':'un SIE')}</button>`}`);
  }
  async function refresh({force=false}={}){
   const filters={...getFilters()},signature=JSON.stringify(filters);
   if(!force&&signature===lastSignature)return;lastSignature=signature;const token=++sequence;data=null;render(false);
   try{
    const result=await root.API.call(endpoint+'?'+new URLSearchParams(filters),{cacheTtl:0});
    if(token!==sequence||!node.isConnected||signature!==JSON.stringify(getFilters()))return;
    if(!accepts(result,filters))throw Error('Les volumes reçus ne correspondent pas à vos critères. Réessayez la recherche.');
    data=result;render(true);
   }catch(error){if(token!==sequence||!node.isConnected)return;lastSignature='';const hint=node.querySelector('[data-local-activity-status]');if(hint)hint.textContent=error.status===404?'Relancez SIE Gate pour charger les choix et leurs volumes.':'Volumes indisponibles. Vous pouvez réessayer ou saisir un nouveau critère.';node.querySelectorAll('[data-discovery-count]').forEach(el=>el.textContent='Volume indisponible')}
  }
  function openAdd(kind){
   const intake=doc.querySelector('#missionIntakeForm'),rpcFamily=doc.querySelector('[data-rpc-context=family_id]'),newDraft=intake?.querySelector('[name=mode]:checked')?.value==='new'&&!intake.elements.company.matches(':disabled');
   const base=getContext(),context={...base,family_id:rpcFamily?rpcFamily.value:intake?(newDraft?'':intake.elements.family_id.value):base.family_id},isActivity=kind==='activity',title=isActivity?'Rechercher un code NAF':kind==='region'?'Ajouter une région':kind==='city'?'Ajouter une ville':'Ajouter un SIE';
   root.modal(`<section class="discoveryAddDialog"><h2>${title}</h2><p>${isActivity?'Retrouvez un code officiel par numéro ou par activité.':'Cette valeur sera utilisée pour votre recherche.'}</p><form id="discoveryAddForm">${isActivity?'<label class="field"><span>Nomenclature</span><select name="version"><option value="NAFRev2">NAF rév. 2</option><option value="NAF2025">NAF 2025</option></select></label>':''}<label class="field"><span>${isActivity?'Code ou activité':title.replace('Ajouter ','')}</span><input name="query" autocomplete="off" maxlength="150" required placeholder="${isActivity?'Ex. 62.01Z ou programmation':kind==='city'?'Ex. Rennes':kind==='region'?'Ex. Bretagne':'Nom du service'}"${!isActivity?' list="discoveryNewValues"':''}></label>${isActivity?'<div class="discoveryCatalogueResults" role="list" aria-label="Codes NAF disponibles"></div>':'<datalist id="discoveryNewValues"></datalist>'}<p class="discoveryFacetHint" data-discovery-add-status role="status"></p>${newDraft?`<label class="discoveryUseDraft"><input type="checkbox" name="useDraft" checked> Renseigner aussi cette ${isActivity?'activité':'information'} sur le nouveau dossier</label>`:''}<div class="formActions"><button class="btn" type="submit">${isActivity?'Utiliser ce code':'Utiliser pour la recherche'}</button><button class="btn secondary" type="button" data-discovery-cancel>Annuler</button></div>${context.family_id&&isActivity?`<p>Pour enregistrer l’activité sur la fiche : <button type="button" class="textBtn" data-activity-edit="${E(context.family_id)}">Renseigner / corriger le dossier</button></p>`:'<p class="discoveryFacetHint">La recherche seule ne modifie aucun dossier enregistré.</p>'}</form></section>`,true);
   const form=doc.querySelector('#discoveryAddForm');if(!form)return;let selected=null;
   if(isActivity){form.elements.version.value=String(context.activity||'').split(':')[0]||'NAFRev2';if(!['NAFRev2','NAF2025'].includes(form.elements.version.value))form.elements.version.value='NAFRev2'}
   function update(){
    const text=form.elements.query.value.trim(),status=form.querySelector('[data-discovery-add-status]');
    if(isActivity){const version=form.elements.version.value,matches=catalogueMatches(cats,text,{version}),normal=text.replace(/[^0-9a-z]/gi,'').toUpperCase();selected=matches.find(item=>item.code.replace(/\W/g,'')===normal)||null;
     form.querySelector('.discoveryCatalogueResults').innerHTML=matches.map(item=>{const value=item.version+':'+item.code,count=data?.facets?.activities?.find(row=>row.value===value)?.count;return `<button type="button" role="listitem" data-discovery-code="${E(item.code)}"><b>${E(item.code)}</b><span>${E(item.label)}</span>${Number.isInteger(count)?`<small>${E(countLabel(count))}</small>`:''}</button>`}).join('')||'<p>Aucun code correspondant dans cette nomenclature.</p>';
     status.textContent=selected?selected.label:'Choisissez un code dans les résultats.';form.querySelector('[type=submit]').disabled=!selected;const qualify=form.querySelector('[data-activity-edit]');if(qualify){qualify.dataset.activityCode=selected?.code||'';qualify.dataset.activityVersion=selected?.version||''}
    }else status.textContent='Une nouvelle valeur peut ne pas encore avoir de dossier comparable.';
   }
   if(!isActivity){const values=kind==='region'?root.SIEGateReferences.regions(root.state?.options?.regions||[]):(root.state?.options?.[kind==='city'?'cities':'sies']||[]);form.querySelector('datalist').innerHTML=values.map(value=>`<option value="${E(value)}"></option>`).join('')}
   form.elements.query.oninput=update;if(isActivity)form.elements.version.onchange=update;
   form.addEventListener('click',event=>{const item=event.target.closest('[data-discovery-code]');if(item){form.elements.query.value=item.dataset.discoveryCode;update()}if(event.target.closest('[data-discovery-cancel]'))root.closeModal()});
   form.onsubmit=event=>{event.preventDefault();if(!form.reportValidity()||(isActivity&&!selected))return;if(!node.isConnected){root.closeModal();return}const value=isActivity?selected.version+':'+selected.code:form.elements.query.value.trim(),patch=choicePatch(kind,value);if(form.elements.useDraft?.checked&&intake?.isConnected){const inputs=isActivity?{naf_code:selected.code,naf_version:selected.version}:patch;for(const [key,val] of Object.entries(inputs)){const input=intake.elements.namedItem(key);if(input){if(input.tagName==='SELECT'&&val&&![...input.options].some(option=>option.value===val))input.add(new Option(val,val));input.value=val;const optional=input.closest('details');if(optional)optional.open=true;input.dispatchEvent(new Event('change',{bubbles:true}))}}}root.closeModal();onChoose(patch,kind)};
   update();form.elements.query.focus();
  }
  node.addEventListener('click',event=>{const add=event.target.closest('[data-discovery-add]');if(add){event.preventDefault();openAdd(add.dataset.discoveryAdd)}});
  render(false);
  return {refresh,setCatalogues(value){cats=value;if(data)render(true)},retire(){sequence++;lastSignature='';data=null;node.querySelectorAll('[data-discovery-count]').forEach(el=>el.textContent='Actualisation des volumes…')},dispose(){sequence++}};
 };
})(typeof window!=='undefined'?window:globalThis);
