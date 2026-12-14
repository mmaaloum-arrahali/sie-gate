const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const deferred=()=>{let resolve;const promise=new Promise(done=>{resolve=done});return {promise,resolve}};
const payload=(tag='Current')=>({summary:{},region_profiles:[{region:tag,families:1,themes:['Nexus']}],sie_profiles:[],actor_profiles:[{actor:tag,role:'inspecteur_documenté',families:1,themes:['Nexus']}],insights:[{theme:'Nexus',support_families:1,evidence:[{motive_id:17,family_id:'FAM_17',company:tag,procedure:'CF',fiscal_years:['2023'],fact:tag+' observation',documents:[{id:7,filename:'Decision.pdf'}]}]}],manager_validated_cards:[],learning_candidates:[]});

function harness(responses,mutationResponses=[]){
 const listeners=new Map(),windowListeners=new Map(),calls=[],renders=[],writes=[],modals=[],reviews=[],toasts=[],elements=new Map();
 const decode=value=>String(value).replace(/&(amp|lt|gt|quot|#39);/g,(_,entity)=>({amp:'&',lt:'<',gt:'>',quot:'"','#39':"'"}[entity]));
 const content={html:'',querySelector:()=>null,set innerHTML(value){this.html=value;renders.push(value)},get innerHTML(){return this.html}};
 const context={console,URLSearchParams,state:{view:'learning',globalFilters:{}},esc:value=>String(value).replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch])),renderLearning(){},toast(message){toasts.push(message)},
  modal(html){modals.push(html);elements.clear();for(const match of html.matchAll(/<textarea id="([^"]+)">([\s\S]*?)<\/textarea>/g))elements.set('#'+match[1],{value:decode(match[2])});if(html.includes('id="ihSaveRevision"'))elements.set('#ihSaveRevision',{disabled:false})},
  openLearningReview(id){reviews.push(id)},
  document:{querySelector:selector=>selector==='#content'?content:elements.get(selector)||null,addEventListener(type,fn){if(!listeners.has(type))listeners.set(type,[]);listeners.get(type).push(fn)}},
  addEventListener(type,fn){if(!windowListeners.has(type))windowListeners.set(type,[]);windowListeners.get(type).push(fn)},
  API:{call(url){calls.push(url);assert.ok(responses.length,'unexpected API call: '+url);const result=responses.shift();return result?.promise||Promise.resolve(result)},
   json(method,url,data){writes.push({method,url,data});assert.ok(mutationResponses.length,'unexpected mutation: '+url);const result=mutationResponses.shift();return result instanceof Error?Promise.reject(result):result?.promise||Promise.resolve(result)}},
  IPBox:{extend(name,impl){context[name]=impl}}
 };context.window=context;
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/learning_hub.js'),'utf8'),context);
 const click=(action,value='')=>{const button={dataset:{ihAction:action,ihValue:value}};for(const fn of listeners.get('click')||[])fn({target:{closest:selector=>selector==='[data-ih-action]'?button:null},preventDefault(){},stopPropagation(){}})};
 const invalidate=()=>{for(const fn of windowListeners.get('ipbox:data-change')||[])fn({detail:{path:'/api/motifs/17/update'}})};
 const flush=async()=>{for(let n=0;n<4;n++)await new Promise(resolve=>setImmediate(resolve))};
 return {context,calls,renders,content,click,invalidate,flush,writes,modals,reviews,toasts,elements};
}

test('learning evidence exposes correction of its actual motif and opens the matching family analysis',async()=>{
 const h=harness([payload()]);await h.context.renderLearning();h.click('mode','motifs');
 assert.match(h.content.html,/data-action="edit-motif" data-id="17" data-family="FAM_17"/);
 assert.match(h.content.html,/data-action="open-family-tab" data-id="FAM_17" data-tab="analysis"/);
 assert.match(h.content.html,/\/api\/documents\/7\/file/);
});

test('data changes discard an in-flight profile result before it can render',async()=>{
 const pending=deferred(),h=harness([pending]);const loading=h.context.renderLearning();h.invalidate();pending.resolve(payload('Superseded'));await loading;
 assert.doesNotMatch(h.content.html,/Superseded/);
 assert.match(h.content.html,/role="status"/);
});

test('choosing a learning mode after a correction reloads profiles instead of rendering empty data',async()=>{
 const h=harness([payload('Old'),payload('Corrected')]);await h.context.renderLearning();h.invalidate();const before=h.renders.length;h.click('mode','motifs');
 assert.match(h.renders[before],/role="status"/);
 await h.flush();assert.equal(h.calls.length,2);assert.match(h.content.html,/Corrected observation/);assert.doesNotMatch(h.content.html,/Old observation/);
});

test('a result invalidated while pending cannot repopulate the cache used by the next mode',async()=>{
 const pending=deferred(),h=harness([pending,payload('Fresh')]);const loading=h.context.renderLearning();h.invalidate();pending.resolve(payload('Superseded'));await loading;
 h.click('mode','inspectors');await h.flush();
 assert.equal(h.calls.length,2,'the next mode must reload after the invalidated response');assert.match(h.content.html,/Fresh/);assert.doesNotMatch(h.content.html,/Superseded/);
});

const approvedCard=()=>({id:193,validated:1,scope_type:'region',scope_value:'Pays de la Loire',
 title:'Dépenses CIR et Nexus',theme:'R&D éligible',submotive:'Antériorité CIR',
 observation:'Observation approuvée <à relire>',recommendation:'Vérifier les pièces & dépenses',
 source_case_ids:'ONAYA_2024, ANG_2025',source_family_ids:'FAM_ONAYA,FAM_ANG'});

test('approved card revision opens its prefilled modal and requires observation plus reason',async()=>{
 const card=approvedCard(),data=payload();data.manager_validated_cards=[card];
 const h=harness([data]);await h.context.renderLearning();
 assert.match(h.content.html,/data-ih-action="revise-card" data-ih-value="193"/);
 h.click('revise-card','193');assert.equal(h.modals.length,1);
 assert.match(h.modals[0],/Observation approuvée &lt;à relire&gt;/);
 assert.equal(h.elements.get('#ihRevisionObservation').value,card.observation);
 assert.equal(h.elements.get('#ihRevisionRecommendation').value,card.recommendation);
 assert.equal(h.elements.get('#ihRevisionReason').value,'');
 const save=h.elements.get('#ihSaveRevision');
 h.elements.get('#ihRevisionObservation').value='   ';h.elements.get('#ihRevisionReason').value='Justification';await save.onclick();
 assert.equal(h.writes.length,0);assert.equal(save.disabled,false);
 h.elements.get('#ihRevisionObservation').value='Observation corrigée';h.elements.get('#ihRevisionReason').value='   ';await save.onclick();
 assert.equal(h.writes.length,0);assert.equal(h.reviews.length,0);
 assert.equal(h.toasts.length,2);assert.ok(h.toasts.every(message=>/observation.*justification/i.test(message)));
});

test('card correction proposes a human revision with exact provenance and opens draft review only',async()=>{
 const card=approvedCard(),original=JSON.stringify(card),data=payload();data.manager_validated_cards=[card];
 const h=harness([data],[{id:901,status:'candidate'}]);await h.context.renderLearning();h.click('revise-card','193');
 h.elements.get('#ihRevisionObservation').value='  Correction documentaire humaine  ';
 h.elements.get('#ihRevisionRecommendation').value='  Demander les justificatifs détaillés  ';
 h.elements.get('#ihRevisionReason').value='  Nouvelle pièce contradictoire, limitée à ce dossier.  ';
 await h.elements.get('#ihSaveRevision').onclick();
 assert.equal(h.writes.length,1);const write=h.writes[0];assert.equal(write.method,'POST');assert.equal(write.url,'/api/learning/propose');
 assert.equal(write.data.scope_type,card.scope_type);assert.equal(write.data.scope_value,card.scope_value);
 assert.equal(write.data.theme,card.theme);assert.equal(write.data.submotive,card.submotive);
 assert.equal(write.data.support_case_ids,card.source_case_ids,'the source IDs and their exact text remain attached to the revision');
 assert.equal(write.data.support_family_ids,card.source_family_ids,'the draft retains its source dossier links for review and family workspaces');
 assert.equal(write.data.candidate_type,'human_revision');assert.equal(write.data.statement,'Correction documentaire humaine');
 assert.equal(write.data.action,'Demander les justificatifs détaillés');assert.equal(write.data.why_it_matters,'Nouvelle pièce contradictoire, limitée à ce dossier.');
 assert.match(write.data.review_note,/#193\./);assert.ok(write.data.review_note.includes(write.data.why_it_matters));
 assert.deepEqual(h.reviews,[901]);assert.equal(JSON.stringify(card),original,'the approved card remains unchanged');
 assert.ok(h.writes.every(x=>!/(?:approve|cards?\/193\/update)/.test(x.url)),'revision never approves or overwrites the published card');
});

test('older approved cards retain their title as theme when proposing a revision',async()=>{
 const card={id:194,title:'Lecture générale',observation:'Constat',recommendation:'Conseil',source_case_ids:'ANG_2025'},data=payload();data.manager_validated_cards=[card];
 const h=harness([data],[{id:902}]);await h.context.renderLearning();h.click('revise-card','194');
 h.elements.get('#ihRevisionReason').value='Préciser les limites';await h.elements.get('#ihSaveRevision').onclick();
 const draft=h.writes[0].data;assert.equal(draft.theme,card.title);assert.equal(draft.scope_type,'global');assert.equal(draft.scope_value,'');
 assert.equal(draft.submotive,'');assert.equal(draft.support_case_ids,'ANG_2025');assert.equal(draft.support_family_ids,'');assert.deepEqual(h.reviews,[902]);
});
