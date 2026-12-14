/* Shared dossier brief for CF/DIC and RPC. Pure helpers never save data. */
(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const years=value=>[...new Set(String(value||'').match(/\b(?:19|20)\d{2}\b/g)||[])];
 const mode=d=>d.mode||(d.family_id?'existing':'new');
 function activity(code){const value=String(code||'').trim().toUpperCase().replace(/^(\d{2})(\d{2}[A-Z])$/,'$1.$2');return /^\d{2}\.\d{2}[A-Z]$/.test(value)?value:''}
 function context(d={},family={}){
  const existing=mode(d)==='existing',scope=existing?family.scope_resolution||{}:{};
  const value=(key,fallback='')=>Object.hasOwn(d,key)?String(d[key]||'').trim():String(existing?fallback:'');
  const code=activity(value('naf_code',family.naf_code)),version=value('naf_version',family.naf_version)||'NAFRev2';
  const fiscal=String(d.fiscal_years??d.year??''),allYears=years(fiscal);
  const chosen=d.comparison_year===undefined?(allYears.length===1?allYears[0]:''):String(d.comparison_year||'');
  const sector=value('sector',code?version+':'+code.slice(0,2):'');
  const c={mode:mode(d),family_id:existing?String(d.family_id||''):'',company:existing?String(family.company_display||d.existing_company||''):String(d.company||''),region:value('region',scope.region||family.manual_region),city:value('city',family.manual_city),sie:value('sie',scope.sie||family.manual_sie),inspector:value('inspector',scope.inspector||family.manual_inspector),sector:/^(NAFRev2|NAF2025):\d{2}$/.test(sector)?sector:(code?version+':'+code.slice(0,2):''),activity:code?version+':'+code:'',naf_version:version,procedure:d.procedure||'CF',year:allYears.includes(chosen)?chosen:'',years:allYears,fiscal_years:fiscal};
  c.questions=['CF','DIC'].includes(c.procedure)?String(d.summary||''):'';c.objective=['RPC','RESCRIT'].includes(c.procedure)?String(d.summary||''):'';c.response_plan=String(d.response_plan||'');
  c.scope_key=JSON.stringify([c.mode,c.family_id,c.company,c.region,c.city,c.sie,c.sector,c.activity,c.procedure,c.year,c.years]);return c;
 }
 function payload(d={}){
  const fresh=mode(d)==='new',procedure=d.procedure||'CF';
  const initial=d.summary||(procedure==='RPC'?'Préparation de la réclamation, non déposée':procedure==='RESCRIT'?'Préparation de la demande d’avis, non déposée':'');
  const summary=initial+(d.response_plan?'\n\nRéponse en préparation :\n'+d.response_plan:'');
  return {...(d.deliverable||d.due_date||d.due_kind?{deliverable:d.deliverable||'',due_date:d.due_date||'',due_kind:d.due_kind||''}:{}),...(fresh&&(d.affiliation_kind||d.affiliation_service)?{affiliation_kind:d.affiliation_kind||'',affiliation_service:d.affiliation_service||''}:{}),request_id:d.request_id,family_id:fresh?'':d.family_id||'',company:fresh?d.company||'':'',siren:fresh?d.siren||'':'',region:fresh?d.region||'':'',city:fresh?d.city||'':'',sie:fresh?d.sie||'':'',inspector:fresh?d.inspector||'':'',naf_code:fresh?d.naf_code||'':'',naf_version:fresh?d.naf_version||'NAFRev2':'',procedure,fiscal_years:String(d.fiscal_years??d.year??''),stage_code:procedure==='RPC'?'rpc_preparation':procedure==='RESCRIT'?'rescrit_preparation':d.stage_code,event_date:d.event_date||'',summary};
 }
 function dossierHtml(d={},o={},rpc=false){
  const kind=rpc?'rpc':'intake',current=mode(d),attr=key=>rpc?` data-rpc-context="${key}"`:'';
  const inspectorChoices=(o.inspectors||[]).filter(v=>String(v||'').trim()).map(v=>`<option value="${E(v)}"></option>`).join('');
  const choices=(items,selected)=>items.map(([v,label])=>`<option value="${E(v)}"${v===selected?' selected':''}>${E(label)}</option>`).join('');
  const cat=(o.activities||root.SIEGateReferenceData?.activities||{})[d.naf_version||'NAFRev2']||{};
  const sectors=(cat.divisions||[]).map(x=>[(d.naf_version||'NAFRev2')+':'+x.code,x.code+' · '+x.label]);
  if(d.sector&&!sectors.some(([v])=>v===d.sector))sectors.push([d.sector,d.sector.split(':').at(-1)]);
  return `<div class="missionBrief" data-mission-brief><div class="missionMode"><label><input type="radio" name="mode" value="new"${attr('mode')}${current==='new'?' checked':''}> Nouveau dossier</label><label><input type="radio" name="mode" value="existing"${attr('mode')}${current==='existing'?' checked':''}> Dossier existant</label></div>
   <div data-${kind}-new${current==='new'?'':' hidden'}><label class="field"><span>Société</span><input name="company"${attr('company')} value="${E(d.company)}" maxlength="250"${current==='new'?' required':''} placeholder="Nom de la société"></label><div class="missionExistingCheck" data-mission-existing-check aria-live="polite"></div></div>
   <div data-${kind}-existing${current==='existing'?'':' hidden'}><label class="field"><span>Dossier</span><select name="family_id"${attr('family_id')}${current==='existing'?' required':''}><option value="">Choisir un dossier</option>${choices((o.families||[]).map(f=>[f.id,f.company_display]),d.family_id)}</select></label>${rpc?'':`<button type="button" class="btn secondary small" data-mission-open-selected${d.family_id?'':' disabled'}>Ouvrir le parcours complet</button>`}</div>
   <div class="missionBriefGrid"><label class="field"><span>Région</span><input name="region" data-brief-region${attr('region')} value="${E(d.region)}" list="${kind}BriefRegions" placeholder="Choisir ou ajouter une région"><datalist id="${kind}BriefRegions">${(o.regions||[]).map(x=>`<option value="${E(x)}"></option>`).join('')}</datalist></label>
    <label class="field"><span>Ville</span><input name="city" data-brief-city${attr('city')} value="${E(d.city)}" list="${kind}BriefCities" maxlength="150" placeholder="Ex. Nancy"><datalist id="${kind}BriefCities"></datalist></label>
    <label class="field"><span>SIE identifié</span><input name="sie" data-brief-sie${attr('sie')} value="${E(d.sie)}" list="${kind}BriefSies" placeholder="Choisir ou ajouter un SIE"><datalist id="${kind}BriefSies">${(o.sies||[]).map(x=>`<option value="${E(x)}"></option>`).join('')}</datalist></label>
    <label class="field"><span>Inspecteur / contrôleur connu</span><input name="inspector" data-brief-inspector${attr('inspector')} value="${E(d.inspector)}" list="${kind}BriefInspectors" placeholder="Choisir ou saisir un inspecteur"><datalist id="${kind}BriefInspectors">${inspectorChoices}</datalist><small>Optionnel : renseignez-le uniquement s’il est connu avec certitude.</small></label>
    <div data-brief-affiliation class="formGrid span2"${current==='new'?'':' hidden'}>${root.SIEGateParticipants?.affiliationFields(d.affiliation_kind,d.affiliation_service,rpc)||''}</div>
    <label class="field"><span>Secteur d’activité</span><select name="sector" data-brief-sector${attr('sector')}><option value="">À préciser</option>${choices(sectors,d.sector||context(d).sector)}</select></label>
    <label class="field"><span>Code NAF / sous-activité</span><input name="naf_code" data-brief-activity${attr('naf_code')} value="${E(d.naf_code)}" list="${kind}BriefActivities" maxlength="12" placeholder="Ex. 62.01Z" autocomplete="off"><datalist id="${kind}BriefActivities">${(cat.activities||[]).map(x=>`<option value="${E(x.code)}">${E(x.label)}</option>`).join('')}</datalist></label></div>
   <p class="missionBriefExistingNote" data-brief-existing-note${current==='existing'?'':' hidden'}>Ces critères servent à comparer le dossier. L’identité enregistrée reste inchangée.</p>
   <details class="missionOptionalFields"><summary>Informations avancées <small>Facultatif</small></summary><div class="formGrid"><label class="field"><span>SIREN</span><input name="siren"${attr('siren')} value="${E(d.siren)}" inputmode="numeric" maxlength="9"></label><label class="field"><span>Nomenclature NAF</span><select name="naf_version"${attr('naf_version')}>${choices([['NAFRev2','NAF rév. 2'],['NAF2025','NAF 2025']],d.naf_version||'NAFRev2')}</select></label></div></details></div>`;
 }
 function comparisonYearHtml(d={},rpc=false){
  const c=context(d),attr=rpc?' data-rpc-context="comparison_year"':'';
  return `<label class="field missionComparisonYear"><span>Exercice pour les comparaisons</span><select name="comparison_year" data-brief-year${attr}><option value="">Tous les exercices du corpus</option>${c.years.map(y=>`<option value="${y}"${c.year===y?' selected':''}>${y}</option>`).join('')}</select><small>Le choix affine les comparables et conserve tous les exercices du dossier.</small></label>`;
 }
 const api={activity,years,mode,context,payload,dossierHtml,comparisonYearHtml};if(typeof module!=='undefined'&&module.exports)module.exports=api;root.SIEGateMissionBrief=api;
})(typeof window!=='undefined'?window:globalThis);
