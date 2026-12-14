/* Conversation surface for the existing DigiBot workflow; no implicit external send. */
(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fold=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 const routeLabels={home:'Mon espace',cases:'Portefeuille',control:'Contrôle fiscal / DIC',learning:'Préparer une RPC',sie:'Identifier un SIE',import:'Dataroom',bi:'Cartographie',docs:'Guide utilisateur'};
 const tabLabels={overview:'Vue du dossier',case:'Parcours et étapes',decisions:'Décisions annuelles',documents:'Pièces du dossier',analysis:'Motifs et apprentissages',quality:'Points à corriger'};
 const filterNames={region:'Région',year:'Exercice',city:'Ville',sie:'SIE',inspector:'Inspecteur',control_direction:'Direction',tribunal:'Juridiction',procedure:'Procédure',outcome:'Situation',axis:'Axe',motif:'Motif',amount_nature:'Nature financière',sector:'Secteur',activity:'Sous-activité',queue:'Liste',q:'Recherche'};
 const queueNames={all:'Tous',priority:'Priorités',favorites:'Favoris',recent:'Récents',missing:'Pièces à rattacher',multi:'Multiprocess',active:'En cours'};
 const filterSummary=c=>Object.entries(c.filters||{}).filter(([k,v])=>v&&Object.hasOwn(filterNames,k)).map(([k,v])=>filterNames[k]+' : '+(k==='queue'&&Object.hasOwn(queueNames,v)?queueNames[v]:v)).join(' · ');
 function cohortContext(data,base={}){
   const filters={...(data.filters||{}),[data.scope_type]:data.scope_value,procedure:data.procedure||'',year:data.year||''};
   const cases=(data.cases||[]).slice(0,50).map(c=>{const scoped=Boolean(data.procedure||data.year),years=Array.isArray(c.matching_years)?c.matching_years.filter(y=>!data.year||String(y)===String(data.year)):[];return {...c,years:scoped?years:c.years,process_lanes:data.procedure?[data.procedure]:data.year?[]:c.process_lanes,current_stage:scoped?'':c.current_stage,lifecycle:scoped?'':c.lifecycle}}),documents=[...new Map(cases.flatMap(c=>c.documents||[]).map(d=>[Number(d.id),d])).values()],ids=cases.map(c=>c.family_id);
   const scopeLabel=['sector','activity'].includes(data.scope_type)?root.SIEGateLocalLearning?.activityLabel?.(data.scope_value)||data.scope_value:data.scope_value;
   return {...base,family_id:'',piece_facts:[],company:'Cas comparables · '+scopeLabel,loading:false,inspector:'',consultant_in_charge:'',region:filters.region||'',city:filters.city||'',city_basis:'',sie:filters.sie||'',sector:filters.sector||'',activity:filters.activity||'',
    scope_key:JSON.stringify([base.scope_key,'local-cases',data.scope_type,data.scope_value,data.procedure,data.year,Object.entries(data.filters||{}).sort(([a],[b])=>a.localeCompare(b)),ids]),
   family_ids:ids,portfolio_count:Number(data.total||0),related_cases:cases,documents,motifs:cases.flatMap(c=>c.motifs||[]),
    years:data.year?[String(data.year)]:[],process_key:'',processes:[],filters};
 }
 function validateReply(raw,c){
  if(!raw||typeof raw.text!=='string'||!raw.text.trim())throw Error('Réponse vide');
  const known=new Set((c.documents||[]).map(d=>Number(d.id))),actions=[],sources=[];
  for(const s of Array.isArray(raw.sources)?raw.sources:[]){if(known.has(s?.document_id)&&Number.isSafeInteger(s.page)&&s.page>0&&s.page<=10000&&!sources.some(x=>x.document_id===s.document_id&&x.page===s.page))sources.push({document_id:s.document_id,page:s.page});if(sources.length===30)break;}
  const citedPages=new Set((c.piece_facts||[]).map(x=>x.document_id+'-'+x.page));
  for(const match of raw.text.matchAll(/#(\d+)\s*[,·:]?\s*p\.\s*(\d+)/gi)){
   const document_id=Number(match[1]),page=Number(match[2]);
   if(sources.length>=30)break;
   if(known.has(document_id)&&citedPages.has(document_id+'-'+page)&&!sources.some(x=>x.document_id===document_id&&x.page===page))sources.push({document_id,page});
  }
  for(const a of Array.isArray(raw.actions)?raw.actions:[]){
   if(a?.kind==='document'&&known.has(a.document_id))actions.push({kind:'document',document_id:a.document_id});
   if(a?.kind==='family'&&((c.family_id&&a.family_id===c.family_id)||(!c.family_id&&(c.family_ids||[]).includes(a.family_id)))&&Object.hasOwn(tabLabels,a.tab))actions.push({kind:'family',family_id:a.family_id,tab:a.tab});
   if(a?.kind==='route'&&Object.hasOwn(routeLabels,a.view))actions.push({kind:'route',view:a.view});
   if(a?.kind==='rpc'&&c.family_id&&a.family_id===c.family_id)actions.push({kind:'rpc',family_id:c.family_id});
   if(actions.length===10)break;
  }
  return {text:raw.text.trim().slice(0,20000),sources,actions};
 }
 function relevantFacts(question,c){
  const terms=[...new Set(fold(question).match(/[a-z0-9]{4,}/g)||[])];
  const score=x=>terms.reduce((sum,t)=>sum+(fold(x.topic).includes(t)?3:0)+(fold(x.quote).includes(t)?1:0),0);
  const ranked=(c.piece_facts||[]).map(x=>({x,score:score(x)})).sort((a,b)=>b.score-a.score);
  const selected=[],seen=new Set();
  for(const {x} of ranked){
   const key=JSON.stringify([x.document_id,x.page,x.quote]);
   if(!seen.has(key)){seen.add(key);selected.push(x)}
   if(selected.length===12)break;
  }
  return selected;
 }
 const factLine=x=>`#${x.document_id} p. ${x.page} · ${x.topic} · ${[x.status,x.kind].filter(Boolean).join(' · ')}
${x.summary?x.summary+' — ':''}« ${x.quote} »`;
 function localAnswer(question,c){
  const q=fold(question),family=!!c.family_id,open=tab=>({kind:'family',family_id:c.family_id,tab});
  if(c.related_cases){
   const cases=c.related_cases,text=[`${c.portfolio_count} dossier(s) correspondant(s) · ${cases.length} présenté(s).`,filterSummary(c),
    ...cases.map(x=>[x.company+' · '+(Array.isArray(x.years)?x.years.join(', '):x.years||'exercices à préciser'),
     'Voies identifiées : '+((x.process_lanes||[]).join(' / ')||'à qualifier'),
     (x.documents||[]).length+' pièce(s) référencée(s).',
     x.motifs?.length?'Motifs validés sur pièces : '+x.motifs.map(m=>[m.category,m.submotive,m.fact].filter(Boolean).join(' · ')+(m.pages?' (p. '+m.pages+')':'')).join(' ; '):'Aucun motif validé sur pièce dans ce périmètre.'].join('\n')),
    'Synthèse des références disponibles. Les pièces restent à consulter avant toute conclusion sur un autre dossier.'].filter(Boolean).join('\n\n');
   return {origin:'local',text,actions:cases.slice(0,10).map(x=>({kind:'family',family_id:x.family_id,tab:'analysis'})),sources:[]};
  }
  if(!family)return {origin:'local',text:(Number.isInteger(c.portfolio_count)?c.portfolio_count+' dossiers dans le périmètre affiché.\n':'')+(filterSummary(c)?filterSummary(c)+'\n':'')+'Choisissez un dossier pour retrouver ses exercices, ses parcours et ses pièces. Vous pouvez aussi ouvrir une mission depuis ces raccourcis.',actions:[{kind:'route',view:'cases'},{kind:'route',view:'control'},{kind:'route',view:'learning'},{kind:'route',view:'bi'}],sources:[]};
  if(c.piece_facts?.length&&/fait|theme|analy|justificatif|nexus|originalit|revenu|redevance|resum/.test(q)){
   const facts=relevantFacts(question,c);
   return {origin:'local',text:facts.map(factLine).join('\n\n'),actions:[open('analysis')],sources:facts.map(x=>({document_id:x.document_id,page:x.page}))};
  }
  let text='',actions=[];
  if(/apprentissage|connaissance|apprendre/.test(q)){
   text='Les apprentissages se construisent à partir des pièces et des faits vérifiés. Consultez les observations locales, corrigez si nécessaire, puis créez une proposition pour revue humaine. Une nouvelle analyse ne devient pas automatiquement une règle validée.';
   actions=[open('analysis'),open('documents')];
  }else if(/motif|rejet|nexus|cir\b/.test(q)){
   text=c.motifs?.length?'Motifs validés dans ce périmètre :\n'+c.motifs.map(m=>'• '+[m.category,m.submotive,m.fact].filter(Boolean).join(' · ')+(m.pages?' (p. '+m.pages+')':'')).join('\n'):'Aucun motif validé et rattaché à une pièce dans ce périmètre. Ouvrez les motifs du dossier pour examiner les observations et compléter leur validation.';
   actions=[open('analysis'),open('documents')];
  }else if(/piece|document|source|ocr/.test(q)){
   text=c.documents?.length?c.documents.length+' pièce(s) dans ce périmètre. Ouvrez une pièce pour consulter son texte, ses passages et ses propositions d’analyse.':'Aucune pièce rattachée dans ce périmètre. La bibliothèque du dossier permet de vérifier les rattachements et d’ajouter les documents manquants.';
   actions=[...(c.documents||[]).slice(0,5).map(d=>({kind:'document',document_id:d.id})),open('documents')];
  }else if(/rpc|reclamation/.test(q)){
   text='La préparation reprend ce dossier'+(c.years.length===1?' et l’exercice '+c.years[0]:'. Choisissez ensuite l’exercice concerné')+'. Consultez les pièces et les motifs validés, puis corrigez ou complétez votre préparation. Aucun dépôt ni validation n’est effectué par cet assistant.';
   actions=[{kind:'rpc',family_id:c.family_id},open('documents'),open('analysis')];
  }else if(/etape|parcours|controle|process/.test(q)){
   text=c.processes?.length?'Voies identifiées :\n'+c.processes.map(p=>'• '+p.type+(p.years.length?' · '+p.years.join(', '):' · exercices à préciser')).join('\n')+'\nConsultez les étapes pour distinguer les événements observés, les pièces et les points à confirmer.':'Aucun parcours structuré dans ce périmètre. Les étapes du dossier restent modifiables par le consultant.';
   actions=[open('case'),open('documents')];
  }else{
   text=[c.company,'Exercices : '+(c.years.join(', ')||'à préciser'),'SIE : '+(c.sie||'à identifier'),'Inspecteur : '+(c.inspector||'à préciser'),'Consultant : '+(c.consultant_in_charge||'à attribuer'),'Ville : '+(c.city||'à préciser'),(c.documents||[]).length+' pièce(s) référencée(s) · '+(c.motifs||[]).length+' motif(s) validé(s)'].join('\n');
   actions=[open('case'),open('documents'),open('overview')];
  }
  return {origin:'local',text,actions,sources:[]};
 }
 function buildBrief(question,c){
  if(c.related_cases)return 'Question : '+question+'\n'+localAnswer(question,c).text+'\nPour chaque dossier, dans l’ordre de pertinence, indique les critères communs, les exercices, les faits documentés et les points à vérifier. Termine par les limites de la comparaison.\n'+c.related_cases.map(x=>[x.company,(x.relevance?.matched||[]).join(', '),(x.cities||[]).join(', '),x.activity?.code,(x.documents||[]).map(d=>'#'+d.id+' '+d.filename).join(', ')].filter(Boolean).join(' · ')).join('\n')+'\nRéférences des pièces :\n'+(c.documents||[]).map(d=>'#'+d.id+' '+d.filename).join('\n')+'\nNe pas inférer une issue ou un motif pour le dossier en préparation. Citer les pièces et pages uniquement après lecture. Toutes les corrections restent soumises au consultant.';
  return ['Question : '+(question||'M’aider à examiner ce dossier.'),'Dossier : '+(c.company||'Aucun dossier sélectionné'),'Périmètre : '+(filterSummary(c)||'Dossier sélectionné'),'Exercices : '+(c.years?.join(', ')||'à préciser'),'SIE : '+(c.sie||'à préciser'),'Inspecteur : '+(c.inspector||'à préciser'),'Consultant : '+(c.consultant_in_charge||'à attribuer'),'Ville : '+(c.city||'à préciser'),'Voies identifiées : '+(c.processes||[]).map(p=>p.type+' ['+p.years.join(', ')+']').join(' ; '),'Extraits du périmètre. Conserver le statut de chaque passage. Citer au format #123 p. 4.',...relevantFacts(question,c).map(factLine),'Références de pièces (texte intégral non inclus) :',...(c.documents||[]).map(d=>'• #'+d.id+' '+d.filename+(d.years?.length?' · '+d.years.join(', '):'')),'Motifs validés disponibles :',...(c.motifs||[]).map(m=>'• '+[m.category,m.submotive,m.fact].filter(Boolean).join(' · ')+(m.pages?' · p. '+m.pages:'')),'Séparer les faits documentés des informations à confirmer. Ne pas inventer de conclusion, de date, de montant ou de motif. Citer le document et la page uniquement après lecture de la pièce. Toutes les propositions nécessitent une validation humaine.'].join('\n');
 }
 function requestPayload(messages,c,brief){
  const keys=['version','scope_key','view','tab','family_id','company','years','region','city','city_basis','sie','inspector','consultant_in_charge','process_key','processes','documents','motifs','filters','portfolio_count','family_ids','related_cases'];
  const context=Object.fromEntries(keys.filter(k=>Object.hasOwn(c,k)).map(k=>[k,c[k]]));
  return JSON.parse(JSON.stringify({version:1,context,brief:String(brief||'').slice(0,50000),messages:messages.slice(-30).filter(m=>!m.stale&&['user','assistant'].includes(m.role)).map(m=>({role:m.role,content:String(m.text||'').slice(0,20000),origin:m.origin||'user'}))}));
 }
 async function runConnector(adapter,payload,{signal,timeoutMs=190000}={}){
  if(signal?.aborted)throw Error('aborted');
  const local=new AbortController();let timer,rejectAbort;
  const aborted=new Promise((_,reject)=>{rejectAbort=reject});
  const cancel=()=>{local.abort();rejectAbort(Error('aborted'))};
  signal?.addEventListener('abort',cancel,{once:true});
  timer=setTimeout(cancel,timeoutMs);
  try{return await Promise.race([adapter.send(payload,{signal:local.signal}),aborted])}
  finally{clearTimeout(timer);signal?.removeEventListener('abort',cancel)}
 }
 const api={validateReply,localAnswer,buildBrief,requestPayload,runConnector,cohortContext};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.SIEGateAssistant=api;
 if(!root.document||!root.IPBox)return;
 const doc=root.document,threads=new Map();
 let connector=null,ctx=null,thread=null,serial=0,controller=null,notice='',previousFocus=null,pinnedCases=false;
 doc.body.insertAdjacentHTML('beforeend',`<button type="button" class="digibotLauncher" data-assistant-open aria-label="Ouvrir l’assistant DigiBot" aria-haspopup="dialog" aria-controls="digibotAssistantDialog"><span aria-hidden="true">✧</span><b>DigiBot</b></button><dialog id="digibotAssistantDialog" class="digibotAssistant" aria-labelledby="digibotAssistantTitle"><header class="assistantHeader"><span class="assistantAvatar" aria-hidden="true">✧</span><div><h2 id="digibotAssistantTitle">DigiBot</h2><p data-assistant-mode>Mode préparation</p></div><button type="button" data-assistant-clear title="Nouvelle conversation dans ce périmètre" aria-label="Nouvelle conversation">＋</button><button type="button" data-assistant-close aria-label="Fermer DigiBot">×</button></header><div class="assistantScroll"><section class="assistantScope" aria-label="Contexte de la conversation"></section><div class="assistantSuggestions" aria-label="Questions suggérées"></div><div class="assistantMessages" role="log" aria-label="Conversation" aria-live="polite" aria-relevant="additions"></div><details class="assistantBrief"><summary>Préparer les consignes pour DigiBot</summary><label><span>Consigne modifiable et références du périmètre</span><textarea id="assistantBriefText" rows="7" maxlength="50000"></textarea></label><div><button type="button" data-assistant-refresh-brief>Actualiser depuis le dossier</button><button type="button" data-assistant-copy>Copier les consignes</button></div></details></div><form class="assistantComposer"><button type="button" data-assistant-login hidden>Connexion SSO Leyton</button><p class="assistantNotice" role="status" aria-live="polite"></p><label for="assistantQuestion">Votre question</label><div><textarea id="assistantQuestion" rows="2" maxlength="3000" placeholder="Une question sur ce dossier…"></textarea><button type="submit" aria-label="Poser la question">↑</button></div><small data-assistant-disclosure>Pour discuter ici, chargez outils/extension-digibot-edge dans Edge puis actualisez la page.</small></form></dialog>`);
 const dialog=doc.querySelector('#digibotAssistantDialog'),question=doc.querySelector('#assistantQuestion'),brief=doc.querySelector('#assistantBriefText');
 dialog.querySelector('.assistantHeader').after(dialog.querySelector('.assistantScope'));
 function stop(){serial++;controller?.abort();controller=null;if(thread)thread.pending=false}
 function actionLabel(a){if(a.kind==='document')return (ctx.documents||[]).find(d=>d.id===a.document_id)?.filename||'Consulter la pièce';if(a.kind==='family')return (ctx.related_cases?.find(x=>x.family_id===a.family_id)?.company+' · ').replace('undefined · ','')+(tabLabels[a.tab]||'Ouvrir le dossier');if(a.kind==='rpc')return 'Préparer cette RPC';return routeLabels[a.view]||'Ouvrir'}
 function switchContext(c){
  if(!c)return;
  if(ctx?.scope_key!==c.scope_key){stop();notice='';ctx=c;if(!threads.has(c.scope_key))threads.set(c.scope_key,{messages:[],draft:'',brief:'',briefDirty:false,pending:false});thread=threads.get(c.scope_key);if(threads.size>40)threads.delete(threads.keys().next().value);}
  else ctx=c;
   if(!c.loading){const signature=JSON.stringify([c.piece_facts,c.documents,c.motifs,c.processes,c.region,c.city,c.sie,c.inspector,c.consultant_in_charge,c.portfolio_count,c.related_cases]);if(thread.signature&&thread.signature!==signature){stop();thread.messages.forEach(m=>{if(m.role==='assistant')m.stale=true});thread.needsReview=true;}thread.signature=signature;}
  paint();
 }
 function paint(){
  if(!ctx||!thread)return;
  dialog.querySelector('[data-assistant-mode]').textContent=connector?'Mode conversation':'Mode préparation';
  dialog.querySelector('.assistantScope').innerHTML=`<span>${ctx.family_id?'Dossier sélectionné':ctx.view==='bi'?'Périmètre cartographique':'Votre espace'}</span><strong>${E(ctx.loading?'Chargement du dossier…':ctx.company||(Number.isInteger(ctx.portfolio_count)?ctx.portfolio_count+' dossier(s) dans la liste affichée':'Choisissez un dossier pour préciser le contexte'))}</strong><p>${E([ctx.processes?.map(p=>p.type).join(' / '),ctx.years?.join(' · '),ctx.sie||ctx.filters?.sie,ctx.region||ctx.filters?.region,!ctx.family_id?filterSummary(ctx):''].filter(Boolean).join(' · '))}</p>${ctx.family_id?`<small>${ctx.documents.length} pièce(s) référencée(s) · ${ctx.motifs.length} motif(s) validé(s)</small>`:''}`;
  dialog.querySelector('.assistantSuggestions').innerHTML=root.SIEGateResearch?.workflowHtml(ctx,{busy:thread.pending})||['Résumer le dossier','Voir les pièces','Motifs validés','Préparer une RPC'].map(q=>`<button type="button" data-assistant-suggestion="${E(q)}"${thread.pending||ctx.loading?' disabled':''}>${E(q)}</button>`).join('');
  dialog.querySelector('.assistantMessages').innerHTML=thread.messages.map((m,i)=>`<article class="assistantMessage ${m.role}${m.stale?' stale':''}" data-message-index="${i}"><small>${m.role==='user'?'Vous':m.stale?'Réponse antérieure · dossier actualisé':m.origin==='local'?'Repères du dossier':'DigiBot · proposition à relire'}</small><p>${E(m.text)}</p>${m.role==='assistant'?`<div class="assistantActions">${validateReply(m,ctx).actions.map((a,j)=>`<button type="button" data-assistant-message="${i}" data-assistant-action="${j}">${E(actionLabel(a))} <span aria-hidden="true">↗</span></button>`).join('')}${validateReply(m,ctx).sources.map(s=>`<button type="button" data-assistant-source="${s.document_id}" data-assistant-page="${s.page}">Pièce #${s.document_id} · p. ${s.page} · à vérifier ↗</button>`).join('')}</div>`:''}</article>`).join('')+(thread.pending?'<p class="assistantPending" role="status">Réponse en cours…</p>':'');
  if(!thread.messages.length)dialog.querySelector('.assistantMessages').innerHTML='<div class="assistantEmpty"><span aria-hidden="true">✧</span><h3>Avançons dans votre dossier</h3><p>Retrouvez les pièces, les parcours et les motifs validés. Vous gardez la main sur chaque correction.</p></div>';
  question.value=thread.draft;question.disabled=thread.pending||!!ctx.loading;
  dialog.querySelector('.assistantComposer button').disabled=thread.pending||!!ctx.loading;
  dialog.querySelector('.assistantComposer button').setAttribute('aria-label',connector?'Envoyer la question à DigiBot':'Afficher les repères locaux');
  dialog.querySelector('.assistantNotice').textContent=notice||(thread.needsReview?(thread.briefDirty?'Le dossier a changé. Relisez les réponses précédentes et actualisez vos consignes.':'Le dossier a changé. Les réponses antérieures sont à relire.'):'');
  dialog.querySelector('[data-assistant-disclosure]').textContent=connector?'Votre question et le contexte affiché sont transmis à DigiBot Leyton.':'Pour discuter ici, chargez outils/extension-digibot-edge dans Edge puis actualisez la page.';
  if(!thread.briefDirty)thread.brief=buildBrief(thread.draft||[...thread.messages].reverse().find(m=>m.role==='user')?.text||'',ctx);
  dialog.querySelector('[data-assistant-login]').hidden=!connector?.login;
  brief.value=thread.brief;
 }
 async function open(){
  if(dialog.open){question.focus();return}
  previousFocus=doc.activeElement;switchContext(root.SIEGateNavigation.context());dialog.showModal();doc.querySelector('.digibotLauncher').hidden=true;
  await root.SIEGateNavigation.refresh({force:true});if(dialog.open&&!question.disabled)question.focus();
 }
 api.open=open;
 api.context=()=>ctx;
 api.openForCases=async function(data,base){
  pinnedCases=true;previousFocus=doc.activeElement;switchContext(cohortContext(data,base));
  if(!dialog.open)dialog.showModal();doc.querySelector('.digibotLauncher').hidden=true;root.dispatchEvent(new CustomEvent('sie:assistant-context-change',{detail:ctx}));
  brief.closest('details').open=false;
  await submit('Résumer ces cas, leurs faits documentés et les points à vérifier pour ma préparation.');
 };
 function close(){stop();dialog.close()}
 dialog.addEventListener('close',()=>{stop();pinnedCases=false;doc.querySelector('.digibotLauncher').hidden=false;if(previousFocus?.isConnected)previousFocus.focus()});
 dialog.addEventListener('cancel',()=>stop());
 api.registerConnector=function(adapter){
  if(adapter!==null&&(!adapter||typeof adapter.send!=='function'||typeof adapter.id!=='string'||!adapter.id.trim()))throw Error('Connecteur invalide');
  stop();connector=adapter;paint();return ()=>{if(connector===adapter){stop();connector=null;paint()}};
 };
 async function submit(text){
  text=String(text||'').trim().slice(0,3000);if(!text||!thread||thread.pending||ctx.loading)return;
  const local=thread,c={...ctx},key=c.scope_key,who=API.profile().id,adapter=connector;
  if(local.messages.at(-1)?.role==='user'&&local.messages.at(-1).text===text)local.messages.pop();
  local.messages.push({role:'user',text,origin:'user'});local.messages=local.messages.slice(-50);local.draft='';notice='';
  if(!adapter){local.messages.push({role:'assistant',...localAnswer(text,c)});paint();question.focus();dialog.querySelector('.assistantMessages article:last-child')?.scrollIntoView({block:'nearest'});return}
  const n=++serial;controller=new AbortController();const signal=controller.signal;local.pending=true;paint();
  try{
   const raw=await runConnector(adapter,requestPayload(local.messages,c,local.briefDirty?local.brief:buildBrief(text,c)),{signal});
   if(n!==serial||ctx.scope_key!==key||API.profile().id!==who||signal.aborted)return;
   local.messages.push({role:'assistant',origin:'agent',...validateReply(raw,c)});
  }catch(error){
   if(n===serial&&ctx.scope_key===key){notice=(adapter.id==='digibot-edge' && error.message!=='aborted' && error.message) || 'La réponse n’a pas pu être reçue. Votre question reste modifiable ; vous pouvez réessayer.';local.draft=text;}
  }finally{
   if(n===serial){local.pending=false;controller=null;paint();question.focus();}
  }
 }
 api.submit=submit;
 dialog.querySelector('form').addEventListener('submit',event=>{event.preventDefault();void submit(question.value)});
 question.addEventListener('input',()=>{if(thread)thread.draft=question.value});
 question.addEventListener('keydown',event=>{if(event.key==='Enter'&&(event.ctrlKey||event.metaKey)){event.preventDefault();void submit(question.value)}});
 brief.addEventListener('input',()=>{if(thread){thread.brief=brief.value;thread.briefDirty=true}});
 dialog.querySelector('[data-assistant-login]').addEventListener('click',async event=>{
  const button=event.currentTarget;button.disabled=true;notice='Connexion à Leyton en cours…';paint();
  try{await connector.login();notice='Session Leyton connectée. Vous pouvez envoyer votre question.'}
  catch(error){notice=error.message}
  finally{button.disabled=false;paint()}
 });
 doc.addEventListener('click',event=>{if(event.target.closest('[data-assistant-open]'))void open()});
 dialog.addEventListener('click',async event=>{
  if(event.target.closest('[data-assistant-close]')){close();return}
  if(event.target.closest('[data-assistant-clear]')){stop();thread.messages=[];thread.draft='';thread.briefDirty=false;thread.needsReview=false;notice='';paint();question.focus();return}
  const suggested=event.target.closest('[data-assistant-suggestion]');if(suggested){await submit(suggested.dataset.assistantSuggestion);return}
  if(event.target.closest('[data-assistant-refresh-brief]')){thread.briefDirty=false;notice='Consignes actualisées à partir du dossier.';paint();brief.focus();return}
  if(event.target.closest('[data-assistant-copy]')){try{await navigator.clipboard.writeText(brief.value);notice='Consignes copiées. Vous pouvez les relire dans DigiBot avant de joindre les pièces.'}catch{brief.focus();brief.select();notice='Utilisez Ctrl+C pour copier les consignes sélectionnées.'}dialog.querySelector('.assistantNotice').textContent=notice;return}
  const action=event.target.closest('[data-assistant-action]'),source=event.target.closest('[data-assistant-source]');
  let target;
  if(source)target={kind:'document',document_id:Number(source.dataset.assistantSource),page:Number(source.dataset.assistantPage)};
  else if(action)target=validateReply(thread.messages[Number(action.dataset.assistantMessage)],ctx).actions[Number(action.dataset.assistantAction)];
  if(!target)return;
  const c=ctx;
  close();
  try{
   if(target.kind==='document'){if(target.page)root.viewDocument(target.document_id,String(target.page));else await root.openDocumentAnalysis(target.document_id);}
   else if(target.kind==='family')await root.openFamily(target.family_id,target.tab);
   else if(target.kind==='rpc')await root.SIEGateNavigation.go('rpc');
   else await root.route(target.view);
  }catch(error){root.toast?.(error.message)}
 });
 root.addEventListener('sie:context-change',event=>{if(pinnedCases&&dialog.open){if(event.detail.scope_key!==root.SIEGateLocalLearning?.baseScopeKey?.()){pinnedCases=false;switchContext(event.detail)}return}switchContext(event.detail)});
 root.addEventListener('sie:context-error',()=>{notice='Le contexte n’a pas pu être chargé. Réouvrez DigiBot pour réessayer.';if(dialog.open)dialog.querySelector('.assistantNotice').textContent=notice});
 root.addEventListener('keydown',event=>{
  if(!dialog.open||!['Tab','Escape'].includes(event.key))return;
  event.stopImmediatePropagation();
  if(event.key==='Tab'){
   const list=[...dialog.querySelectorAll('button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),summary')].filter(e=>{const closed=e.closest('details:not([open])');return e.getClientRects().length&&(!closed||closed.querySelector('summary')?.contains(e))});
   const first=list[0],last=list.at(-1);
   if(event.shiftKey&&(doc.activeElement===first||!dialog.contains(doc.activeElement))){event.preventDefault();last?.focus()}
   else if(!event.shiftKey&&(doc.activeElement===last||!dialog.contains(doc.activeElement))){event.preventDefault();first?.focus()}
  }
 },true);
})(typeof window!=='undefined'?window:globalThis);
