const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');

function editor(){
 const elements=new Map(),shown=[],saved=[];
 const element=selector=>{if(!elements.has(selector))elements.set(selector,{value:'',classList:{add(){},remove(){},toggle(){}},addEventListener(){}});return elements.get(selector)};
 const source={id:101,case_id:'SOURCE1',category:'Thème source particulier',submotive:'Lien direct',importance:'Principal',fact:'Fait source',pages:'4',human_status:'confirmed',rejection_axis:'Technique',rejection_classification:{axis:'Technique',basis:'manual'}};
 const context={console,Intl,Map,Set,Promise,setTimeout,clearTimeout,setInterval,encodeURIComponent,
  document:{querySelector:element,querySelectorAll:()=>[],addEventListener(){}},addEventListener(){},
  API:{profile:()=>({role:'consultant'}),call:url=>url==='/api/session'?new Promise(()=>{}):Promise.resolve({motifs:[{...source,id:102}],raw_motifs:[source]}),json:async(method,url,payload)=>saved.push({method,url,payload})}};
 context.window=context;vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../frontend/js/app.js'),'utf8'),context);
 context.modal=html=>shown.push(html);context.ensureOptions=async()=>({themes:['Nexus','R&D éligible']});context.openFamily=async()=>{};context.toast=()=>{};
 return {context,shown,saved,element,source};
}

test('canonical editor exposes one manual rejection axis and retains an unfamiliar source category',async()=>{
 const h=editor();await h.context.editMotif(101,'IP');
 const html=h.shown[0];
 assert.match(html,/<select id="moAxis">/);
 assert.match(html,/<option value="Technique" selected>Technique<\/option>/);
 assert.match(html,/<option value="Financier"[^>]*>Financier<\/option>/);
 assert.match(html,/<option value="Procédural"[^>]*>Procédural<\/option>/);
 assert.match(html,/<option value=""[^>]*>Automatique/);
 assert.match(html,/<option[^>]*selected[^>]*>Thème source particulier<\/option>/);
});

test('saving a classification or restoring automatic uses the exact hidden source observation',async()=>{
 const h=editor();await h.context.editMotif(101,'IP');
 for(const [field,value] of Object.entries({moCat:h.source.category,moSub:h.source.submotive,moImp:'Principal',moFact:h.source.fact,moPages:'4',moNote:'Relecture',moStatus:'confirmed',moAxis:'Procédural'}))h.element('#'+field).value=value;
 await h.element('#saveMotif').onclick();
 assert.equal(h.saved[0].url,'/api/motifs/101/update');
 assert.equal(h.saved[0].payload.rejection_axis,'Procédural');
 assert.equal(h.saved[0].payload.category,'Thème source particulier');
 assert.equal(h.saved[0].payload.fact,'Fait source');
 h.element('#moAxis').value='';await h.element('#saveMotif').onclick();
 assert.equal(h.saved[1].payload.rejection_axis,'');
});
