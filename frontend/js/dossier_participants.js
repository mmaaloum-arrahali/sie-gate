/* Family assignments and the people named on each piece stay distinguishable. */
(function(root){
 'use strict';
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fold=value=>value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
 const sieLabels={'sie marseille republique':'SIE Marseille République','sie chambery':'SIE Chambéry','sie saint malo':'SIE Saint-Malo','sie saint denis':'SIE Saint-Denis','sie saint etienne':'SIE Saint-Étienne','sie angouleme':'SIE Angoulême','sie merignac castelnau':'SIE Mérignac / Castelnau'};
 function plausible(value,kind){
  const key=fold(String(value||''));
  if(!key||/\b(dossier|objet|comptabilite|nous venons|nous revenons|elle depend|en date du|bp \d|cedex|parfaite consideration)\b/.test(key))return false;
  if(kind==='inspector')return /^[\p{L}][\p{L}’' -]+$/u.test(value)&&key.split(' ').length>=2&&key.split(' ').length<=6&&!/\b(finances publiques|inspectrice|inspecteur|verification)\b/.test(key);
  if(kind==='sie')return /^sie (?:de )?\S/.test(key);
  return true;
 }
 function suggestions(items,kind){
  const choices=new Map();
  for(const item of items||[]){
   const value=String((typeof item==='string'?item:item?.name)||'').trim().replace(/\s+/g,' ');
   if(!plausible(value,kind))continue;
   const key=kind==='sie'?fold(value).replace(/^sie de /,'sie '):fold(value);
   if(!choices.has(key))choices.set(key,{value,label:sieLabels[key]||value});
  }
  return [...choices.values()].sort((a,b)=>a.label.localeCompare(b.label,'fr'));
 }
 function optionsHTML(items,kind){
  return suggestions(items,kind).map(({value,label})=>`<option value="${E(value)}">${E(label)}</option>`).join('');
 }
 function reviewedValue(rows,key){
  const field=(rows||[]).find(row=>row.key===key&&row.status==='human_reviewed');
  return field?String(field.value??''):null;
 }
 function normalize(values){
  const found=new Set();return (Array.isArray(values)?values:[]).filter(v=>typeof v==='string').map(v=>v.trim().replace(/\s+/g,' ')).filter(v=>{const k=v.normalize('NFKC').toLocaleLowerCase('fr');if(!v||found.has(k))return false;found.add(k);return true});
 }
 function names(value){
  if(Array.isArray(value?.inspectors))return normalize(value.inspectors);
  if(Array.isArray(value?.derived_inspectors))return normalize(value.derived_inspectors);
  return normalize([value?.derived_inspector||value?.inspector||value?.manual_inspector||'']);
 }
 function allNames(value){return normalize([...names(value),...(value?.inspector_relations||[]).map(r=>r.name)]);}
 function hydrateLegacy(f){
  const hydrate=event=>{
   for(const [key,source] of [['participants','participants_json'],['historical_fact','history_json']]){
    if(event[key]!==undefined||!event[source])continue;
    try{const value=JSON.parse(event[source]);if(value&&typeof value==='object'&&!Array.isArray(value))event[key]=value;}catch{}
   }
  };
  for(const event of [...(f.events||[]),...(f.raw_events||[]),...(f.journeys?.processes||[]).flatMap(p=>p.events||[])])hydrate(event);
  return f;
 }
 function familyAffiliation(f){
  try{
   const a=JSON.parse(f.inspector_affiliation||'null');
   return a&&fold(a.name)===fold(f.manual_inspector||'')?a:null;
  }catch{return null}
 }
 function affiliationFields(kind='',service='',rpc=false){
  const attr=k=>rpc?` data-rpc-context="${k}"`:'';
  return `<label class="field"><span>Rattachement de l’inspecteur</span><select name="affiliation_kind"${attr('affiliation_kind')}>${options({'':'À préciser',sie:'SIE',direction:'Direction',pole:'Pôle',service:'Service',brigade:'Brigade'},kind)}</select></label><label class="field"><span>Nom de la direction, du SIE ou du service</span><input name="affiliation_service"${attr('affiliation_service')} maxlength="250" value="${E(service)}" placeholder="Ex. SIE Marseille République"></label>`;
 }
 const regionalSeats=[
  ['nouvelle aquitaine','gironde','Nouvelle-Aquitaine et Gironde'],
  ['occitanie','haute garonne','Occitanie et Haute-Garonne'],
  ['hauts de france','nord','Hauts-de-France et Nord'],
  ['pays de la loire','loire atlantique','Pays de la Loire et Loire-Atlantique'],
  ['provence alpes cote d azur','bouches du rhone','Provence-Alpes-Côte d’Azur et Bouches-du-Rhône']
 ];
 function dossierRoster(f){
  const entries=new Map(),documents=new Map((f.documents||[]).map(d=>[Number(d.id),d]));
  const contacts=new Map();
  for(const mention of f.contact_mentions||[]){
   if(!contacts.has(mention.document_id))contacts.set(mention.document_id,[]);
   contacts.get(mention.document_id).push(mention);
  }
  const yearsOf=value=>String(value||'').match(/\b20\d{2}\b/g)||[];
  function add(name,kind,occurrence,units=[]){
   let text=String(name||'').trim();
   let identity=fold(text);
   const sieKey=value=>fold(value).replace(/^(?:sie|service des impots des entreprises) (?:de |du |des )?/,'');
   let child='';
   if(kind!=='person'){
    // Separate an explicitly named division from its parent, including older tracker labels.
    const regional=/^(?:drfip|d r f i p|direction regionale des finances publiques) (.+)$/.exec(identity);
    if(regional){
     const parts=regional[1].split(/ division /);
     const territory=parts.shift().replace(/^(?:de la |de l |de |du |des |d )/,'')
       .replace(/ et (?:du departement |du |de la |de l |de |des )+/,' et ')
       .replace('nouvelle acquitaine','nouvelle aquitaine').replace('pays loire','pays de la loire');
     const known=regionalSeats.find(([region,dept])=>[region,region+' et '+dept,region+' '+dept].includes(territory));
     if(parts.length){
      const unit=parts.join(' division ');
      child='Division '+(/^(?:aff jur|(?:des )?affaires juridiques)$/.test(unit)?'des affaires juridiques':unit);
     }
     if(known)text='DRFIP '+known[2];
     else if(parts.length)text=text.split(/\bdivision\b/i)[0].replace(/[ ·,;–-]+$/,'');
     kind='direction';
     identity='drfip '+(known?known[0]:territory);
    }else if(kind==='sie'||/^sie |^service des impots des entreprises /.test(identity)||(kind==='service'&&f.derived_sie&&identity===sieKey(f.derived_sie))){
     kind='sie';identity=sieKey(text);text=sieLabels['sie '+identity]||text;
    }else if(/^(?:ta|tribunal administratif) /.test(identity)){
     kind='tribunal';identity=identity.replace(/^(?:ta|tribunal administratif) (?:de |du |des )?/,'ta ');
    }
   }
   const key=kind+'|'+identity;
   if(!text)return;
   if(!entries.has(key))entries.set(key,{name:text,kind,occurrences:[]});
   const entry=entries.get(key);
   for(const unit of [...units,child].filter(Boolean)){
    entry.units??=[];if(!entry.units.some(n=>fold(n)===fold(unit)))entry.units.push(unit);
   }
   if(occurrence&&!entry.occurrences.some(x=>(x.path===occurrence.path||!occurrence.path)&&x.event===occurrence.event&&x.document===occurrence.document&&x.page===occurrence.page&&x.note===occurrence.note))entry.occurrences.push(occurrence);
  }
  const linkedContacts=new Set();
  const insert=(event,processYears=[],path=null)=>{
   const variants=event.participant_assignments||[];
   const assigned=variants.length?variants.map(x=>[x.event_id,x.participants]):[[event.id,event.participants]];
   for(const [id,people] of assigned){
    if(!people)continue;
    const doc=documents.get(Number(people.document_id));
    const years=yearsOf(event.fiscal_years),docYears=yearsOf(doc?.fiscal_years);
    const occurrence={path,event:id,date:event.event_date||'',label:root.eventUiLabel?.(event)||event.stage_label||'Jalon',years:years.length?years:docYears.length?docYears:processYears,document:doc?.id,page:people.page_ref,note:people.note||'',documented:people.status==='documented'&&!!doc};
    for(const name of people.inspectors||[])add(name,'person',{...occurrence,service:(people.affiliations||[]).find(a=>a.name===name)?.service});
    for(const entity of people.entities||[]){
     const a=entity.authority||entity;add(a.name,a.kind||'service',occurrence,a.units);
    }
   }
  };
  for(const process of f.journeys?.processes||[]){
   for(const event of process.events||[]){
    insert(event,process.years||[],process);
    for(const doc of event.documents||[]){
     for(const c of contacts.get(doc.id)||[]){
      linkedContacts.add(c);
      add(c.name,'person',{service:c.service,path:process,event:event.id,document:doc.id,page:c.page_no,years:process.years||[],label:event.stage_label||'Étape',note:'Mention sur la pièce · '+(c.role||'rôle à préciser')});
     }
    }
    const occurrence={path:process,event:event.id,label:event.stage_label||'Étape du suivi',years:process.years||[],note:'Administration indiquée dans le suivi'};
    if(event.administration_entities?.length){
     for(const a of event.administration_entities)add(a.name,a.kind,occurrence,a.units);
    }else if(event.source_administration)add(event.administration_display||event.source_administration,event.administration_kind||'service',occurrence);
   }
   for(const p of process.participants||[])add(p.name,p.role==='inspecteur'?'person':p.role,{path:process,event:'annotation-'+p.id,label:'Intervention déclarée',years:[p.fiscal_year],note:p.note},p.units);
  }
  for(const c of f.contact_mentions||[]){
   if(!linkedContacts.has(c))add(c.name,'person',{service:c.service,document:c.document_id,page:c.page_no,years:yearsOf(documents.get(c.document_id)?.fiscal_years),label:c.role||'Contact sur la pièce'});
  }
  for(const p of f.journeys?.unassigned_participants||[])add(p.name,p.role==='inspecteur'?'person':p.role,{event:'annotation-'+p.id,label:p.procedure_type,years:[p.fiscal_year],note:p.note},p.units);
  for(const event of f.events||[])insert(event);
  for(const c of f.contacts||[])if(c.name)add(c.name,'person');
  const affiliation=familyAffiliation(f);
  if(affiliation){
   add(affiliation.name,'person',{service:affiliation.service,years:[],label:'Rattachement déclaré au dossier'});
   add(affiliation.service,affiliation.kind);
  }
  for(const name of allNames(f))add(name,'person');
  for(const [kind,name] of [['sie',f.derived_sie],['direction',f.control_direction],['tribunal',f.tribunal]])add(name,kind);
  // Older trackers omit the SIE prefix. Resolve an exact local match after all sources are known.
  for(const [key,entry] of entries){
   if(entry.kind!=='service')continue;
   const sie=entries.get('sie|'+fold(entry.name));
   if(!sie)continue;
   for(const occurrence of entry.occurrences)add(sie.name,'sie',occurrence);
   entries.delete(key);
  }
  return [...entries.values()];
 }
 function administrationHtml(items,headers=[]){
  const main=items.filter(x=>['sie','direction','tribunal'].includes(x.kind));
  const units=items.filter(x=>!['person','sie','direction','tribunal'].includes(x.kind));
  const parentKeys=new Map();
  for(const parent of main){
   for(const unit of parent.units||[]){
    const key=fold(unit);
    if(!parentKeys.has(key))parentKeys.set(key,new Set());
    parentKeys.get(key).add(parent);
   }
  }
  for(const h of headers){
   const words=new Set(fold(h.direction).split(' '));
   const matches=main.filter(a=>a.kind==='direction'&&fold(a.name).replace(/^drfip /,'direction regionale des finances publiques ').replace(/^ddfip /,'direction departementale des finances publiques ').split(' ').filter(w=>w.length>2&&!['des','departement'].includes(w)).every(w=>words.has(w)));
   if(matches.length!==1)continue;
   for(const name of h.units){
    const k=fold(name);
    if(!parentKeys.has(k))parentKeys.set(k,new Set());
    parentKeys.get(k).add(matches[0]);
    if(!units.some(x=>fold(x.name)===k))units.push({name});
   }
  }
  const grouped=new Map();
  for(const unit of units){
   const parents=parentKeys.get(fold(unit.name));
   const parent=parents?.size===1?[...parents][0]:null;
   if(!grouped.has(parent))grouped.set(parent,[]);
   grouped.get(parent).push(unit.name);
  }
  const tags=names=>names?.length?`<div class="actorUnitTags">${names.map(n=>`<span>${E(n)}</span>`).join('')}</div>`:'';
  return main.map(a=>`<li><b>${E(a.name)}</b>${tags(normalize([...(a.units||[]),...(grouped.get(a)||[])]))}</li>`).join('')+(grouped.has(null)?`<li><small>Services à rattacher</small>${tags(grouped.get(null))}</li>`:'');
 }
 function rosterHtml(f,link=root.documentLink){
  const groups=new Map();
  for(const entry of dossierRoster(f)){
   for(const x of entry.occurrences.length?entry.occurrences:[{}]){
    const path=x.path||null;
    if(!groups.has(path))groups.set(path,{actors:new Map(),facts:new Map()});
    const {actors,facts}=groups.get(path);
    if(!actors.has(entry))actors.set(entry,new Map());
    const service=x.service||'';
    const relations=actors.get(entry);
    if(!relations.has(service))relations.set(service,new Set());
    const years=(x.years||[]).map(String);
    const scopedYears=years.join(', ')===((path?.years||[]).map(String).join(', '))?'':years.join(', ');
    const detail=[x.label,x.date,scopedYears,x.note,x.documented?'Vérifié sur pièce':''].filter(Boolean).join(' · ');
    if(!detail&&!x.document)continue;
    const key=JSON.stringify([detail,x.document||null,String(x.page||'')]);
    if(!facts.has(key))facts.set(key,{number:facts.size+1,detail,document:x.document,page:x.page});
    relations.get(service).add(facts.get(key).number);
   }
  }
  if(!groups.size)return '';
  const sections=[];
  for(const [path,{actors,facts}] of groups){
   const names=[];
   for(const [entry,relations] of actors){
    const links=[];
    for(const [service,refs] of relations){
     const label=service?'→ '+E(service):entry.kind==='person'?(relations.size===1?'· Service à confirmer':''):'';
     links.push([label,refs.size?`<small>[${[...refs].join(', ')}]</small>`:''].filter(Boolean).join(' '));
    }
    names.push(`<li><strong>${E(entry.name)}</strong> ${links.filter(Boolean).join(' · ')}</li>`);
   }
   const notes=[...facts.values()].map(x=>`<li>${E(x.detail)} ${x.document&&link?link(Number(x.document),x.page,'Voir la pièce'):''}</li>`);
   sections.push(`<section><h4>${E(path?.label||(path?'Parcours':'Parcours à préciser'))} ${E((path?.years||[]).join(', '))}</h4><ul>${names.join('')}</ul>${notes.length?`<details><summary>Étapes et sources (${notes.length})</summary><ol>${notes.join('')}</ol></details>`:''}</section>`);
  }
  return `<section class="dossierActorRoster"><details><summary>Interventions par parcours et pièces sources</summary><div class="actorRosterGrid">${sections.join('')}</div></details></section>`;
 }
 function row(value,list='',service=null){return `<div class="inlineLookup" data-inspector-row><input data-inspector-name aria-label="Nom de l’inspecteur" maxlength="200" value="${E(value)}"${list?` list="${E(list)}"`:''}>${service===null?'':`<input data-inspector-service maxlength="250" aria-label="Service de rattachement" placeholder="Service de rattachement" value="${E(service)}">`}<button type="button" class="btn ghost small" data-inspector-remove aria-label="Retirer cet inspecteur">Retirer</button></div>`;}
 function editorHTML(id,values,{piece=false,people=[],affiliations=null}={}){
  const list=id+'Choices';
  return `<div class="field span2" id="${E(id)}" data-affiliations="${affiliations!==null}"><span>Inspecteurs / contrôleurs</span><datalist id="${E(list)}">${optionsHTML(people,'inspector')}</datalist><div data-inspector-rows>${normalize(values).map(value=>row(value,list,affiliations===null?null:affiliations.find(a=>a.name===value)?.service||'')).join('')}</div><button type="button" class="btn secondary small" data-inspector-add>+ Ajouter un inspecteur</button><small>${piece?'Renseignez les inspecteurs mentionnés sur cette pièce ou à cette étape.':'Intervenants du dossier. Précisez les personnes portées par chaque document dans « Modifier la pièce ».'}</small></div>`;
 }
 function bindEditor(id,doc=root.document){
  const host=doc?.getElementById(id);if(!host||host.dataset.bound)return;
  host.dataset.bound='1';host.addEventListener('click',event=>{
   if(event.target.closest('[data-inspector-add]')){host.querySelector('[data-inspector-rows]').insertAdjacentHTML('beforeend',row('',id+'Choices',host.dataset.affiliations==='true'?'':null));host.querySelector('[data-inspector-row]:last-child input')?.focus();}
   const remove=event.target.closest('[data-inspector-remove]');if(remove)remove.closest('[data-inspector-row]')?.remove();
  });
 }
 function editorValues(id,doc=root.document){return normalize([...doc.getElementById(id).querySelectorAll('[data-inspector-name]')].map(input=>input.value));}
 const entityKinds={sie:'SIE',direction:'Direction',pole:'Pôle',brigade:'Brigade',service:'Service',tribunal:'Tribunal',autre:'Autre entité'};
 const outcomes={'':'À qualifier',en_cours:'En cours',defavorable:'Position défavorable',favorable:'Position favorable',favorable_partiel:'Position partiellement favorable',abandon:'Abandon des rectifications',non_qualifie:'À qualifier'};
 const amountKinds={'':'Nature à préciser',gain_is_redresse:'Gain IS rectifié',gain_is_at_risk:'Gain IS contesté',gain_is_claimed:'Gain IS demandé',gain_is_accepted:'Gain IS admis',gain_is_refunded:'Gain IS remboursé'};
 const options=(values,selected)=>Object.entries(values).map(([key,label])=>`<option value="${E(key)}"${key===selected?' selected':''}>${E(label)}</option>`).join('');
 const documentOptions=(documents,selected)=>`<option value="">Aucune pièce citée</option>${(documents||[]).map(d=>`<option value="${Number(d.id)}"${Number(d.id)===Number(selected)?' selected':''}>${E(d.filename||'Document '+d.id)}</option>`).join('')}`;
 function entityRow(entity={}){return `<div class="stageEntityRow" data-stage-entity><select data-entity-kind aria-label="Type d’entité">${options(entityKinds,entity.kind||'direction')}</select><input data-entity-name aria-label="Nom de l’entité" maxlength="250" value="${E(entity.name||'')}" placeholder="Nom de la direction, du pôle, de la brigade…"><button type="button" class="btn ghost small" data-stage-entity-remove>Retirer</button></div>`}
 function stageEditorHTML(id,event={},workspace={}){
  const value=event.participants||{};
  const people=[...allNames(workspace),...(workspace.raw_events||[]).flatMap(item=>item.participants?.inspectors||[]),...(workspace.inspector_options||[])];
  return `<fieldset class="stageParticipantEditor span2" id="${E(id)}"><legend>Intervenants propres à cette étape</legend><p class="muted">RH1, RH2 et chaque autre jalon peuvent avoir des personnes et des entités différentes. Un dossier peut dépendre d’une direction seule.</p>${editorHTML(id+'Inspectors',value.inspectors||[],{piece:true,people,affiliations:value.affiliations||[]})}<div class="field"><span>Entités de contrôle</span><div data-stage-entities>${(value.entities||[]).map(entityRow).join('')}</div><button type="button" class="btn secondary small" data-stage-entity-add>+ Ajouter une entité</button></div><div class="formGrid"><label class="field"><span>Origine de ces intervenants</span><select data-stage-status>${options({declared:'Déclarés · à rapprocher des pièces',documented:'Vérifiés sur pièce'},value.status||'declared')}</select></label><label class="field"><span>Pièce de référence (facultatif pour une déclaration)</span><select data-stage-document>${documentOptions(workspace.documents,value.document_id)}</select></label><label class="field"><span>Page(s)</span><input data-stage-pages value="${E(value.page_ref||'')}" maxlength="100"></label><label class="field"><span>Précision / rôle</span><input data-stage-note value="${E(value.note||'')}" maxlength="3000" placeholder="Ex. supérieur hiérarchique, inspectrice, interlocuteur…"></label></div></fieldset>`;
 }
 function bindStageEditor(id,doc=root.document){
  bindEditor(id+'Inspectors',doc);
  const host=doc.getElementById(id);if(host.dataset.stageBound)return;host.dataset.stageBound='1';
  host.addEventListener('click',event=>{
   if(event.target.closest('[data-stage-entity-add]')){host.querySelector('[data-stage-entities]').insertAdjacentHTML('beforeend',entityRow());host.querySelector('[data-stage-entity]:last-child input')?.focus()}
   const remove=event.target.closest('[data-stage-entity-remove]');if(remove)remove.closest('[data-stage-entity]').remove();
  });
 }
 function stageEditorValues(id,doc=root.document){
  const host=doc.getElementById(id),get=selector=>host.querySelector(selector).value;
  const affiliations=[...host.querySelectorAll('[data-inspector-row]')].map(row=>({name:row.querySelector('[data-inspector-name]').value.trim().replace(/\s+/g,' '),service:row.querySelector('[data-inspector-service]')?.value.trim()})).filter(a=>a.name&&a.service);
  return {affiliations,inspectors:editorValues(id+'Inspectors',doc),entities:[...host.querySelectorAll('[data-stage-entity]')].map(row=>({kind:row.querySelector('[data-entity-kind]').value,name:row.querySelector('[data-entity-name]').value.trim()})).filter(e=>e.name),status:get('[data-stage-status]'),document_id:Number(get('[data-stage-document]'))||null,page_ref:get('[data-stage-pages]'),note:get('[data-stage-note]')};
 }
 function participantHTML(value){
  if(!value)return '';
  const values=[...normalize(value.inspectors||[]),...(value.entities||[]).map(e=>(entityKinds[e.kind]||e.kind)+' · '+e.name)];
  return `<div class="stageParticipants"><b>${E(values.join(' · ')||'Aucun intervenant renseigné pour cette étape')}</b><small>${value.status==='documented'?'Vérifiés sur pièce':'Déclarés · à rapprocher des pièces'}${value.document_id?` · <button type="button" class="textBtn" data-action="open-document-analysis" data-id="${Number(value.document_id)}">Document ${Number(value.document_id)}</button>`:''}${value.page_ref?' · p. '+E(value.page_ref):''}</small>${value.note?`<small>${E(value.note)}</small>`:''}</div>`;
 }
 function stageParticipantsHTML(event){
  const assignments=event.participant_assignments||[];
  if(assignments.length>1)return `<div class="stageParticipantVariants">${assignments.map(a=>`<div><small>Occurrence source ${Number(a.event_id)}</small>${participantHTML(a.participants)}</div>`).join('')}</div>`;
  return participantHTML(assignments[0]?.participants||event.participants);
 }
 const amountText=(amount,kind)=>`${amountKinds[kind]||kind||'Montant'} · ${Number(amount).toLocaleString('fr-FR',{maximumFractionDigits:2})} €`;
 function stageFactsHTML(event){
  const rawAmount=Number(event.amount_is||0),rawOutcome=event.outcome&&!['en_cours','non_qualifie'].includes(event.outcome)?outcomes[event.outcome]||event.outcome:'';
  const original=rawAmount||rawOutcome?`<div class="stageOriginalFact"><small>${String(event.source_tier||'').includes('tracker')?'Source de suivi · à confirmer sur pièce':'Valeur de la source'}</small><span>${E([rawOutcome,rawAmount?amountText(rawAmount,event.amount_kind):''].filter(Boolean).join(' · '))}</span></div>`:'';
  const fact=event.historical_fact;
  return `${original}${fact?`<div class="stageHistoricalFact"><small>${fact.status==='documented'?'Documenté':'Déclaré · à confirmer sur pièce'}${fact.document_id?` · <button type="button" class="textBtn" data-action="open-document-analysis" data-id="${Number(fact.document_id)}">Pièce ${Number(fact.document_id)}</button>`:''}${fact.page_ref?' · p. '+E(fact.page_ref):''}</small><span>${E([outcomes[fact.outcome]||fact.outcome,fact.amount_is!==undefined?amountText(fact.amount_is,fact.amount_kind):''].filter(Boolean).join(' · '))}</span>${fact.note?`<small>${E(fact.note)}</small>`:''}</div>`:''}`;
 }
 function historyEditorHTML(id,event={},workspace={}){
  const fact=event.historical_fact||{};
  return `<details class="stageHistoryEditor span2"${event.historical_fact?' open':''} id="${E(id)}"><summary>Position et montant à cette étape</summary><p class="muted">Une réduction ou un abandon ultérieur se saisit sur son propre jalon. Le montant initial et les totaux annuels sont conservés. La saisie ci-dessous complète les valeurs de la source.</p>${stageFactsHTML({...event,historical_fact:null})}<div class="formGrid"><label class="field"><span>Niveau de preuve</span><select data-history-status>${options({'':'Aucune qualification ajoutée',declared:'Déclaré · pièce attendue',documented:'Documenté sur pièce'},fact.status||'')}</select></label><label class="field"><span>Position à cette date</span><select data-history-outcome>${options(outcomes,fact.outcome||'')}</select></label><label class="field"><span>Montant à cette étape (€)</span><input type="number" min="0" step="0.01" data-history-amount value="${E(fact.amount_is??'')}" placeholder="Laisser vide si inconnu"></label><label class="field"><span>Nature du montant</span><select data-history-kind>${options(amountKinds,fact.amount_kind||'')}${fact.amount_kind&&!Object.hasOwn(amountKinds,fact.amount_kind)?`<option selected value="${E(fact.amount_kind)}">${E(fact.amount_kind)}</option>`:''}</select></label><label class="field"><span>Pièce de référence</span><select data-history-document>${documentOptions(workspace.documents,fact.document_id)}</select></label><label class="field"><span>Page(s)</span><input data-history-pages maxlength="100" value="${E(fact.page_ref||'')}"></label><label class="field span2"><span>Explication de la position / de son évolution</span><textarea data-history-note maxlength="3000">${E(fact.note||'')}</textarea></label></div></details>`;
 }
 function historyEditorValues(id,doc=root.document){
  const host=doc.getElementById(id),get=selector=>host.querySelector(selector).value,status=get('[data-history-status]');
  if(!status)return null;
  return {status,outcome:get('[data-history-outcome]'),...(get('[data-history-amount]')!==''?{amount_is:Number(get('[data-history-amount]'))}:{}),amount_kind:get('[data-history-kind]'),document_id:Number(get('[data-history-document]'))||null,page_ref:get('[data-history-pages]'),note:get('[data-history-note]')};
 }
 // The server applies the same spelling rules again when the form is saved.
 const typedField='#fmSie,#ecSie,[data-brief-sie],#fmTribunal,#fmControlDirection,[data-entity-name],[name="affiliation_service"],#sgParticipantName,[data-inspector-service]';
 function inputType(input){
  if(input.matches('[data-entity-name]'))return input.closest('[data-stage-entity]').querySelector('[data-entity-kind]');
  if(input.name==='affiliation_service')return input.closest('.formGrid')?.querySelector('[name="affiliation_kind"]');
  if(input.id==='sgParticipantName')return root.document.querySelector('#sgParticipantRole');
  return null;
 }
 const kindOf=(input,select)=>select?.value||(input.matches('#fmSie,#ecSie,[data-brief-sie]')?'sie':input.id==='fmControlDirection'?'direction':input.id==='fmTribunal'?'tribunal':'service');
 let sequence=0;
 root.document?.addEventListener('focusin',async event=>{
  const input=event.target;if(!input.matches?.(typedField)||typeof ensureOptions!=='function')return;
  const kind=kindOf(input,inputType(input));if(kind==='inspecteur')return;
  try{
   const opts=await ensureOptions();if(!input.isConnected)return;
   let list=input.nextElementSibling;
   if(list?.dataset.entityChoices!=='1'){
    list=root.document.createElement('datalist');list.dataset.entityChoices='1';list.id='entityChoices'+(++sequence);input.after(list);
   }
   list.innerHTML=(opts.entity_catalog?.[kind]||[]).map(v=>`<option value="${E(v)}"></option>`).join('');
   input.setAttribute('list',list.id);
  }catch{}
 });
 root.document?.addEventListener('change',async event=>{
  const input=event.target;if(!input.matches?.(typedField)||!input.value.trim()||typeof API==='undefined')return;
  const value=input.value,select=inputType(input),kind=kindOf(input,select);
  if(kind==='inspecteur')return;
  try{
   const entity=await API.call('/api/reference/entity?kind='+encodeURIComponent(kind)+'&name='+encodeURIComponent(value));
   if(!input.isConnected||input.value!==value||kind!==kindOf(input,select))return;
   if(select&&Array.from(select.options).some(o=>o.value===entity.kind))select.value=entity.kind;
   else if(!input.matches('[data-inspector-service]')&&kind!==entity.kind)return;
   input.value=entity.name;
   input.dispatchEvent(new Event('input',{bubbles:true}));
  }catch{}
 });
 const api={familyAffiliation,affiliationFields,normalize,names,allNames,hydrateLegacy,dossierRoster,administrationHtml,rosterHtml,suggestions,optionsHTML,reviewedValue,plausible,editorHTML,bindEditor,editorValues,stageEditorHTML,bindStageEditor,stageEditorValues,stageParticipantsHTML,stageFactsHTML,historyEditorHTML,historyEditorValues};root.SIEGateParticipants=api;
 if(typeof module==='object'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
