const {test}=require('node:test');
const assert=require('node:assert/strict');
const r=require('../frontend/js/workspace_research.js');
test('document lessons lead results, escape summaries, and preserve exact source and distinct document positions',()=>{
 const html=r.resultsHtml({scope:{value:'Paris'},learning:{coverage:{reviewed_documents:8,substantive_documents:2,lessons:2,skipped_generic_documents:6},topics:[{title:'Originalité <logiciel>',family_count:1,entries:[{kind:'response',summary:'Arguments <société>',lesson:'Préparer <preuves>',quote:'Citation <exacte>',document_id:'a/b',page:7,filename:'réponse.pdf',company:'Acme',years:[2023],inspector:'Martin',validation:'lecture_documentaire_assistant'},{kind:'decision',summary:'Rejet motivé',lesson:'Documenter la création',document_id:9,page:4}]}]}});
 assert.ok(html.indexOf('Ce que les pièces nous apprennent')<html.indexOf('Questions et demandes documentées'));
 for(const text of ['Originalité &lt;logiciel&gt;','Arguments &lt;société&gt;','Préparer &lt;preuves&gt;','Citation &lt;exacte&gt;','Arguments de la société','Décision administrative','Lecture des pièces','À préparer','Acme · 2023 · Martin'])assert.ok(html.includes(text),text);
 assert.match(html,/\/api\/documents\/a%2Fb\/file#page=7/);
 assert.match(html,/<details[^>]*><summary>Citation exacte/);
 assert.doesNotMatch(html,/<preuves>|lecture_documentaire_assistant|Validation :|Validé/);
});
test('each theme shows two lessons first and folds remaining evidence without losing exact links',()=>{
 const entries=Array.from({length:5},(_,i)=>({kind:'response',summary:'Argument '+i,lesson:'Préparation '+i,document_id:40+i,page:i+1}));
 const html=r.resultsHtml({scope:{value:'Paris'},learning:{topics:[{title:'Originalité',entries},{title:'Nexus',entries:entries.slice(0,2)}]}});
 const folded=html.indexOf('<details class="wrMoreLessons"><summary>Autres pièces et arguments (3)</summary>');
 assert.ok(folded>0);
 assert.equal((html.slice(0,folded).match(/class="wrLesson"/g)||[]).length,2);
 assert.ok(html.indexOf('Argument 2')>folded);
 assert.equal((html.match(/class="wrMoreLessons"/g)||[]).length,1);
 assert.equal((html.match(/class="wrLesson"/g)||[]).length,7);
 for(let i=0;i<5;i++)assert.ok(html.includes(`/api/documents/${40+i}/file#page=${i+1}`));
});
test('judicial source qualities and judgment role label decisions of justice rather than administration',()=>{
 for(const metadata of [{source_quality:'jurisprudence_case'},{source_quality:'decision_judiciaire'},{document_role:'jugement'}]){
  const html=r.resultsHtml({scope:{value:'Macompta'},learning:{topics:[{title:'Originalité',entries:[{kind:'decision',summary:'Jugement Macompta',...metadata}]}]}});
  const card=html.match(/<article class="wrLesson">([\s\S]*?)<\/article>/)[1];
  assert.match(card,/Décision de justice/);assert.doesNotMatch(card,/administration|administrative/);
 }
});
test('contentieux procedure has a readable label in scope and documentary lessons',()=>{
 assert.equal(r.display('CONTENTIEUX'),'Contentieux');
 const html=r.resultsHtml({scope:{value:'Paris',procedure:'CONTENTIEUX'},learning:{topics:[{title:'Originalité',entries:[{kind:'decision',procedure:'CONTENTIEUX'}]}]}});
 assert.doesNotMatch(html,/CONTENTIEUX/);assert.match(html,/Contentieux/);
});
test('generic control requests remain in a collapsed section outside substantive question count',()=>{
 const html=r.resultsHtml({scope:{value:'Paris'},questions:[],general_questions:[{passage:'Remettre le FEC',document_id:3,page:2}]});
 assert.match(html,/<details class="wrFormalities"><summary>Formalités de contrôle \(1\)<\/summary>/);
 assert.match(html,/Questions et demandes documentées <span>0<\/span>/);
 assert.match(html,/Remettre le FEC/);
 assert.ok(html.indexOf('Remettre le FEC')>html.indexOf('Formalités de contrôle'));
});
test('no documented closures produces no zero denominator or false small-sample warning',()=>{
 const html=r.resultsHtml({scope:{axis:'sie',value:'Paris'},success:{actor:{closed:0,favorable:0,small_sample:true,document_positions:{unfavorable:2,objections:3,responses:4,requests:1,documents:8}},similar:{closed:0,small_sample:true}}});
 assert.match(html,/Aucune clôture exploitable/);
 assert.doesNotMatch(html,/0 \/ 0|Petit effectif|Non calculable/);
 assert.match(html,/2 décisions défavorables documentées · 3 objections · 4 réponses contribuable/);
 assert.match(html,/<details class="wrHistory"><summary>Historique de réussite et méthode<\/summary>/);
});
test('supporting excerpts and methods stay collapsed with assistant reading labelled explicitly',()=>{
 const html=r.resultsHtml({scope:{value:'Paris'},questions:[{passage:'Preuve source',validation:'lecture_documentaire_assistant'}],method_note:'Méthode générale'});
 assert.match(html,/<details class="wrQuestions"><summary>Questions et demandes documentées/);
 assert.doesNotMatch(html,/Validation : lecture_documentaire_assistant/);
 const history=html.slice(html.indexOf('<details class="wrHistory">'),html.indexOf('<details class="wrDossiers"'));
 assert.ok(history.includes('Méthode générale'));
});
test('research is visible from both workspace panels and portfolio search includes control direction',()=>{
 const d=require('../frontend/js/workspace_dashboard.js');
 for(const panel of ['start','portfolio'])assert.equal((d.homeHtml({panel}).match(/data-workspace-research-host/g)||[]).length,1);
 assert.deepEqual(d.selectFamilies([{family_id:'f',company:'Exemple',control_direction:'Direction nationale',city:'Lyon'}],{query:'direction nationale lyon'}).map(f=>f.family_id),['f']);
});
test('query encodes only supported scope and does not broaden an empty value',()=>{
 const q=new URLSearchParams(r.query({axis:'inspector',value:'Élan & Co',year:'2024',procedure:'CF',naf_code:'62.01Z',secret:'x'}));
 assert.equal(q.get('value'),'Élan & Co');assert.equal(q.get('axis'),'inspector');assert.equal(q.has('secret'),false);
 assert.equal(new URLSearchParams(r.query({axis:'bad',value:''})).get('axis'),'all');
 for(const axis of ['city','tribunal','consultant','group','outcome'])assert.equal(new URLSearchParams(r.query({axis,value:'test'})).get('axis'),axis);
});
test('cohort flags small samples and distinguishes documented closures',()=>{
 assert.match(r.cohortHtml({small_sample:true,closed:2,documented_closed:1,rate:50},'Cohorte'),/Petit effectif/);
 assert.match(r.cohortHtml({closed:2,documented_closed:1,rate:50},'Cohorte'),/Clôtures documentées : 1/);
});
test('question types expose counts and escape their labels',()=>{
 const html=r.resultsHtml({scope:{value:'Paris'},question_types:[{theme:'<Contrats>',families:2,questions:3}]});
 assert.match(html,/Types de questions rencontrés/);assert.match(html,/&lt;Contrats&gt;/);assert.match(html,/2 dossier\(s\) · 3 demande\(s\)/);
});
test('success cohorts stay separate and show no percentage without closed cases',()=>{
 const html=r.resultsHtml({scope:{axis:'sie',value:'Paris',family_count:2,document_count:3},success:{actor:{closed:0,rate:100,total:2},similar:{closed:2,rate:50,total:4,favorable:1,partial:1}},questions:[],families:[]});
 assert.match(html,/Même acteur/);assert.match(html,/Questions et procédures comparables/);assert.doesNotMatch(html,/100\s*%/);assert.match(html,/50\s*%/);assert.match(html,/ne s’additionnent pas/);
});
test('empty query never exposes broad data and question excerpts link exact evidence',()=>{
 assert.doesNotMatch(r.resultsHtml({scope:{value:''},questions:[{passage:'HIDDEN'}]}),/HIDDEN/);
 const html=r.resultsHtml({scope:{value:'SIE'},questions:[{document_id:'a/b',page:4,passage:'<script>x</script>',filename:'source.pdf',attribution:'context',validation:'draft'}]});
 assert.match(html,/\/api\/documents\/a%2Fb\/file#page=4/);assert.match(html,/&lt;script&gt;/);assert.match(html,/Contexte du dossier/);assert.match(html,/Brouillon/);
});
test('scope and family stakes use readable euros without summing cohorts',()=>{
 assert.equal(r.money(null),'Non renseigné');assert.match(r.money(1234567.89),/1\s234\s568\s€/);assert.match(r.money(0),/0\s€/);
 const html=r.resultsHtml({scope:{axis:'question',value:'IP_BOX',procedure:'CF',finance:{tracked:1234,active:0,secured:500,adverse:null}},families:[{family_id:'FAM-123',company:'Acme',finance_tracked:456,finance_secured:123}]});
 assert.match(html,/Enjeux du périmètre/);assert.match(html,/1\s234\s€/);assert.match(html,/456\s€/);assert.match(html,/Périmètre recherché/);assert.match(html,/Contrôle fiscal/);assert.match(html,/IP BOX/);assert.doesNotMatch(html,/>IP_BOX</);
});
test('cohort links name companies and never use technical IDs as link labels',()=>{
 const html=r.cohortHtml({family_ids:['FAM-123','FAM-456'],family_names:{'FAM-123':'Élan <SA>'}},'Cohorte');
 assert.match(html,/>Élan &lt;SA&gt;<\/button>/);assert.match(html,/>Dossier<\/button>/);assert.doesNotMatch(html,/>FAM-/);
});
test('latest request wins, including invalidation on input or navigation',async()=>{
 const pending=[],shown=[];const c=r.latestRequest(()=>new Promise(resolve=>pending.push(resolve)),x=>shown.push(x));
 const a=c.run('old'),b=c.run('new');pending[1]('new');await b;pending[0]('old');await a;assert.deepEqual(shown,['new']);
 const d=c.run('away');c.invalidate();pending[2]('late');await d;assert.deepEqual(shown,['new']);
});
test('failed current requests report an error while obsolete failures stay silent',async()=>{
 const pending=[],errors=[];const c=r.latestRequest(()=>new Promise((resolve,reject)=>pending.push(reject)),()=>{},e=>errors.push(e.message));
 const a=c.run('old'),b=c.run('new');pending[0](Error('old'));pending[1](Error('new'));await Promise.all([a,b]);assert.deepEqual(errors,['new']);
});
test('mounted panel preserves draft DOM across parent renders and ignores replies after leaving',async()=>{
 const vm=require('node:vm'),fs=require('node:fs');const calls=[];
 class Element{
  constructor(){this.parts=new Map();this.handlers={};this.innerHTML='';this.textContent='';this.isConnected=true}
  querySelector(key){if(!this.parts.has(key))this.parts.set(key,new Element());return this.parts.get(key)}
  addEventListener(name,fn){this.handlers[name]=fn}setAttribute(){}removeAttribute(){}
  replaceChildren(el){this.child=el}contains(el){return this.child===el}
 }
 let host=new Element();const root={document:{querySelector:key=>key==='[data-workspace-pane="research"]:not([hidden]) [data-workspace-research-host]'?host:new Element(),createElement:()=>new Element()},API:{profile:()=>({id:'consultant'}),call:url=>new Promise(resolve=>calls.push({url,resolve}))},MutationObserver:class{observe(){}},addEventListener(){}};
 vm.runInNewContext(fs.readFileSync(require.resolve('../frontend/js/workspace_research.js'),'utf8'),{window:root,URLSearchParams,Intl,setTimeout,clearTimeout});
 const panel=host.child;calls[0].resolve({scope:{value:''},options:[]});await new Promise(resolve=>setImmediate(resolve));
 panel.handlers.input({target:{name:'value',value:'Inspecteur Martin'}});panel.querySelector('form').handlers.submit({preventDefault(){}});
 assert.match(calls[1].url,/Inspecteur\+Martin/);
 host=new Element();root.WorkspaceResearch.mount();assert.equal(host.child,panel);assert.match(calls[2].url,/Inspecteur\+Martin/);
 calls[1].resolve({scope:{value:'OBSOLETE'}});await new Promise(resolve=>setImmediate(resolve));assert.doesNotMatch(panel.querySelector('.wrResults').innerHTML,/OBSOLETE/);
 host=null;root.WorkspaceResearch.mount();calls[2].resolve({scope:{value:'LEFT'}});await new Promise(resolve=>setImmediate(resolve));assert.doesNotMatch(panel.querySelector('.wrResults').innerHTML,/LEFT/);
 host=new Element();root.WorkspaceResearch.mount();calls[3].resolve({scope:{value:'Inspecteur Martin'},families:[]});await new Promise(resolve=>setImmediate(resolve));
 assert.equal(root.WorkspaceResearch.search({axis:'direction',value:'DIRCOFI Est',year:'2021',procedure:'CF',naf_code:''}),true);
 const args=new URL(calls[4].url,'http://local').searchParams;assert.equal(args.get('axis'),'direction');assert.equal(args.get('value'),'DIRCOFI Est');assert.equal(args.get('year'),'2021');
 calls[4].resolve({scope:{value:'DIRCOFI Est'},families:[{family_id:'F-EST',company:'Est'}]});await new Promise(resolve=>setImmediate(resolve));
 const scope=JSON.parse(JSON.stringify(root.WorkspaceResearch.selection()));assert.equal(scope.filters.control_direction,'DIRCOFI Est');assert.deepEqual(scope.family_ids,['F-EST']);
});
