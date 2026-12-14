(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const meaningful=v=>v&&!/^(?:à qualifier|non localis|à préciser|a qualifier)/i.test(v);
 function scopes(c){return [['region','Région',c.region],['city','Ville',c.city],['sie','SIE',c.sie],['sector','Secteur',c.sector],['activity','Sous-activité',c.activity]].filter(([, ,v])=>meaningful(v)).map(([type,label,value])=>({type,label,value}))}
 function contextFilters(c,s={}){const depth=s.type||'sie';return {region:['region','city','sie'].includes(depth)?c.region||'':'',city:['city','sie'].includes(depth)?c.city||'':'',sie:depth==='sie'?c.sie||'':'',sector:c.sector||'',activity:c.activity||'',procedure:s.procedure||'',year:s.year||''}}
 function missionFilters(c={}){
  const f=Object.fromEntries(['region','city','sie','sector','activity'].map(key=>[key,meaningful(c[key])?String(c[key]).trim():'']));
  return {...f,naf_version:f.sector||f.activity?String(c.naf_version||f.activity.split(':')[0]||f.sector.split(':')[0]||''):'',procedure:String(c.procedure||''),year:/^(?:19|20)\d{2}$/.test(String(c.year||''))?String(c.year):''};
 }
 function acceptsMissionContext(data,c){
  const requested={...missionFilters(c),exclude:String(c.family_id||'')};
  if(!data?.context||!['territory','sector','cross'].every(axis=>!data.axes?.[axis]||Array.isArray(data.axes[axis].cases)))return false;
  if(!Object.keys(requested).every(key=>String(data.context[key]||'')===requested[key]))return false;
  return !requested.exclude||!Object.values(data.axes||{}).some(result=>(result.cases||[]).some(item=>String(item.family_id||'')===requested.exclude));
 }
 function pickScope(available,type){const exact=available.find(x=>x.type===type);if(exact)return exact;const order=['region','city','sie'],geo=available.filter(x=>order.includes(x.type));return geo.filter(x=>order.indexOf(x.type)<=order.indexOf(type)).at(-1)||geo[0]||available.find(x=>x.type==='activity')||available[0]}
 function acceptsFilters(data,filters,local=false,scope=null){const applied=local?data?.filters:data?.scope?.cross_filters,meta=local?data:data?.scope,eq=(a,b)=>String(a||'')===String(b||'');return ['region','city','sie','sector','activity','naf_version'].every(k=>eq(applied?.[k],filters[k]))&&eq(meta?.procedure,filters.procedure)&&eq(meta?.year,filters.year)&&(!scope||eq(local?data?.scope_type:meta?.type,scope.type)&&eq(local?data?.scope_value:meta?.value,scope.value))}
 function resultFailure(insights,similar){
  const failures=[insights,similar].filter(r=>r.status==='rejected');if(!failures.length)return null;
  if(failures.some(r=>r.reason?.code==='SERVICE_UPDATE_REQUIRED'))return {kind:'update',blocked:true,title:'Le service doit être relancé',message:'Cette fenêtre a été mise à jour, mais le service ouvert utilise encore une ancienne version ou ne confirme pas les critères choisis.'};
  if(failures.length===2)return {kind:'unavailable',blocked:true,title:'Recherche momentanément indisponible',message:'Le service ne répond pas à la recherche. Vos critères sont conservés ; vous pouvez réessayer.'};
  return {kind:'partial',blocked:false,title:'Une partie des résultats est indisponible',message:insights.status==='rejected'?'Les comparables restent disponibles. Les apprentissages n’ont pas pu être chargés.':'Les apprentissages restent disponibles. Les comparables n’ont pas pu être chargés.'};
 }
 function failureHTML(failure){return `<section class="localResultNotice" data-local-failure="${E(failure.kind)}" role="alert"><strong>${E(failure.title)}</strong><p>${E(failure.message)}</p>${failure.kind==='update'?'<ol><li>Fermez la console « SIE Gate » après la fin des analyses en cours.</li><li>Ouvrez <b>LANCER_IPBOX.bat</b>, puis revenez dans cette fenêtre.</li></ol>':''}<button type="button" class="btn secondary small" data-local-retry>Réessayer la recherche</button></section>`}
 const api={scopes,contextFilters,missionFilters,acceptsMissionContext,pickScope,acceptsFilters,resultFailure,failureHTML};if(typeof module!=='undefined'&&module.exports)module.exports=api;root.SIEGateLocalLearning=api;
 if(!root.document||!root.IPBox)return;
 const doc=root.document,choices=new Map(),draftGeography=new Map(),paths=new Map();let sequence=0,active=null,cards=[],related=null,lastBase=null,inputTimer,yearInputTimer,catalogues=[],lastKnowledge='',recovery=null,missionComparisons=null;
 const missionContext=()=>['control','learning'].includes(state.view)&&typeof root.WorkspaceMissions?.missionContext==='function'?root.WorkspaceMissions.missionContext():null;
 const missionReady=c=>!!c&&!c.loading&&['region','city','sie','sector','activity'].some(key=>missionFilters(c)[key]);
 const missionKey=c=>JSON.stringify([missionFilters(c),String(c.family_id||''),!!c.loading]);
 const draftKey=c=>state.view+'|'+(c.family_id||'new');
 const guided=()=>['learning','control'].includes(state.view);
 function pathFor(c){if(!guided())return null;const view=state.view;if(!paths.has(view))paths.set(view,root.SIEGateExploration.initial(c));const path=paths.get(view);if(!path.entry&&c.family_id)Object.assign(path,root.SIEGateExploration.initial(c));return path}
 const effective=c=>missionContext()?c:guided()?root.SIEGateExploration.project(c,pathFor(c)):c;
 const ready=c=>missionContext()?missionReady(c):!guided()||root.SIEGateExploration.ready(c,pathFor(c));
 const filtersFor=c=>missionContext()?missionFilters(c):contextFilters(effective(c),settings(c));
 function availableScopes(c){const all=scopes(effective(c)),geo=all.filter(x=>['region','city','sie'].includes(x.type));return guided()&&geo.length?geo:all}
 api.baseScopeKey=()=>lastBase?.scope_key;
 api.contextForFamily=fid=>active&&!active.loading&&active.family_id===fid&&ready(active)?filtersFor(active):null;
 api.searchState=fid=>active&&String(active.family_id||'')===String(fid||'')?{ready:!active.loading&&ready(active),filters:!active.loading&&ready(active)?filtersFor(active):null}:null;
 function withDraft(c){
  let geo=draftGeography.get(draftKey(c))||{};
  const form=doc.querySelector('#missionIntakeForm');
  if(state.view==='control'&&form?.querySelector('[name=mode]:checked')?.value==='new')geo={...Object.fromEntries(['region','city','sie'].map(k=>[k,form.elements.namedItem(k)?.value.trim()||''])),...geo};
  const merged={...c,...geo};merged.scope_key=JSON.stringify([c.scope_key,merged.region,merged.city,merged.sie,merged.sector,merged.activity]);return merged;
 }
 function settings(c){const key=c.family_id+'|'+state.view;if(!choices.has(key))choices.set(key,{type:'sie',procedure:missionContext()?c.procedure||'':state.view==='learning'?'RPC':state.view==='control'?doc.querySelector('#missionIntakeForm [name=procedure]')?.value||'CF':'',year:missionContext()?c.year||'':state.view==='learning'?(doc.querySelector('[data-rpc-context=year]')?.value||''):''});return choices.get(key)}
 function activityLabel(value){const [version,code]=String(value||'').split(':'),cat=catalogues.find(c=>c.version===version),item=code?.includes('.')?cat?.activities.find(a=>a.code===code):cat?.divisions.find(d=>d.code===code);return item?code+' · '+item.label:code||value||''}
 api.activityLabel=activityLabel;
 function selectedScope(c,available){const s=settings(c),geo=available.filter(x=>['region','city','sie'].includes(x.type));return pickScope(available,guided()&&geo.length&&!['region','city','sie'].includes(s.type)?s.geographyType||geo.at(-1).type:s.type)}
 function syncKnowledge(c){
  if(state.view!=='learning'||!root.RPCKnowledgeContext)return;
  const hub=doc.querySelector('.ihHub');if(hub)hub.dataset.explorationReady=String(ready(c));
  if(!ready(c)){lastKnowledge='';root.RPCKnowledgeContext.suspend();return}
  const filters=filtersFor(c),signature=JSON.stringify([c.family_id,filters]),snapshot=root.RPCKnowledgeContext.snapshot();
  if(!snapshot.suspended&&Object.keys(filters).every(k=>String(filters[k]||'')===String(snapshot[k]||''))){lastKnowledge=signature;return}lastKnowledge=signature;
  void root.RPCKnowledgeContext.apply({...filters,keepHeader:true}).catch(e=>{lastKnowledge='';root.toast?.(e.message)});
 }
 let catalogueRequest=null;
 function holdComparables(){sequence++;related=null;cards=[];recovery=null;doc.querySelector('.localLearningPanel')?.discoveryChoices?.retire();const results=doc.querySelector('.localLearningPanel [data-local-results]');if(results)results.innerHTML='<p role="status">Actualisation des comparables pour vos critères…</p>';if(state.view==='learning')root.RPCKnowledgeContext?.suspend()}
 function activityFields(node,c){
  const area=doc.createElement('div');area.className='localActivityFields';
  area.innerHTML='<label><span>Secteur d’activité</span><select data-local-sector aria-label="Secteur d’activité"><option value="">Tous les secteurs</option></select></label><label><span>Sous-activité / code NAF</span><select data-local-activity aria-label="Sous-activité / code NAF"><option value="">Toutes les sous-activités</option></select></label><small data-local-activity-status></small>';
  const slot=node.querySelector('[data-exploration-slot=activity]');if(slot)slot.append(area);else node.querySelector('.localLearningControls').before(area);
  function fill(){
   if(!area.isConnected)return;
   node.discoveryChoices?.setCatalogues(catalogues);
  }
  if(catalogues.length){fill();return}
  if(!catalogueRequest)catalogueRequest=root.SIEGateReferences.catalogues().then(data=>{catalogues=data;return data}).catch(e=>{catalogueRequest=null;throw e});
  void catalogueRequest.then(fill).catch(e=>{if(area.isConnected)area.querySelector('[data-local-activity-status]').textContent=e.message});
 }
 function learningResultsHTML(data,c){
  const summary=data.summary||{},approved=data.manager_validated_cards||[],pending=data.learning_candidates||[];
  const knowledge=approved.length?`<section class="localApprovedKnowledge"><h3>Connaissances approuvées · ${approved.length}</h3>${approved.map(card=>`<article><b>${E(card.title)}</b><p>${E(card.observation)}</p><p><strong>Recommandation :</strong> ${E(card.recommendation)}</p><button type="button" class="btn secondary small" data-local-revise="${Number(card.id)}">Proposer une correction</button></article>`).join('')}</section>`:'';
  const proposals=pending.length?`<details><summary>${pending.length} proposition(s) en cours de revue</summary>${pending.map(card=>`<article><b>${E(card.theme)}</b><p>${E(card.statement)}</p><button type="button" class="btn secondary small" data-action="review-learning" data-id="${Number(card.id)}">Relire / corriger</button></article>`).join('')}</details>`:'';
  return `<p class="localLearningSummary">Apprentissages du périmètre · ${Number(summary.adverse_documented_families)||0} dossier(s) avec motifs confirmés · ${Number(summary.distinct_themes)||0} thème(s)</p>${(data.insights||[]).slice(0,5).map(i=>`<article><b>${E(i.theme)}</b><div>${(i.evidence||[]).slice(0,4).map(e=>`<button type="button" class="localEvidenceLink" data-action="open-family-tab" data-id="${E(e.family_id)}" data-tab="analysis">${E(e.company)} · ${E((e.fiscal_years||[]).join(', '))} →</button>${(e.documents||[]).slice(0,2).map(d=>`<button type="button" class="localEvidenceLink" data-action="view-document" data-id="${Number(d.id)}">Pièce : ${E(d.filename)} ↗</button>`).join('')}`).join('')}</div></article>`).join('')||'<p>Aucun motif confirmé dans ce périmètre et cette procédure. Vous pouvez élargir le filtre ou compléter les pièces.</p>'}${knowledge}${proposals}<div class="localLearningPropose"><span>Les nouvelles observations passent par une proposition et une revue humaine.</span><button type="button" class="btn secondary small" data-local-propose${c.family_id?'':' disabled title="Enregistrez le dossier avant de proposer un apprentissage."'}>Proposer un apprentissage</button></div>`;
 }
 function renderMissionComparisons(host,c){
  const slot=host.querySelector('[data-mission-comparables]');if(!slot)return;
  if(!missionComparisons){related=null;slot.innerHTML=root.SIEGateMissionComparisons.html({axes:{}},{activityLabel});return}
  const s=settings(c),chosen=root.SIEGateMissionComparisons.selection(missionComparisons,s.axisExplicit?s.axis:'');
  s.axis=chosen.axis;related=chosen.result;
  slot.innerHTML=root.SIEGateMissionComparisons.html(missionComparisons,{axis:s.axis,activityLabel});
 }
 async function loadMission(c,host){
  const token=++sequence,key=missionKey(c);related=null;cards=[];recovery=null;missionComparisons=null;
  if(!missionReady(c)){renderMissionComparisons(host,c);return}
  const filters=missionFilters(c),s=settings(c),scope=scopes(c).filter(x=>['region','city','sie'].includes(x.type)).at(-1)||{type:'global',value:''};
  const params=new URLSearchParams({...filters,scope_type:scope.type,scope_value:scope.value,limit:'12'});params.delete('year');if(filters.year)params.set('fiscal_year',filters.year);
  const similarParams=new URLSearchParams({...filters,exclude:c.family_id||'',limit:String(s.limit||20)});
  host.querySelector('[data-mission-comparables]').innerHTML='<p role="status">Recherche des cas utiles pour ce dossier…</p>';
  host.querySelector('[data-mission-insights]').innerHTML='<p role="status">Recherche des apprentissages du périmètre croisé…</p>';
  const insightsRequest=Promise.allSettled([API.call('/api/learning/insights?'+params,{cacheTtl:15000})]);
  const [similar]=await Promise.allSettled([API.call('/api/mission-comparables?'+similarParams,{cacheTtl:15000})]);
  if(token!==sequence||!host.isConnected||missionKey(missionContext()||{})!==key)return;
  if(similar.status==='fulfilled'&&acceptsMissionContext(similar.value,c)){missionComparisons=similar.value;renderMissionComparisons(host,c)}
  const [insights]=await insightsRequest;
  const current=missionContext();if(token!==sequence||!host.isConnected||!current||missionKey(current)!==key)return;
  const upgrade=()=>Object.assign(Error('Le service ne confirme pas les critères demandés.'),{code:'SERVICE_UPDATE_REQUIRED'});
  for(const [result,valid] of [[insights,()=>acceptsFilters(insights.value,filters,false,scope)],[similar,()=>acceptsMissionContext(similar.value,c)]]){
   if(result.status==='fulfilled'&&!valid()){result.status='rejected';result.reason=upgrade()}else if(result.status==='rejected'&&result.reason?.status===404)result.reason=upgrade();
  }
  const failure=resultFailure(insights,similar);
  if(failure)recovery={scope_key:c.scope_key,request_key:key,host,mission:true};
  if(failure?.blocked){host.querySelector('[data-mission-comparables]').innerHTML=failureHTML(failure);host.querySelector('[data-mission-insights]').innerHTML='';return}
  if(similar.status==='rejected')host.querySelector('[data-mission-comparables]').innerHTML=failureHTML(failure);
  if(insights.status==='fulfilled'){cards=insights.value.manager_validated_cards||[];host.querySelector('[data-mission-insights]').innerHTML=learningResultsHTML(insights.value,c)}else host.querySelector('[data-mission-insights]').innerHTML=failureHTML(failure);
 }
 function attachBriefDiscovery(host,c){
  const brief=doc.querySelector('[data-mission-brief]');if(!brief||!root.SIEGateDiscovery?.attach)return;
  if(!brief.missionDiscovery)brief.missionDiscovery=root.SIEGateDiscovery.attach({node:brief,catalogues,endpoint:'/api/mission-discovery-options',selectors:{region:'[data-brief-region]',city:'[data-brief-city]',sie:'[data-brief-sie]',sector:'[data-brief-sector]',activity:'[data-brief-activity]'},getContext:()=>missionContext()||c,getFilters:()=>{const context=missionContext()||c;return {...missionFilters(context),exclude:context.family_id||''}},onChoose:patch=>root.WorkspaceMissions.patchMissionContext(patch)});
  host.discoveryChoices=brief.missionDiscovery;
  if(!catalogues.length&&root.SIEGateReferences?.catalogues){if(!catalogueRequest)catalogueRequest=root.SIEGateReferences.catalogues().then(data=>{catalogues=data;return data}).catch(error=>{catalogueRequest=null;throw error});void catalogueRequest.then(data=>{if(brief.isConnected)brief.missionDiscovery?.setCatalogues(data)}).catch(()=>{})}
 }
 function mountMission(c){
  const where=doc.querySelector('[data-mission-comparison-slot]');if(!where)return;
  c=missionContext()||c;if(!c)return;
  let host=doc.querySelector('.localLearningPanel');
  if(host&&!where.contains(host)){host.discoveryChoices?.dispose();host.remove();host=null}
  if(!host){host=doc.createElement('section');host.className='localLearningPanel missionLocalLearning';host.innerHTML='<div data-local-results><div data-mission-comparables></div><details class="localComparableLearnings"><summary>Motifs et apprentissages du périmètre croisé</summary><div class="localComparableLearningsBody" data-mission-insights></div></details></div>';where.append(host)}
  active=c;lastBase=c;attachBriefDiscovery(host,c);
  const key=missionKey(c);if(host.dataset.contextKey===key){syncKnowledge(c);return}
  host.dataset.contextKey=key;clearTimeout(inputTimer);sequence++;related=null;cards=[];recovery=null;missionComparisons=null;
  host.discoveryChoices?.retire();root.RPCKnowledgeContext?.suspend();
  host.querySelector('[data-mission-insights]').innerHTML='';
  if(c.loading){host.querySelector('[data-mission-comparables]').innerHTML='<p role="status">Chargement du contexte du dossier…</p>';return}
  if(!missionReady(c)){renderMissionComparisons(host,c);void host.discoveryChoices?.refresh({force:true});syncKnowledge(c);return}
  host.querySelector('[data-mission-comparables]').innerHTML='<p role="status">Actualisation des cas utiles pour vos critères…</p>';
  inputTimer=setTimeout(()=>{const current=missionContext();if(!current||!host.isConnected||current.loading||missionKey(current)!==key)return;active=current;void host.discoveryChoices?.refresh();void loadMission(current,host);syncKnowledge(current)},250);
 }
 async function load(c,host){
  if(missionContext())return loadMission(missionContext(),host);
  const n=++sequence,s=settings(c),available=availableScopes(c),picked=selectedScope(c,available);related=null;cards=[];recovery=null;
  void host.discoveryChoices?.refresh();
  if(!ready(c)||!picked){host.querySelector('[data-local-results]').innerHTML='<p class="guidedEmptyPrompt">'+(pathFor(c)?.entry==='sector'?'Choisissez un secteur pour découvrir les cas comparables et les apprentissages.':pathFor(c)?.entry==='territory'?'Choisissez une région, une ville ou un SIE pour découvrir les cas utiles.':'Choisissez un point de départ ci-dessus. Vous pouvez aussi sélectionner directement un dossier.')+'</p>';syncKnowledge(c);return}
  s.type=picked.type;
  const filters=filtersFor(c),geoScope=['region','city','sie'].includes(picked.type);
  if(geoScope)s.geographyType=picked.type;
  const params=new URLSearchParams({...filters,scope_type:geoScope?picked.type:'global',scope_value:geoScope?picked.value:'',limit:'12'});params.delete('year');
  if(s.procedure)params.set('procedure',s.procedure);if(s.year)params.set('fiscal_year',s.year);
  host.querySelector('[data-local-results]').innerHTML='<p role="status">Recherche des apprentissages documentés…</p>';
  try{
   const localParams=new URLSearchParams({...filters,scope_type:picked.type,scope_value:picked.value,exclude:c.family_id||'',limit:String(s.limit||20)});
   const [insights,similar]=await Promise.allSettled([API.call('/api/learning/insights?'+params,{cacheTtl:0}),API.call('/api/local-context?'+localParams,{cacheTtl:0})]);
   if(n!==sequence||!host.isConnected||active?.scope_key!==c.scope_key)return;
   const upgrade=()=>Object.assign(Error('Le service ne confirme pas les critères demandés.'),{code:'SERVICE_UPDATE_REQUIRED'});
   for(const [result,isLocal] of [[insights,false],[similar,true]])if(result.status==='fulfilled'&&!acceptsFilters(result.value,filters,isLocal,{type:isLocal?picked.type:geoScope?picked.type:'global',value:isLocal||geoScope?picked.value:''})){result.status='rejected';result.reason=upgrade()}else if(result.status==='rejected'&&result.reason?.status===404)result.reason=upgrade();
   const failure=resultFailure(insights,similar);
   if(failure)recovery={scope_key:c.scope_key,host};
   if(failure?.blocked){host.querySelector('[data-local-results]').innerHTML=failureHTML(failure);return}
   const data=insights.status==='fulfilled'?insights.value:{summary:{adverse_documented_families:0,distinct_themes:0},insights:[]};
   related=similar.status==='fulfilled'?similar.value:null;
   host.querySelector('[data-local-results]').innerHTML=insights.status==='fulfilled'?learningResultsHTML(data,c):'';
   cards=data.manager_validated_cards||[];
   const relatedHtml=related?root.SIEGateComparables.html(related,{guided:guided(),activityLabel}):'';
   host.querySelector('[data-local-results]').insertAdjacentHTML('afterbegin',relatedHtml);
   if(failure)host.querySelector('[data-local-results]').insertAdjacentHTML('beforeend',failureHTML(failure));
   if(guided()&&related&&insights.status==='fulfilled'){const results=host.querySelector('[data-local-results]'),details=doc.createElement('details'),summary=doc.createElement('summary'),body=doc.createElement('div');details.className='localComparableLearnings';body.className='localComparableLearningsBody';summary.textContent='Motifs et apprentissages du périmètre · '+(data.summary.distinct_themes||0)+' thème(s)';for(const child of [...results.children])if(!child.classList.contains('localComparables'))body.append(child);details.append(summary,body);results.append(details)}
  }catch(error){if(n===sequence&&host.isConnected){related=null;cards=[];recovery={scope_key:c.scope_key,host};host.querySelector('[data-local-results]').innerHTML=failureHTML(resultFailure({status:'rejected',reason:error},{status:'rejected',reason:error}))}}
 }
 function retryResults(){
  if(recovery?.mission){const current=missionContext();if(!current||!recovery.host.isConnected||missionKey(current)!==recovery.request_key)return;const host=recovery.host;API.invalidate('/api/mission-comparables');API.invalidate('/api/learning/insights');void host.discoveryChoices?.refresh({force:true});root.RPCKnowledgeContext?.suspend();void loadMission(current,host);syncKnowledge(current);return}
  if(!active||!recovery?.host.isConnected||active.scope_key!==recovery.scope_key)return;const host=recovery.host;API.invalidate('/api/local-context');API.invalidate('/api/learning/insights');void host.discoveryChoices?.refresh({force:true});if(state.view==='learning')root.RPCKnowledgeContext?.suspend();void load(active,host);syncKnowledge(active);
 }
 root.addEventListener('focus',retryResults);
 root.addEventListener('ipbox:data-change',()=>{const host=doc.querySelector('.localLearningPanel');void host?.discoveryChoices?.refresh({force:true});const current=missionContext();if(current&&host&&missionReady(current))void loadMission(current,host)});
 doc.addEventListener('visibilitychange',()=>{if(doc.visibilityState==='visible')retryResults()});
 const panelSignature=c=>JSON.stringify([c.scope_key,settings(c).procedure,settings(c).year,pathFor(c)]);
 function decorateJourney(node,c){
  if(!guided())return;
  const path=pathFor(c),area=doc.createElement('div');area.innerHTML=root.SIEGateExploration.header(path,state.view);node.replaceChildren(...area.childNodes,...node.childNodes);
  node.classList.add('guidedJourney');node.dataset.entry=path.entry;node.dataset.ready=String(ready(c));
  const criteria=doc.createElement('div');criteria.className='guidedCriteria';
  criteria.innerHTML='<section class="guidedCriterion" data-exploration-slot="geography"><h3>Quel territoire souhaitez-vous explorer ?</h3><p>Commencez par la région, puis précisez la ville ou le SIE si nécessaire.</p></section><section class="guidedCriterion" data-exploration-slot="activity"><h3>Quel secteur souhaitez-vous explorer ?</h3><p>Choisissez le secteur, puis une sous-activité pour affiner la recherche.</p></section>';
  const geography=node.querySelector('.localGeographyEditor');if(geography){const fields=geography.querySelector('.localGeographyFields');criteria.querySelector('[data-exploration-slot=geography]').append(fields);geography.remove()}
  node.querySelector('.localLearningControls').before(criteria);
  const primary=criteria.querySelector(`[data-exploration-slot=${path.entry==='sector'?'activity':'geography'}]`),secondary=criteria.querySelector(`[data-exploration-slot=${path.entry==='sector'?'geography':'activity'}]`);
  primary.classList.add('guidedPrimary');secondary.classList.add('guidedSecondary');primary.hidden=!path.entry;secondary.hidden=!path.entry||!path.cross;
  const cross=doc.createElement('label');cross.className='guidedCrossToggle';cross.hidden=!path.entry;cross.innerHTML=`<input type="checkbox" data-exploration-cross${path.cross?' checked':''}><span>${path.entry==='sector'?'Affiner par région, ville ou SIE':'Croiser avec un secteur d’activité'}</span>`;criteria.append(primary,cross,secondary);
  const controls=node.querySelector('.localLearningControls');controls.hidden=!path.entry;const scale=controls.querySelector('[data-local-scope]').closest('label');scale.querySelector('span').textContent='Échelle territoriale';scale.hidden=!['region','city','sie'].some(k=>meaningful(effective(c)[k]));
  const status=doc.createElement('p');status.className='guidedCriteriaStatus';status.dataset.explorationStatus='';controls.after(status);updateJourneyStatus(node,c);
  node.insertAdjacentHTML('beforeend','<div class="guidedContinuation"><span>Le dossier et ses pièces restent à votre main.</span><button type="button" class="btn secondary small" data-exploration-continue>Continuer · choisir le dossier →</button></div>');
 }
 function updateJourneyStatus(node,c){const status=node.querySelector('[data-exploration-status]');if(!status)return;node.dataset.ready=String(ready(c));status.hidden=!ready(c);const f=filtersFor(c);status.textContent='Votre recherche : '+[f.region,f.city,f.sie,activityLabel(f.activity||f.sector)].filter(Boolean).join(' · ');const scale=node.querySelector('[data-local-scope]')?.closest('label');if(scale)scale.hidden=['region','city','sie'].filter(k=>meaningful(effective(c)[k])).length<2}
 function mount(c){
  const mission=missionContext();if(mission){mountMission(mission);return}
  const previousBase=lastBase;lastBase=c;
  if(state.view==='learning'&&previousBase?.scope_key!==c.scope_key&&!settings(c).preserveSelectionYear){const year=doc.querySelector('[data-rpc-context=year]')?.value||'';settings(c).year=/^20\d{2}$/.test(year)?year:''}
  c=withDraft(c);active=c;
  if(!['control','learning','family'].includes(state.view))return;
  if(c.loading){sequence++;related=null;recovery=null;const previous=doc.querySelector('.localLearningPanel [data-local-results]');if(previous)previous.innerHTML='<p role="status">Chargement du dossier…</p>';root.RPCKnowledgeContext?.suspend();return}
  settings(c).preserveSelectionYear=false;
  const existing=doc.querySelector('.localLearningPanel'),where=state.view==='control'?doc.querySelector('#missionIntakeForm'):state.view==='learning'?doc.querySelector('.rpcPreparation'):doc.querySelector('.consultantTabPane[data-pane="analysis"]');if(!where)return;
  if(existing&&(where.contains(existing)||state.view==='control'&&where.previousElementSibling===existing)&&existing.dataset.contextKey===panelSignature(c)){void existing.discoveryChoices?.refresh();syncKnowledge(c);return}
  if(existing){existing.discoveryChoices?.dispose();existing.remove()}
  const s=settings(c),geo=availableScopes(c),node=doc.createElement('section');node.className='localLearningPanel';node.dataset.contextKey=panelSignature(c);
  node.innerHTML=`<header><div><h2>Repères et apprentissages locaux</h2><p>Les résultats ci-dessous suivent la localisation et l’activité choisies.</p></div></header><div class="localLearningControls"><label><span>Territoire / service</span><select data-local-scope>${geo.map(x=>`<option value="${x.type}"${s.type===x.type?' selected':''}>${x.label} · ${E(x.value)}</option>`).join('')}</select></label><label><span>Procédure</span><select data-local-procedure><option value="">Toutes les procédures</option>${[['CF','Contrôle fiscal'],['DIC','DIC'],['RPC','RPC'],['RESCRIT','Rescrit'],['CONTENTIEUX','Contentieux']].map(([k,v])=>`<option value="${k}"${s.procedure===k?' selected':''}>${v}</option>`).join('')}</select></label><label><span>Exercice des cas comparables</span><select data-local-year><option value="">Tous les exercices</option>${root.SIEGateComparables.availableYears(c,state.options||{},state.worklist||[],s.year).map(y=>`<option${s.year===y?' selected':''}>${E(y)}</option>`).join('')}</select></label></div><div data-local-results>${geo.length?'':'<p>Renseignez une région, une ville ou un SIE pour trouver des cas comparables.</p>'}</div>`;
  const editable=guided()||state.view==='control'&&!!c.family_id;
  if(editable)node.querySelector('header').insertAdjacentHTML('afterend',`<details class="localGeographyEditor" open><summary>Localisation de la recherche · modifier</summary><div class="localGeographyFields">${[['region','Région'],['city','Ville'],['sie','SIE']].map(([key,label])=>`<label><span>${label}</span>${key==='region'?`<select data-local-geo="region" aria-label="Région"><option value="">Choisir une région</option>${root.SIEGateReferences.regions(state.options?.regions||[],c.region).map(v=>`<option value="${E(v)}"${c.region===v?' selected':''}>${E(v)}</option>`).join('')}</select>`:`<input data-local-geo="${key}" value="${E(c[key]||'')}" list="local-${key}-options" placeholder="${label}"><datalist id="local-${key}-options">${(state.options?.[key==='city'?'cities':'sies']||[]).map(v=>`<option value="${E(v)}"></option>`).join('')}</datalist>`}</label>`).join('')}</div><small>Ces critères servent à explorer les cas. La fiche du dossier reste modifiable depuis sa qualification.</small></details>`);
  if(guided()){node.querySelector('header').remove();decorateJourney(node,c)}
  if(state.view==='control')where.before(node);else if(state.view==='learning')where.querySelector('.pageHead')?.after(node);else where.append(node);
  activityFields(node,c);
  node.discoveryChoices=root.SIEGateDiscovery.attach({node,getContext:()=>active||c,getFilters:()=>({...filtersFor(active||c),exclude:(active||c).family_id||''}),catalogues,onChoose(patch,kind){const key=draftKey(lastBase);draftGeography.set(key,{...(draftGeography.get(key)||{}),...patch});const s=settings(active);s.type=kind==='activity'?'activity':kind;sequence++;related=null;mount(lastBase)}});
  if(geo.length){const actual=selectedScope(c,geo);s.type=actual.type;node.querySelector('[data-local-scope]').value=s.type}
  void load(c,node);
  syncKnowledge(c);
 }
 root.addEventListener('sie:context-change',event=>mount(event.detail));
 root.addEventListener('sie:mission-brief-change',event=>{if(missionContext())mountMission(event.detail)});
 root.addEventListener('sie:knowledge-filter-change',event=>{
  if(missionContext()&&state.view==='learning'){const values=event.detail||{};root.WorkspaceMissions.patchMissionContext({...Object.fromEntries(['region','city','sie','sector','activity'].map(key=>[key,values[key]||''])),comparison_year:values.year||''});return}
  if(state.view!=='learning'||!lastBase)return;
  const values=event.detail,path=pathFor(active||lastBase),keys=path&&!path.cross?(path.entry==='sector'?['sector','activity']:['region','city','sie']):['region','city','sie','sector','activity'];draftGeography.set(draftKey(lastBase),{...(draftGeography.get(draftKey(lastBase))||{}),...Object.fromEntries(keys.map(k=>[k,values[k]||'']))});
  const s=settings(active||lastBase);s.year=values.year||'';s.procedure=values.procedure||'';s.type=values.sie?'sie':values.city?'city':values.region?'region':values.activity?'activity':values.sector?'sector':'region';
  mount(lastBase);
 });
 doc.addEventListener('change',event=>{
   if(missionContext())return;
   if(event.target.matches('[data-exploration-cross]')&&lastBase){pathFor(active).cross=event.target.checked;sequence++;related=null;mount(lastBase);return}
   if(event.target.matches('[data-local-geo]')&&lastBase){clearTimeout(inputTimer);const key=draftKey(lastBase),field=event.target.dataset.localGeo,value=event.target.value.trim(),values={...(draftGeography.get(key)||{}),[field]:value};if(field==='region'&&active.region!==value){values.city='';values.sie=''}if(field==='city'&&active.city!==value)values.sie='';draftGeography.set(key,values);settings(active).type=field;sequence++;related=null;mount(lastBase);return}
   if(event.target.matches('[data-rpc-context="year"]')&&active){clearTimeout(yearInputTimer);if(!/^(?:|20\d{2})$/.test(event.target.value))return;settings(active).year=event.target.value;lastKnowledge='';const host=doc.querySelector('.localLearningPanel');if(host)void load(active,host);syncKnowledge(active);return}
   if(event.target.matches('[data-local-sector],[data-local-activity]')&&lastBase){const key=draftKey(lastBase),values={...(draftGeography.get(key)||{})};if(event.target.matches('[data-local-sector]')){values.sector=event.target.value;values.activity=''}else values.activity=event.target.value;draftGeography.set(key,values);if(guided()&&!['region','city','sie'].some(k=>meaningful(effective(withDraft(lastBase))[k])))settings(active).type=values.activity?'activity':'sector';related=null;sequence++;mount(lastBase);return}
  if(event.target.matches('#missionIntakeForm [name="procedure"]')&&active){settings(active).procedure=event.target.value;const panel=doc.querySelector('.localLearningPanel');if(panel){panel.querySelector('[data-local-procedure]').value=event.target.value;void load(active,panel)}return}
   if(event.target.matches('#missionIntakeForm [name=region],#missionIntakeForm [name=city],#missionIntakeForm [name=sie]')){if(lastBase){const path=pathFor(active);if(!path.entry)path.entry='territory';draftGeography.set(draftKey(lastBase),{...(draftGeography.get(draftKey(lastBase))||{}),[event.target.name]:event.target.value.trim()});settings(active).type=event.target.name;mount(lastBase)}return}
   const host=event.target.closest('.localLearningPanel');if(!host||!active||event.target.matches('[data-local-geo]'))return;
  const s=settings(active);if(event.target.matches('[data-local-scope]'))s.type=event.target.value;if(event.target.matches('[data-local-procedure]'))s.procedure=event.target.value;if(event.target.matches('[data-local-year]'))s.year=event.target.value;
  void load(active,host);
  syncKnowledge(active);
 });
 doc.addEventListener('input',event=>{
  if(missionContext())return;
  if(event.target.matches('[data-rpc-context=year]')){clearTimeout(yearInputTimer);if(/^(?:|20\d{2})$/.test(event.target.value)){if(active)settings(active).year=event.target.value;holdComparables();yearInputTimer=setTimeout(()=>{if(event.target.isConnected)event.target.dispatchEvent(new Event('change',{bubbles:true}))},400)}return}
  const geo=event.target.closest('[data-local-geo]'),newField=event.target.matches('#missionIntakeForm [name=region],#missionIntakeForm [name=city],#missionIntakeForm [name=sie]');if(!geo&&!newField)return;
  clearTimeout(inputTimer);const panel=doc.querySelector('.localLearningPanel');holdComparables();
  if(lastBase){const key=draftKey(lastBase),field=geo?.dataset.localGeo||event.target.name;draftGeography.set(key,{...(draftGeography.get(key)||{}),[field]:event.target.value.trim()});const path=pathFor(active);if(path&&!path.entry)path.entry='territory'}
  if(active)settings(active).type=geo?.dataset.localGeo||event.target.name;
  inputTimer=setTimeout(()=>{
   if(!lastBase||!event.target.isConnected)return;
   if(geo){active=withDraft(lastBase);const available=availableScopes(active),select=panel.querySelector('[data-local-scope]');if(!select){mount(lastBase);return}const s=settings(active);select.innerHTML=available.map(x=>`<option value="${x.type}">${x.label} · ${E(x.value)}</option>`).join('');select.value=selectedScope(active,available)?.type||'';void load(active,panel);
    updateJourneyStatus(panel,active);syncKnowledge(active);panel.dataset.contextKey=panelSignature(active);
   }else mount(lastBase);
  },400);
 });
  doc.addEventListener('click',event=>{
   const axis=event.target.closest('[data-mission-comparison-axis]');if(axis&&missionContext()&&active&&missionComparisons){const value=axis.dataset.missionComparisonAxis;if(!Object.hasOwn(missionComparisons.axes||{},value))return;settings(active).axis=value;settings(active).axisExplicit=true;const host=doc.querySelector('.localLearningPanel');if(host)renderMissionComparisons(host,active);return}
   if(event.target.closest('[data-local-retry]')){retryResults();return}
   const more=event.target.closest('[data-comparables-limit]');if(more&&active){settings(active).limit=50;const panel=more.closest('.localLearningPanel');void load(active,panel);return}
   if(event.target.closest('[data-comparables-refine]')){doc.querySelector(missionContext()?'[data-brief-region]':'.guidedPrimary select,.guidedPrimary input,.localLearningControls select')?.focus({preventScroll:false});return}
   const entry=event.target.closest('[data-exploration-entry]');if(entry&&lastBase){Object.assign(pathFor(active),{entry:entry.dataset.explorationEntry,cross:false});related=null;sequence++;mount(lastBase);doc.querySelector('.guidedPrimary select,.guidedPrimary input')?.focus({preventScroll:true});return}
   if(event.target.closest('[data-exploration-continue]')){const target=state.view==='control'?doc.querySelector('#missionIntakeForm .missionFormSection'):doc.querySelector('.rpcContext');target?.scrollIntoView({block:'start',behavior:'smooth'});target?.querySelector('select,input')?.focus({preventScroll:true});return}
   const choose=event.target.closest('[data-exploration-family]');if(choose&&missionContext())return;if(choose&&active&&related?.cases.some(c=>c.family_id===choose.dataset.explorationFamily)){const fid=choose.dataset.explorationFamily,selection={...settings(active),preserveSelectionYear:true};draftGeography.set(state.view+'|'+fid,Object.fromEntries(['region','city','sie','sector','activity'].map(k=>[k,active[k]||''])));choices.set(fid+'|'+state.view,selection);choose.disabled=true;void root.WorkspaceMissions.chooseFamily(fid,{comparisonYear:selection.year}).then(()=>{doc.querySelector(state.view==='control'?'#missionIntakeForm .missionFormSection':'.rpcContext')?.scrollIntoView({block:'start',behavior:'smooth'})}).catch(e=>{root.toast?.(e.message);if(choose.isConnected)choose.disabled=false});return}
   if(event.target.closest('[data-local-digibot]')&&related&&active)void root.SIEGateAssistant.openForCases(related,missionContext()?{...active,...related.filters,procedure:related.procedure||active.procedure,year:related.year||active.year,comparison_axis:settings(active).axis}:{...active,...effective(active)});if(event.target.closest('[data-local-propose]')&&active?.family_id)void root.proposeLearningForm(active.family_id);const b=event.target.closest('[data-local-revise]');if(b){const card=cards.find(c=>String(c.id)===b.dataset.localRevise);if(card)root.RPCKnowledgeContext.revise(card)}
  });
 root.IPBox.extend('proposeLearningForm',async function(next,fid,...args){
  const result=await next(fid,...args),c=root.SIEGateNavigation.context();
  const select=doc.querySelector('#plScope');if(!select)return result;
  select.insertAdjacentHTML('beforeend','<option value="city">Ville</option>');
  const geo=scopes(c).filter(x=>['region','city','sie'].includes(x.type));if(c.family_id===fid&&geo.length){const selected=geo.at(-1);select.value=selected.type;doc.querySelector('#plScopeValue').value=selected.value;}
  const sources=(c.family_id===fid?c.documents:[])||[];
  doc.querySelector('#saveProposal')?.closest('.formActions')?.insertAdjacentHTML('beforebegin',`<fieldset id="learningSourceCases"><legend>Pièces support de la proposition</legend>${sources.map(d=>`<label><input type="checkbox" value="${E(d.case_id)}"> ${E(d.filename)}</label>`).join('')||'<p>Aucune pièce sélectionnée ; le brouillon restera à documenter.</p>'}</fieldset>`);
  return result;
 },{id:'local_learning',mode:'around'});
})(typeof window!=='undefined'?window:globalThis);
