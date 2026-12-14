/* Task-oriented entry points, sharing the existing dossier, evidence and knowledge components. */
(function(root){
 'use strict';
 const Brief=root.SIEGateMissionBrief||(typeof require==='function'?require('./mission_brief.js'):null);
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const tasks=[
  {view:'control',primary:true,title:'J’ai un nouveau contrôle fiscal / DIC',text:'Ouvrir un dossier, préciser les exercices et renseigner les étapes avec leurs pièces.',icon:'＋',action:'Ouvrir le parcours'},
  {view:'learning',primary:true,title:'Je prépare une RPC',text:'Retrouver les pièces, les motifs documentés et les apprentissages utiles à la réclamation.',icon:'↗',action:'Préparer ma RPC'},
  {view:'sie',primary:false,title:'J’identifie mon SIE',text:'Rechercher à partir d’une adresse ou d’un code postal.',icon:'⌖',action:'Rechercher un SIE'},
  {view:'import',primary:false,title:'J’actualise la dataroom',text:'Ajouter des pièces et vérifier leur affectation au dossier.',icon:'⇧',action:'Ouvrir la dataroom'}
 ];
 const urls={home:'#/home',research:'#/home/recherche',control:'#/home/control',learning:'#/home/rpc',sie:'#/home/sie',import:'#/home/dataroom',cases:'#/home/portfolio',quality:'#/home/dataroom/quality',manager:'#/home/dataroom/validation',review:'#/home/dataroom/review',bi:'#/cartographie',docs:'#/docs'};
 const names={home:'Mon espace',research:'Recherche et apprentissages',control:'Nouveau contrôle / DIC',learning:'Préparer une RPC',sie:'Identifier un SIE',import:'Dataroom',cases:'Portefeuille',quality:'Qualité des données',manager:'Validation',review:'Revue',docs:'Guide utilisateur'};
 const isPrivileged=role=>['manager','admin'].includes(role);
 const hashFor=view=>urls[view]||'#/'+view;
 function parseRoute(hash){
  const path=String(hash||'').replace(/^#\/?/,'').replace(/\/$/,'');
  const entry=Object.entries(urls).find(([,value])=>value.slice(2)===path);
  if(entry)return {view:entry[0]};
  return ['home','control','learning','sie','import','cases','quality','manager','review','bi','docs'].includes(path)?{view:path}:null;
 }
 const nav=(view,label,cls='btn secondary small')=>`<button type="button" class="${cls}" data-workspace-nav="${E(view)}">${E(label)}</button>`;
 function frame(view){
  return `<nav class="missionFrame appWorkspaceNav" aria-label="Navigation IP Boussole">${nav('home','Mon espace','missionHome')}<span aria-hidden="true">/</span><strong>${E(names[view]||'Cartographie')}</strong><div>${nav('cases','Portefeuille')}${nav('research','Recherche')}${nav('bi','Cartographie')}</div></nav>`;
 }
 function followupFields(d){
  return `<fieldset class="missionFormSection missionFollowup" ${d.saved||d.inFlight?'disabled':''}><legend>Prochaine action</legend><div class="formGrid"><label class="field span2"><span>Livrable attendu</span><input name="deliverable" maxlength="300" value="${E(d.deliverable)}" placeholder="Ex. Réunir les justificatifs demandés"></label><label class="field"><span>Échéance</span><input type="date" name="due_date" value="${E(d.due_date)}"></label><label class="field"><span>Nature de l’échéance</span><select name="due_kind"><option value="">À préciser</option>${[['indicative','Indicative'],['imperative','Impérative']].map(([key,label])=>`<option value="${key}" ${d.due_kind===key?'selected':''}>${label}</option>`).join('')}</select></label></div></fieldset>`;
 }
 function cardsHtml({guided=false,kind='all'}={}){
  const card=t=>`<button type="button" class="missionCard ${guided?'missionGuided ':''}${t.primary?'primary':'support'} ${t.view}" data-workspace-nav="${t.view}"><span class="missionIcon" aria-hidden="true">${t.icon}</span><span class="missionCardBody"><strong>${guided?(t.view==='control'?'Contrôle fiscal / DIC':t.view==='learning'?'Préparer une RPC':t.view==='sie'?'Trouver un SIE':'Dataroom'):t.title}</strong><span>${guided?(t.view==='control'?'Un nouveau contrôle ou une nouvelle demande d’informations.':t.view==='learning'?'Une réclamation appuyée sur les pièces et les cas comparables.':t.text):t.text}</span>${guided&&t.primary?`<span class="missionSteps" aria-label="Les moments du parcours">${(t.view==='control'?['Dossier','Étapes & pièces','Vérification']:['Contexte','Cas comparables','Préparation']).map((label,i)=>`<span><i>${i+1}</i>${label}</span>`).join('')}</span>`:''}<em>${t.action} <i aria-hidden="true">→</i></em></span></button>`;
  if(kind==='primary')return `<div class="missionPrimaryGrid">${tasks.filter(t=>t.primary).map(card).join('')}</div>`;
  if(kind==='support')return `<div class="missionSupportGrid">${tasks.filter(t=>!t.primary).map(card).join('')}</div>`;
  return `<div class="missionPrimaryGrid">${tasks.filter(t=>t.primary).map(card).join('')}</div><div class="missionSupportGrid">${tasks.filter(t=>!t.primary).map(card).join('')}</div>`;
 }
 function homeHtml({families=[],role='consultant'}={}){
  return `<section class="homeWorkspace missionHomePage"><div class="pageHead"><div><div class="eyebrow">Mon espace</div><h1>Que souhaitez-vous faire ?</h1><p>Un dossier, ses exercices et ses pièces, du premier échange à la réclamation.</p></div>${nav('cases','Mon portefeuille →','btn secondary')}</div>${cardsHtml()}<section class="missionPortfolio"><div><h2>Retrouver un dossier</h2><span>${families.length} dossier(s) dans le portefeuille</span></div>${families.slice(0,5).map(f=>`<button type="button" data-action="open-family" data-id="${E(f.family_id)}"><b>${E(f.company)}</b><span>${E(f.sie||f.region||'À compléter')} <i aria-hidden="true">→</i></span></button>`).join('')}${nav('cases','Voir tout le portefeuille →')}</section>${isPrivileged(role)?`<div class="missionAdminShortcut">Contrôle et validation disponibles dans la dataroom. ${nav('import','Ouvrir la dataroom')}</div>`:''}</section>`;
 }
 const defaultIntakeStages={CF:[['cf_start','Engagement du contrôle'],['cf_request','Demandes / échanges'],['cf_proposal','Proposition de rectification'],['cf_observations','Observations contribuable'],['cf_admin_response','Réponse de l’administration'],['cf_final','Position finale du contrôle']],DIC:[['dic_request','DIC reçue'],['dic_response','Réponse DIC'],['dic_exchange','Compléments / échanges'],['dic_project_rejection','Projet de rejet'],['dic_project_response','Réponse au projet'],['dic_decision','Suite administrative à vérifier']]};
 const selectOptions=(items,current)=>items.map(([value,label])=>`<option value="${E(value)}"${value===current?' selected':''}>${E(label)}</option>`).join('');
 function intakeSummary(d,formOptions){
  const company=d.mode==='new'?d.company:(formOptions.families||[]).find(f=>f.id===d.family_id)?.company_display;
  return [company||(d.mode==='new'?'Nouvelle société':'Dossier à choisir'),d.procedure==='DIC'?'DIC':'Contrôle fiscal',d.fiscal_years||'Exercices à préciser'].join(' · ');
 }
 function liveCompanion(){return '<aside id="mission-live-comparables" class="missionLiveCompanion" tabindex="0" aria-label="Dossiers comparables pendant la saisie"><div data-mission-comparison-slot></div></aside>'}
 function liveJump(){return '<button type="button" class="missionLiveJump" data-mission-live-jump>Voir les comparables en direct ↗</button>'}
 function savedHtml(saved,documents){
  const errors=documents.filter(d=>d.error);
  return `<div class="missionSaved"><div><h2>${errors.length?'Étape enregistrée · pièces à vérifier':'Étape enregistrée'}</h2><p>${E(saved.procedure)} · exercices ${E(saved.fiscal_years)} · ${documents.filter(d=>!d.error).length} pièce(s) liée(s)</p>${documents.map(d=>`<p>${E(d.filename)} · ${E(d.error?d.detail||d.error:d.duplicate?'Déjà liée / conservée':'Enregistrée, analyse en cours')}</p>`).join('')}</div><div class="formActions"><button class="btn" type="button" data-action="open-family-tab" data-id="${E(saved.family_id)}" data-tab="case">Ouvrir le parcours →</button><button class="btn secondary" type="button" data-mission-next-round>Ajouter une autre étape</button></div></div>`;
 }
 function intakeHtml(d={},formOptions={},formStages=defaultIntakeStages){
  d={mode:'new',procedure:'CF',...d};
  const disabled=d.saved||d.inFlight?' disabled':'',files=d.files||[];
  const stageItems=formStages[d.procedure]||defaultIntakeStages.CF;
  return `${frame('control')}<div class="pageHead"><div><div class="eyebrow">Mon espace</div><h1>${d.procedure==='DIC'?'Suivre une demande d’informations':'Suivre un contrôle fiscal'}</h1></div></div>
   <p class="missionCompactSummary" data-mission-context-summary>${E(intakeSummary(d,formOptions))}</p>
   ${liveJump()}<div class="missionLiveWorkspace"><form id="missionIntakeForm" class="missionIntake missionLiveForm"${d.complete?' hidden':''}>
    <section class="missionFormSection"><header><i>1</i><h2 class="missionStepTitle">Le dossier</h2></header><fieldset${disabled}>
     ${Brief.dossierHtml(d,formOptions)}<button type="button" class="textBtn" data-workspace-nav="sie">Identifier un SIE à partir d’une adresse →</button>
    </fieldset></section>
    <section class="missionFormSection"><header><i>2</i><h2 class="missionStepTitle">La procédure et les exercices</h2></header><fieldset class="formGrid"${disabled}>
     <label class="field"><span>Procédure</span><select name="procedure">${selectOptions([['CF','Contrôle fiscal'],['DIC','DIC']],d.procedure)}</select></label>
     <label class="field"><span>Exercices concernés</span><input name="fiscal_years" required pattern="(?:19|20)[0-9]{2}(?:\\s*;\\s*(?:19|20)[0-9]{2})*" value="${E(d.fiscal_years)}" placeholder="2023 ou 2023;2024"><small>Plusieurs exercices : séparez-les par un point-virgule.</small></label>
     ${Brief.comparisonYearHtml(d)}
    </fieldset></section>
    <div data-mission-history></div><section class="missionFormSection missionReceivedQuestions"><header><i>3</i><h2 class="missionStepTitle">Le courrier reçu et les questions</h2></header><p class="missionPathHint">Partez de ce que l’administration demande pour préparer votre réponse.</p><fieldset class="formGrid"${disabled}>
     <label class="field"><span>Étape / round</span><select name="stage_code">${root.IPBoxProcessPaths?.stageOptions(d.procedure,stageItems,d.stage_code)||selectOptions(stageItems,d.stage_code)}</select></label>
     <label class="field"><span>Date de l’étape <small>Si connue</small></span><input type="date" name="event_date" value="${E(d.event_date)}"></label>
     <label class="field span2"><span>Questions de l’administration</span><textarea name="summary" rows="4" maxlength="10000" placeholder="Reprenez les questions, les justificatifs demandés et les points à expliquer.">${E(d.summary)}</textarea></label>
    </fieldset><label class="missionFileField"><span>Courrier reçu et pièces de l’échange</span><input type="file" name="files" accept=".pdf,.xlsx,.xlsm,.tsv,.txt" multiple${d.inFlight?' disabled':''}><small>${files.length?files.map(f=>E(f.name)).join(' · '):'Glissez le courrier reçu et les pièces utiles, ou choisissez les fichiers.'}</small></label></section>
    
    <details class="missionFormSection missionResponsePlan"><summary>Réponse en préparation</summary><label class="field"><span>Arguments, pièces à réunir et points restant à traiter</span><textarea name="response_plan" rows="4" maxlength="1800" placeholder="Préparez la réponse question par question.">${E(d.response_plan)}</textarea></label></details>
    ${followupFields(d)}<div class="missionSubmit"><p id="missionIntakeStatus" role="status" aria-live="polite"></p><button type="submit" class="btn"${d.inFlight?' disabled':''}>${d.saved?'Réessayer l’envoi des pièces':'Enregistrer l’étape et ses pièces'}</button></div>
   </form>${liveCompanion()}</div><section id="missionIntakeResult" aria-live="polite">${d.saved?savedHtml(d.saved,d.documents||[]):''}</section>`;
 }
 function rpcSummary(r,formOptions){
  return [Brief.mode(r)==='new'?(r.company||'Nouvelle société'):(formOptions.families||[]).find(f=>f.id===r.family_id)?.company_display||'Dossier à choisir',r.procedure==='RESCRIT'?'Demande d’avis / rescrit':'RPC',r.fiscal_years||r.year||'Exercices à préciser'].join(' · ');
 }
 function rpcStatus(r){
  const identity=Brief.mode(r)==='new'?String(r.company||'').trim():r.family_id;
  return r.saved?'Préparation enregistrée, sans dépôt auprès de l’administration.':!identity?'Renseignez la société ou choisissez un dossier.':!Brief.years(r.fiscal_years||r.year).length?'Précisez les exercices de la démarche.':'Contexte prêt. Enregistrez lorsque la préparation est vérifiée.';
 }
 function rpcHeaderHtml(r={},formOptions={}){
  r={procedure:'RPC',...r};r.mode=Brief.mode(r);r.fiscal_years=r.fiscal_years??r.year??'';
  const disabled=r.inFlight||r.saved?' disabled':'';
  return `${frame('learning')}<section class="rpcPreparation" data-learning-expanded="${r.expanded?'true':'false'}"><div class="pageHead"><div><div class="eyebrow">Mon espace</div><h1>${r.procedure==='RESCRIT'?'Je prépare une demande d’avis':'Je prépare une RPC'}</h1></div></div>
   <p class="missionCompactSummary" data-rpc-context-summary>${E(rpcSummary(r,formOptions))}</p>
   ${liveJump()}<div class="missionLiveWorkspace"><form id="missionRPCForm" class="missionRPCForm missionLiveForm"><div class="missionIntentChoices" role="group" aria-label="Objectif de la démarche"><button type="button" data-rpc-intent="RPC" aria-pressed="${r.procedure!=='RESCRIT'}"${disabled}><strong>Déposer une réclamation</strong><span>Préparer la RPC et les arguments à présenter.</span></button><button type="button" data-rpc-intent="RESCRIT" aria-pressed="${r.procedure==='RESCRIT'}"${disabled}><strong>Solliciter l’avis de l’administration</strong><span>Préparer une demande d’avis / rescrit.</span></button><select name="procedure" data-rpc-context="procedure" hidden><option value="RPC"${r.procedure!=='RESCRIT'?' selected':''}>RPC</option><option value="RESCRIT"${r.procedure==='RESCRIT'?' selected':''}>RESCRIT</option></select></div><section class="missionFormSection"><header><i>1</i><h2 class="missionStepTitle">Le dossier à présenter</h2></header><fieldset${disabled}>${Brief.dossierHtml(r,formOptions,true)}</fieldset></section>
   <section class="missionFormSection"><header><i>2</i><h2 class="missionStepTitle">Les exercices du dossier</h2></header><fieldset class="formGrid"${disabled}><label class="field"><span>Exercices concernés</span><input name="fiscal_years" data-rpc-context="fiscal_years" required pattern="(?:19|20)[0-9]{2}(?:\\s*;\\s*(?:19|20)[0-9]{2})*" value="${E(r.fiscal_years)}" placeholder="2023 ou 2023;2024"><small>Plusieurs exercices : séparez-les par un point-virgule.</small></label>${Brief.comparisonYearHtml(r,true)}</fieldset></section>
   <section class="missionFormSection missionProactiveObjective"><header><i>3</i><h2 class="missionStepTitle">L’objet et la position à présenter</h2></header><fieldset${disabled}><label class="field"><span>Objet de la demande</span><textarea name="summary" data-rpc-context="summary" rows="4" maxlength="12000" placeholder="Décrivez les faits, la question à soumettre et la position que vous souhaitez soutenir.">${E(r.summary)}</textarea></label></fieldset></section>
   
   <section class="missionFormSection"><header><i>4</i><h2 class="missionStepTitle">Les pièces de préparation</h2></header><label class="missionFileField"><span>Pièces à présenter <small>Facultatif</small></span><input type="file" name="files" data-rpc-files accept=".pdf,.xlsx,.xlsm,.tsv,.txt" multiple${r.inFlight?' disabled':''}><small>${r.files?.length?r.files.map(f=>E(f.name)).join(' · '):'Déposez les pièces ici ou choisissez des fichiers.'}</small></label><div class="rpcContextActions"><button type="button" class="btn secondary small" data-rpc-open-documents${r.mode==='existing'&&r.family_id||r.saved?.family_id?'':' disabled'}>Pièces du dossier →</button></div></section>
   ${followupFields(r)}<div class="missionSubmit"><p class="rpcContextStatus" role="status" aria-live="polite">${E(rpcStatus(r))}</p><button type="submit" class="btn" data-rpc-save${r.inFlight?' disabled':''}>${r.saved?'Préparation enregistrée':'Enregistrer la préparation'}</button></div></form>${liveCompanion()}</div>
   ${root.IPBoxProcessPaths?.rpcNavigation(Boolean(r.family_id&&r.mode==='existing'))||''}<div class="rpcKnowledgeHeading"><h2>Approfondir l’analyse</h2><button type="button" class="btn secondary small" data-rpc-learning-details aria-expanded="${Boolean(r.expanded)}">${r.expanded?'Replier les connaissances':'Explorer les connaissances'}</button><button type="button" class="btn secondary small" data-ih-action="classic"${r.expanded?'':' hidden'}>Outils et analyses détaillés</button></div></section>`;
 }
 const api={tasks,hashFor,parseRoute,isPrivileged,homeHtml,cardsHtml,intakeHtml,rpcHeaderHtml};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.WorkspaceMissions=api;
 if(!root.document||!root.IPBox)return;
 const doc=root.document,st=()=>typeof state!=='undefined'?state:root.state;
 const uid=()=>root.crypto.randomUUID();
 let generation=0;
 let draft={request_id:uid(),mode:'new',family_id:'',company:'',siren:'',procedure:'CF',fiscal_years:'',stage_code:'cf_start',event_date:'',summary:'',sie:'',region:'',city:'',sector:'',naf_code:'',naf_version:'NAFRev2',files:[],saved:null};
 const rpc={mode:'new',family_id:'',company:'',siren:'',procedure:'RPC',fiscal_years:'',request_id:uid(),saved:null,files:[],region:'',city:'',sie:'',sector:'',naf_code:'',naf_version:'NAFRev2'};
 const familyContexts=new Map(),briefKeys=['deliverable','due_date','due_kind','family_id','company','siren','procedure','fiscal_years','comparison_year','stage_code','event_date','summary','response_plan','inspector','affiliation_kind','affiliation_service','sie','region','city','sector','naf_code','naf_version'];
 const identityChecks=new WeakMap();
 function identityQuery(d){return root.SIEExistingDossier.normalizeQuery({company:d.company||'',siren:d.siren||'',exclude_family_id:''})}
 function identitySignature(d){return JSON.stringify(identityQuery(d))}
 function renderIdentity(d){
  const form=currentForm(),host=form?.querySelector('[data-mission-existing-check]');if(!host||currentBrief()!==d)return;
  const value=identityChecks.get(d),html=d.mode==='new'&&!d.saved?root.SIEExistingDossier.render(value?.data||{state:value?.error?'error':value?.pending?'searching':'needs_input'},{allowSelect:true}):'';
  if(host.identityMarkup!==html){host.innerHTML=html;host.identityMarkup=html}
 }
 async function checkIdentity(d,{force=false}={}){
  if(d.mode!=='new'||d.saved)return {state:'checked',exact_count:0,matches:[]};
  const query=identityQuery(d),signature=JSON.stringify(query),prior=identityChecks.get(d);
  if(!force&&prior?.signature===signature){renderIdentity(d);return prior.promise||prior.data}
  if(prior?.timer)clearTimeout(prior.timer);
  const record={signature,pending:true};identityChecks.set(d,record);renderIdentity(d);
  record.promise=(async()=>{
   try{
    const data=await API.call('/api/dossiers/check-existing?'+new URLSearchParams(query),{cacheTtl:0});
    if(!root.SIEExistingDossier.accepts(data,query))throw Error('La vérification ne correspond pas aux informations saisies. Réessayez.');
    if(identityChecks.get(d)!==record||identitySignature(d)!==signature||d.mode!=='new'){record.pending=false;return null}
    record.data=data;record.pending=false;renderIdentity(d);return data;
   }catch(error){if(identityChecks.get(d)===record){record.error=error;record.pending=false;renderIdentity(d)}throw error}
  })();return record.promise;
 }
 function scheduleIdentity(d){
  if(!root.SIEExistingDossier)return;
  const prior=identityChecks.get(d);
  if(d.mode!=='new'||d.saved){if(prior?.timer)clearTimeout(prior.timer);identityChecks.delete(d);renderIdentity(d);return}
  if(prior?.signature===identitySignature(d)&&!prior.error&&(prior.data||prior.pending&&(prior.promise||prior.timer))){renderIdentity(d);return}
  if(prior?.timer)clearTimeout(prior.timer);
  const record={signature:identitySignature(d),pending:true};identityChecks.set(d,record);renderIdentity(d);
  record.timer=setTimeout(()=>{record.timer=null;if(d.inFlight||currentBrief()!==d||!['control','learning'].includes(st().view)){record.pending=false;return}void checkIdentity(d,{force:true}).catch(()=>{})},300);
 }
 async function checkBeforeCreate(d){
  if(!root.SIEExistingDossier)throw Error('Rechargez l’application pour vérifier les dossiers existants avant la création.');
  const data=await checkIdentity(d,{force:true});
  if(!data||data.state!=='checked')throw Error('Renseignez le nom de la société ou un SIREN complet pour vérifier les dossiers existants.');
  if(Number(data.exact_count)>0)throw Error('Un dossier correspondant existe déjà. Ouvrez-le ou cliquez sur « Utiliser ce dossier » pour poursuivre sans doublon.');
 }
 const geoKeys=['region','city','sie','sector','naf_code','naf_version','siren'];
 const stages={...defaultIntakeStages};
 const options=()=>st().options||{};
 function markNavigation(){
  const v=st().view;
  doc.querySelectorAll('.sidebar .nav').forEach(b=>{const active=b.dataset.view===(v==='bi'?'bi':'home');b.classList.toggle('active',active);if(active)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
 }
 function attachFrame(view){
  const host=doc.querySelector('#content');if(!host||st().view==='family'||host.querySelector('.workspaceArchitecture')||host.querySelector('.missionFrame')||view==='home')return;
  host.insertAdjacentHTML('afterbegin',frame(view));markNavigation();
 }
 async function verifiedPrivilege(){
  const session=await API.call('/api/session',{cacheTtl:0});
  const actor=session.actor||{id:'consultant',display_name:'Consultant',role:'consultant'};
  const profile=API.profile();
  if(profile.id!==actor.id||profile.role!==actor.role){API.setProfile(actor);root.applyRoleUI?.()}
  return isPrivileged(actor.role);
 }
 function controlHtml(){return intakeHtml(draft,options(),stages)}
 function rememberForm(){
  readBrief(doc.getElementById('missionIntakeForm'),draft);
 }
 function readBrief(form,d){if(!form)return;for(const key of briefKeys){const input=form.elements.namedItem(key);if(input)d[key]=input.value}d.mode=form.querySelector('[name=mode]:checked')?.value||d.mode}
 const currentBrief=()=>st().view==='learning'?rpc:draft;
 const currentForm=()=>doc.getElementById(st().view==='learning'?'missionRPCForm':'missionIntakeForm');
 api.missionContext=function(){
  const d=currentBrief();readBrief(currentForm(),d);
  const family=familyContexts.get(d.family_id)||(options().families||[]).find(f=>f.id===d.family_id)||{};
  const c=Brief.context(d,family);c.loading=Boolean(d.contextLoading);
  if(d.saved){c.family_id=d.saved.family_id;c.mode='existing';c.company=d.company||family.company_display||c.company;c.scope_key=JSON.stringify([c.scope_key,c.family_id])}
  return c;
 };
 function publishBrief(){const c=api.missionContext();root.dispatchEvent(new CustomEvent('sie:mission-brief-change',{detail:c}));return c}
 function writeBrief(d=currentBrief()){
  const form=currentForm();if(!form)return;
  for(const key of briefKeys){const input=form.elements.namedItem(key);if(!input||key==='comparison_year')continue;if(input.tagName==='SELECT'&&d[key]&&!Array.from(input.options).some(o=>o.value===String(d[key])))input.add(new Option(d[key],d[key]));input.value=d[key]||''}
  form.querySelectorAll('[name=mode]').forEach(input=>input.checked=input.value===d.mode);syncMode(form,d);syncYearChoices(form,d);
 }
 function syncYearChoices(form,d){
  const select=form?.elements.namedItem('comparison_year');if(!select)return;
  const holder=doc.createElement('div');holder.innerHTML=Brief.comparisonYearHtml(d,form.id==='missionRPCForm');
  select.innerHTML=holder.querySelector('select').innerHTML;
 }
 function trackRequest(d){
  const payload=Brief.payload(d);delete payload.request_id;const signature=JSON.stringify(payload);
  if(d.payloadSignature!==undefined&&signature!==d.payloadSignature){d.request_id=uid();d.saved=null;d.complete=false}
  d.payloadSignature=signature;
 }
 api.patchMissionContext=function(patch={}){
  const d=currentBrief();if(d.inFlight||d.saved)return api.missionContext();readBrief(currentForm(),d);
  for(const key of ['region','city','sie','sector','naf_version'])if(Object.hasOwn(patch,key))d[key]=String(patch[key]||'');
  if(Object.hasOwn(patch,'activity')){const [first,second]=String(patch.activity||'').split(':');if(second!==undefined){d.naf_version=first;d.naf_code=second}else d.naf_code=first;const code=Brief.activity(d.naf_code);if(code)d.sector=d.naf_version+':'+code.slice(0,2)}
  if(Object.hasOwn(patch,'sector')&&d.naf_code&&d.sector!==d.naf_version+':'+Brief.activity(d.naf_code).slice(0,2))d.naf_code='';
  if(Object.hasOwn(patch,'comparison_year')||Object.hasOwn(patch,'year'))d.comparison_year=String(patch.comparison_year??patch.year??'');
  writeBrief(d);trackRequest(d);syncIntakeSummary();syncRPCHeader();return publishBrief();
 };
 async function loadBriefFamily(d){
  if(d.contextLoading&&d.loadingFamily===d.family_id)return;
  const familyId=d.family_id,token=uid();d.familyRequest=token;
  if(d.mode!=='existing'||!familyId){d.contextLoading=false;publishBrief();return}
  const values=Object.fromEntries(geoKeys.map(key=>[key,d[key]]));d.contextLoading=true;d.loadingFamily=familyId;publishBrief();
  try{
   const f=familyContexts.get(familyId)||await API.call('/api/families/'+encodeURIComponent(familyId)+'/workspace',{cacheTtl:10000});
   familyContexts.set(familyId,f);if(d.familyRequest!==token||d.mode!=='existing'||d.family_id!==familyId)return;
   const scope=f.scope_resolution||{},code=Brief.activity(f.naf_code),version=f.naf_version||'NAFRev2';
   const geography={siren:f.siren||'',region:scope.region||f.manual_region||'',city:f.manual_city||'',sie:scope.sie||f.manual_sie||'',naf_code:code,naf_version:version,sector:code?version+':'+code.slice(0,2):''};
   for(const key of geoKeys)if(d[key]===values[key])d[key]=geography[key];
   d.existing_company=f.company_display;d.contextLoading=false;
   if(currentBrief()===d){writeBrief(d);trackRequest(d);syncIntakeSummary();syncRPCHeader();publishBrief()}
  }catch(error){if(d.familyRequest===token){d.contextLoading=false;if(currentBrief()===d){const status=doc.querySelector(d===rpc?'.rpcContextStatus':'#missionIntakeStatus');if(status)status.textContent='Contexte du dossier indisponible : '+error.message;publishBrief()}}}
 }
 function syncMode(form=doc.getElementById('missionIntakeForm'),d=draft){
  if(!form)return;const kind=form.id==='missionRPCForm'?'rpc':'intake';
  const existing=d.mode==='existing';form.querySelector('[data-'+kind+'-existing]').hidden=!existing;form.querySelector('[data-'+kind+'-new]').hidden=existing;
  const affiliation=form.querySelector('[data-brief-affiliation]');if(affiliation)affiliation.hidden=existing;
  form.elements.family_id.required=existing;form.elements.company.required=!existing;
  const note=form.querySelector('[data-brief-existing-note]');if(note)note.hidden=!existing;
 }
 function syncIntakeSummary(){
  const history=doc.querySelector('[data-mission-history]');
  if(history){
   const family=draft.mode==='existing'?familyContexts.get(draft.family_id):null;
   const key=JSON.stringify([draft.family_id,draft.procedure,draft.fiscal_years]);
   if(history.dataset.scope!==key||history.family!==family){
    history.dataset.scope=key;history.family=family;
    const tasks=(st().worklist||[]).find(f=>f.family_id===draft.family_id)?.deliverables||[];
    history.innerHTML=root.IPBoxProcessPaths?.missionHistory(family,draft.procedure,draft.fiscal_years,tasks)||'';
    history.hidden=!history.childElementCount;
   }
   const title=doc.querySelector('#content .pageHead h1');if(title)title.textContent=draft.procedure==='DIC'?'Suivre une demande d’informations':'Suivre un contrôle fiscal';
  }
  const summary=doc.querySelector('[data-mission-context-summary]');if(summary)summary.textContent=intakeSummary(draft,options());
 }
 async function renderControl(){
  await ensureOptions();if(st().view!=='control')return;
  for(const kind of ['CF','DIC'])stages[kind]=options().process_stages?.[kind]?.map(s=>[s.code,s.label])||root.IPBoxProcessPaths?.defaultStages(kind)||stages[kind];
  doc.querySelector('#content').innerHTML=controlHtml();markNavigation();
  scheduleIdentity(draft);
  const input=doc.querySelector('#missionIntakeForm [name="files"]'),zone=input.closest('label');
  root.IPBoxDocumentDropzone.bind(zone,input,files=>{draft.files=files;zone.querySelector(':scope > small').textContent=files.length+' fichier(s) · '+files.map(f=>f.name).join(' · ')});
  root.IPBoxProcessPaths?.updateControl();
  syncIntakeSummary();if(draft.mode==='existing'&&draft.family_id&&!familyContexts.has(draft.family_id))void loadBriefFamily(draft);
  trackRequest(draft);publishBrief();
 }
 async function submitIntake(form){
  if(draft.inFlight)return;
  rememberForm();if(!form.reportValidity())return;
  const status=doc.getElementById('missionIntakeStatus'),button=form.querySelector('[type="submit"]');
  button.disabled=true;draft.inFlight=true;const files=[...draft.files];form.querySelectorAll('fieldset').forEach(f=>f.disabled=true);form.elements.files.disabled=true;
  try{
   if(!draft.saved&&draft.mode==='new')await checkBeforeCreate(draft);
   status.textContent=draft.saved?'Envoi des pièces…':'Enregistrement du dossier et de l’étape…';
   const payload=Brief.payload(draft);
   if(!draft.saved)draft.saved=await API.json('POST','/api/workspace/intakes',payload);
   form.querySelectorAll('fieldset').forEach(f=>f.disabled=true);
   familyContexts.delete(draft.saved.family_id);
   const saved=draft.saved,documents=[],errors=[];draft.documents=[];draft.complete=true;
   API.invalidate();st().options=null;
   if(files.length){
    st().importContext={family_id:saved.family_id,fiscal_years:saved.fiscal_years,event_id:saved.event_id,phase:draft.stage_code,procedure_type:saved.procedure==='CF'?'controle_fiscal':'dic'};
    await root.route('import');root.stageImportFiles(files);draft.files=[];return;
   }
   if(!form.isConnected)return;
   const result=doc.getElementById('missionIntakeResult');
   result.innerHTML=savedHtml(saved,documents);
   status.textContent=errors.length?'Les pièces signalées n’ont pas été affectées. Vous pouvez corriger la sélection et réessayer.':'Le dossier reste modifiable depuis son parcours.';
   if(!errors.length){form.hidden=true;form.closest('.missionLiveWorkspace')?.classList.add('is-complete')}else button.textContent='Réessayer l’envoi des pièces';
   API.invalidate();st().options=null;
  }catch(error){if(error.status===409&&draft.mode==='new')void checkIdentity(draft,{force:true}).catch(()=>{});if(form.isConnected){status.textContent=draft.saved?'L’étape est enregistrée. L’envoi des pièces a échoué ; réessayez sans recréer le dossier. '+error.message:error.message;button.textContent=draft.saved?'Réessayer l’envoi des pièces':'Enregistrer l’étape et ses pièces'}}
  finally{draft.inFlight=false;if(form.isConnected){button.disabled=false;form.elements.files.disabled=false;if(!draft.saved){form.querySelectorAll('fieldset').forEach(f=>f.disabled=false);syncMode()}}else if(st().view==='control')void renderControl()}
 }
 function rpcHeader(){return rpcHeaderHtml(rpc,options())}
 function mountRPC(){
  const form=doc.getElementById('missionRPCForm');if(!form||st().view!=='learning')return;
  const input=form.elements.files,zone=input.closest('label');
  root.IPBoxDocumentDropzone.bind(zone,input,files=>{rpc.files=files;zone.querySelector(':scope > small').textContent=files.length+' fichier(s) · '+files.map(f=>f.name).join(' · ');syncRPCHeader()});
  syncMode(form,rpc);trackRequest(rpc);syncRPCHeader();publishBrief();
 }
  function syncRPCHeader(){
   if(st().view!=='learning')return;
   scheduleIdentity(rpc);
   const advice=rpc.procedure==='RESCRIT';
   const heading=doc.querySelector('.rpcPreparation .pageHead h1');if(heading)heading.textContent=advice?'Je prépare une demande d’avis':'Je prépare une RPC';
   doc.querySelectorAll('[data-rpc-intent]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.rpcIntent===(rpc.procedure||'RPC'))));
   const hasFamily=Boolean(rpc.saved?.family_id||rpc.mode==='existing'&&rpc.family_id);
   const pieces=doc.querySelector('[data-rpc-open-documents]');if(pieces)pieces.disabled=!hasFamily;
   const save=doc.querySelector('[data-rpc-save]');if(save){save.disabled=Boolean(rpc.inFlight||rpc.saved&&!rpc.files.length);save.textContent=rpc.saved?(rpc.files.length?'Préparer l’envoi des pièces':'Préparation enregistrée'):'Enregistrer la préparation'}
   doc.querySelectorAll('[data-rpc-path=documents],[data-rpc-path=tracking]').forEach(b=>{b.disabled=!hasFamily});
   const status=doc.querySelector('.rpcContextStatus');if(status)status.textContent=rpcStatus(rpc);
   const summary=doc.querySelector('[data-rpc-context-summary]');if(summary)summary.textContent=rpcSummary(rpc,options());
  }
 async function updateRPCContext(field,value){
  rpc[field]=value;trackRequest(rpc);syncRPCHeader();publishBrief();
  if(field==='family_id'&&rpc.mode==='existing')await loadBriefFamily(rpc);
 }
 async function saveRPC(button){
  const form=doc.getElementById('missionRPCForm');if(!form||rpc.inFlight)return;readBrief(form,rpc);if(!form.reportValidity())return;trackRequest(rpc);
  button.disabled=true;rpc.inFlight=true;form.querySelectorAll('fieldset').forEach(f=>f.disabled=true);form.elements.files.disabled=true;
  const request=Brief.payload(rpc),files=[...rpc.files];let failure='';
  try{
   if(!rpc.saved&&rpc.mode==='new')await checkBeforeCreate(rpc);
   if(!rpc.saved)rpc.saved=await API.json('POST','/api/workspace/intakes',request);
   if(rpc.request_id!==request.request_id)return;
   const saved=rpc.saved;API.invalidate();st().options=null;
   if(files.length){st().importContext={family_id:saved.family_id,fiscal_years:saved.fiscal_years,event_id:saved.event_id,phase:saved.procedure==='RESCRIT'?'rescrit_preparation':'rpc_preparation',procedure_type:saved.procedure==='RESCRIT'?'rescrit':'rpc'};await root.route('import');root.stageImportFiles(files);rpc.files=[];return}
   if(st().view!=='learning')return;
   doc.querySelector('.rpcContextStatus').textContent='Préparation enregistrée dans le parcours, sans dépôt de réclamation.';publishBrief();
  }catch(error){if(error.status===409&&rpc.mode==='new')void checkIdentity(rpc,{force:true}).catch(()=>{});failure=(rpc.saved?'La préparation est enregistrée. Réessayez l’envoi des pièces sans recréer le dossier. ':'')+error.message}
  finally{rpc.inFlight=false;if(form.isConnected){form.querySelectorAll('fieldset').forEach(f=>f.disabled=Boolean(rpc.saved));form.elements.files.disabled=false;syncRPCHeader();if(failure)doc.querySelector('.rpcContextStatus').textContent=failure}}
 }
 api.rpcHeader=rpcHeader;
  api.chooseFamily=async function(family_id,{comparisonYear=''}={}){
   await ensureOptions();if(!(options().families||[]).some(f=>f.id===family_id))throw Error('Ce dossier n’est plus disponible. Actualisez les résultats.');
   if(st().view==='learning'){readBrief(currentForm(),rpc);rpc.mode='existing';rpc.family_id=family_id;if(!rpc.fiscal_years&&/^20\d{2}$/.test(comparisonYear))rpc.fiscal_years=comparisonYear;writeBrief(rpc);await updateRPCContext('family_id',family_id);return}
   if(st().view==='control'){const form=doc.querySelector('#missionIntakeForm');if(!form||draft.inFlight)return;form.querySelector('[name=mode][value=existing]').checked=true;form.elements.family_id.value=family_id;form.elements.family_id.dispatchEvent(new Event('change',{bubbles:true}));form.querySelector('[name=mode][value=existing]').dispatchEvent(new Event('change',{bubbles:true}));}
  };
 api.openRPC=async function({family_id,year=''}){
  rpc.procedure='RPC';
  rpc.mode='existing';rpc.family_id=family_id;rpc.fiscal_years=/^20\d{2}$/.test(String(year))?String(year):'';rpc.comparison_year=rpc.fiscal_years;rpc.saved=null;rpc.request_id=uid();rpc.payloadSignature=undefined;
  if(st().view==='learning')writeBrief(rpc);
  const token=rpc.request_id;await root.route('learning');
  if(st().view==='learning'&&rpc.request_id===token)await updateRPCContext('family_id',family_id);
 };
 async function renderSIE(){
  await ensureOptions();
  if(st().view!=='sie')return;
  doc.querySelector('#content').innerHTML=`${frame('sie')}<div class="pageHead"><div><div class="eyebrow">Mon espace</div><h1>J’identifie mon SIE</h1><p>Retrouvez un service à partir d’une adresse ou d’un code postal. La proximité et la compétence sont présentées séparément.</p></div></div><section class="missionSIE">${sieLookupPanel()}${nav('bi','Voir les SIE dans la cartographie →')}</section>`;markNavigation();
 }
 function dataroom(){
  const host=doc.querySelector('#content');if(!host||st().view!=='import')return;
  const head=host.querySelector('.pageHead');if(head){head.querySelector('.eyebrow').textContent='Mon espace';head.querySelector('h1').textContent='J’actualise la dataroom';head.querySelector('p').textContent='Ajoutez les pièces, affectez-les au bon dossier et relisez les informations extraites.'}
  const quality=host.querySelector('#dataQualityPanel');
  if(quality){quality.innerHTML=isManager()?`<section class="missionDataroomAdmin"><div><h2>Qualité et validation</h2><p>Contrôle global réservé aux managers et administrateurs.</p></div><div>${nav('quality','Qualité des données')}${nav('manager','Validation')}</div></section>`:'';quality.hidden=!isManager()}
  const zone=host.querySelector('#dropzone h2');if(zone)zone.textContent='Ajouter les pièces à la dataroom';
  const context=st().importContext;
  if(context&&!host.querySelector('.missionImportContext')){const name=(options().families||[]).find(f=>f.id===context.family_id)?.company_display||context.family_id;const banner=doc.createElement('section');banner.className='missionImportContext';banner.innerHTML=`<b>${E(name)} · exercices ${E(context.fiscal_years)}</b><p>Les PDF sont préaffectés à l’étape enregistrée. Vérifiez l’affectation, puis lancez le traitement avec les outils habituels.</p><div class="formActions"><button class="btn secondary small" data-action="open-family-tab" data-id="${E(context.family_id)}" data-tab="documents">Dossier et pièces →</button><button class="btn ghost small" data-clear-import-context>Choisir un autre contexte</button></div>`;host.querySelector('.importJourney')?.after(banner)}
  if(st().importFiles?.length)root.renderImportStaging();
  attachFrame('import');
 }
 root.IPBox.extend('renderNational',async function(){
  const families=await API.call('/api/worklist',{cacheTtl:15000});if(st().view!=='home')return;
  st().worklist=families;doc.querySelector('#content').innerHTML=homeHtml({families,role:API.profile().role});markNavigation();
 },{id:'workspace_missions',mode:'replace'});
 root.IPBox.extend('renderLearning',async function(next,...args){await ensureOptions();if(st().view!=='learning')return;const result=await next(...args);mountRPC();return result},{id:'workspace_missions',mode:'around'});
 root.IPBox.extend('renderImport',async function(next,...args){const result=await next(...args);dataroom();return result},{id:'workspace_missions',mode:'around'});
 for(const target of ['renderQuality','renderManager','renderReview'])root.IPBox.extend(target,async function(next,...args){
  if(!await verifiedPrivilege()){await root.route('home');root.toast?.('Le contrôle global de qualité est réservé aux managers et administrateurs.');return}
  return next(...args);
 },{id:'workspace_missions',mode:'around'});
 root.IPBox.extend('route',async function(next,view,...args){
  rememberForm();readBrief(doc.getElementById('missionRPCForm'),rpc);const token=++generation;
  const result=await next(view,...args);if(token!==generation)return result;
  if(st().view==='control')await renderControl();else if(st().view==='sie')await renderSIE();
  if(token!==generation)return result;attachFrame(st().view);markNavigation();return result;
 },{id:'workspace_missions',mode:'around'});
 root.IPBox.extend('renderFamilyModal',function(next,...args){const result=next(...args);attachFrame('cases');markNavigation();if(!isManager())doc.querySelectorAll('#content [data-action="quality-resolve"]').forEach(b=>b.remove());return result},{id:'workspace_missions',mode:'around'});
 doc.addEventListener('submit',event=>{if(event.target.id==='missionIntakeForm'){event.preventDefault();void submitIntake(event.target)}if(event.target.id==='missionRPCForm'){event.preventDefault();void saveRPC(event.target.querySelector('[data-rpc-save]'))}});
 function briefInput(event){
  const form=event.target.closest('#missionIntakeForm,#missionRPCForm');if(!form)return;
  const d=form.id==='missionRPCForm'?rpc:draft,name=event.target.name;
  if(name==='files'){d.files=[...event.target.files];syncRPCHeader();return}
  if(!briefKeys.includes(name)&&name!=='mode'||d.inFlight||d.saved)return;
  const previousMode=d.mode,previousFamily=d.family_id,previousGeo=Object.fromEntries(geoKeys.map(key=>[key,d[key]]));readBrief(form,d);
  if(name==='mode'&&d.mode!==previousMode){
   d.modeGeography=d.modeGeography||{};d.modeGeography[previousMode]=previousGeo;
   Object.assign(d,d.modeGeography[d.mode]||Object.fromEntries(geoKeys.map(key=>[key,key==='naf_version'?'NAFRev2':''])));d.contextLoading=false;d.familyRequest=uid();writeBrief(d);
  }
  if(name==='sector'&&Brief.activity(d.naf_code)&&d.sector!==d.naf_version+':'+Brief.activity(d.naf_code).slice(0,2)){d.naf_code='';form.elements.naf_code.value=''}
  if(name==='naf_code'&&Brief.activity(d.naf_code)){d.sector=d.naf_version+':'+Brief.activity(d.naf_code).slice(0,2);const sector=form.elements.sector;if(!Array.from(sector.options).some(o=>o.value===d.sector))sector.add(new Option(d.sector.split(':').at(-1),d.sector));sector.value=d.sector}
  if(name==='fiscal_years'){if(d.comparison_year&&!Brief.years(d.fiscal_years).includes(d.comparison_year))d.comparison_year='';syncYearChoices(form,d)}
  if(name==='naf_version'){
   const temporary=doc.createElement('div');temporary.innerHTML=Brief.dossierHtml(d,options(),d===rpc);
   form.elements.sector.innerHTML=temporary.querySelector('[name=sector]').innerHTML;
   const list=form.elements.naf_code.list,fresh=temporary.querySelector('[name=naf_code]');if(list)list.innerHTML=temporary.querySelector('#'+fresh.getAttribute('list')).innerHTML;
   if(Brief.activity(d.naf_code)){d.sector=d.naf_version+':'+Brief.activity(d.naf_code).slice(0,2);form.elements.sector.value=d.sector}
  }
  if(name==='procedure'&&d===draft){draft.stage_code=stages[draft.procedure][0][0];form.elements.stage_code.innerHTML=root.IPBoxProcessPaths?.stageOptions(draft.procedure,stages[draft.procedure],draft.stage_code)||selectOptions(stages[draft.procedure],draft.stage_code)}
  const open=form.querySelector('[data-mission-open-selected]');if(open)open.disabled=!d.family_id;
  trackRequest(d);syncIntakeSummary();syncRPCHeader();root.IPBoxProcessPaths?.updateControl();publishBrief();
  if(['company','siren','mode'].includes(name))scheduleIdentity(d);
  if(d.mode==='existing'&&(name==='mode'&&previousMode!==d.mode||name==='family_id'&&previousFamily!==d.family_id))void loadBriefFamily(d);
 }
 doc.addEventListener('input',briefInput);doc.addEventListener('change',briefInput);
 doc.addEventListener('click',event=>{
  if(event.target.closest('[data-mission-live-jump]')){const pane=doc.querySelector('.missionLiveCompanion');pane?.scrollIntoView({block:'start',behavior:'smooth'});pane?.focus({preventScroll:true});return}
  const existing=event.target.closest('[data-mission-existing-id]');if(existing&&['control','learning'].includes(st().view)){
   const d=currentBrief(),record=identityChecks.get(d),fid=existing.dataset.missionExistingId;
   if(d.inFlight||d.saved||!record?.data?.matches?.some(match=>match.family_id===fid))return;
   const form=currentForm(),radio=form.querySelector('[name=mode][value=existing]');radio.checked=true;radio.dispatchEvent(new Event('change',{bubbles:true}));
   form.elements.family_id.value=fid;form.elements.family_id.dispatchEvent(new Event('change',{bubbles:true}));return;
  }
  const intent=event.target.closest('[data-rpc-intent]');if(intent&&st().view==='learning'&&!rpc.inFlight&&!rpc.saved){const select=doc.querySelector('#missionRPCForm [name=procedure]');if(select){select.value=intent.dataset.rpcIntent;select.dispatchEvent(new Event('change',{bubbles:true}))}return}
  const knowledge=event.target.closest('[data-rpc-learning-details]');if(knowledge){rpc.expanded=!rpc.expanded;const header=doc.querySelector('.rpcPreparation');if(header)header.dataset.learningExpanded=String(rpc.expanded);knowledge.setAttribute('aria-expanded',String(rpc.expanded));knowledge.textContent=rpc.expanded?'Replier les connaissances':'Explorer les connaissances';const classic=header?.querySelector('[data-ih-action=classic]');if(classic)classic.hidden=!rpc.expanded;return}
  const b=event.target.closest('[data-workspace-nav]');if(b){event.preventDefault();if(b.dataset.workspaceNav==='import')st().importContext=null;void root.route(b.dataset.workspaceNav).catch(error=>root.showPageError?.(error,'Navigation'));return}
  const path=event.target.closest('[data-rpc-path]');
  if(path){
   if(path.dataset.rpcPath==='knowledge'&&!rpc.expanded)doc.querySelector('[data-rpc-learning-details]')?.click();
   const rpcFamily=rpc.saved?.family_id||rpc.mode==='existing'&&rpc.family_id;
   if(['documents','tracking'].includes(path.dataset.rpcPath)&&rpcFamily){void root.openFamily(rpcFamily,path.dataset.rpcPath==='documents'?'documents':'case').then(()=>{if(path.dataset.rpcPath==='tracking')root.IPBoxProcessPaths?.focusProcedure(rpc.procedure||'RPC',Brief.context(rpc).year)}).catch(error=>root.toast?.(error.message));return}
   const target=doc.querySelector(path.dataset.rpcPath==='context'?'.rpcContext':'.rpcKnowledgeHeading');
   target?.scrollIntoView({block:'start',behavior:root.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
   const focus=target?.querySelector('select,input,button');if(focus)focus.focus({preventScroll:true});return;
  }
  if(event.target.closest('[data-clear-import-context]')){st().importContext=null;doc.querySelector('.missionImportContext')?.remove();return}
  if(event.target.closest('[data-mission-next-round]')){const saved=draft.saved;draft={...draft,request_id:uid(),mode:'existing',family_id:saved.family_id,saved:null,summary:'',event_date:'',files:[],documents:[],complete:false,deliverable:'',due_date:'',due_kind:''};void renderControl();return}
  if(event.target.closest('[data-rpc-open-documents]')&&(rpc.saved?.family_id||rpc.family_id)){void root.openFamily(rpc.saved?.family_id||rpc.family_id,'documents');return}
  if(event.target.closest('[data-mission-open-selected]')&&draft.family_id){void root.openFamily(draft.family_id,'case').then(()=>root.IPBoxProcessPaths?.focusProcedure(draft.procedure,draft.fiscal_years));return}
 });
 doc.addEventListener('click',event=>{
  const button=event.target.closest('[data-action="bi-use-sie-candidate"]');if(!button||st().view!=='sie')return;
  event.preventDefault();event.stopImmediatePropagation();root.closeModal();
  const value=button.dataset.value,known=(st().worklist||[]).find(f=>f.sie===value);
  st().biFilters={...st().biFilters,region:known?.region||'',city:'',sie:value};void root.route('bi').catch(error=>root.showPageError(error,'Cartographie'));
 },true);
})(typeof window!=='undefined'?window:globalThis);
