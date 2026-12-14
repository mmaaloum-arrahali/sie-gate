const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
function app(){
 const elements=new Map(),shown=[];
 const element=key=>{if(!elements.has(key))elements.set(key,{value:'',classList:{add(){},remove(){},toggle(){}},addEventListener(){}});return elements.get(key)};
 const dossier={id:'IP',company_display:'Client',finance:{years:[{fiscal_year:'2023',dominant_motif:'Justificatifs / traçabilité'}]},motif_navigation:{'Justificatifs / traçabilité':{axes:['À qualifier'],families:['À qualifier']}}};
 const context={console,Intl,Map,Set,Promise,setTimeout,clearTimeout,setInterval,encodeURIComponent,
  document:{querySelector:element,querySelectorAll:()=>[],addEventListener(){}},addEventListener(){},
  API:{profile:()=>({role:'consultant'}),call:url=>url==='/api/session'?new Promise(()=>{}):Promise.resolve(dossier)}};
 context.window=context;vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../frontend/js/app.js'),'utf8'),context);
 context.modal=html=>shown.push(html);return {context,shown};
}
test('dossier grouping uses shared server projection and preserves original edit IDs and categories',()=>{
 const h=app(),html=h.context.motifsGroupedHtml([
  {id:1,category:'R&D éligible',fact:'Fait source 1',navigation:{families:['Technique'],group:'R&D et lien dépenses-actif'}},
  {id:2,category:'Nexus / lien dépenses-actif',fact:'Fait source 2',navigation:{families:['Technique'],group:'R&D et lien dépenses-actif'}},
  {id:3,category:'Justificatifs / traçabilité',fact:'Fait source 3',navigation:{families:['Financier'],group:'Justificatifs — revenus et contrats de concession'}},
 ],'IP');
 assert.match(html,/Justificatifs — revenus et contrats de concession/);assert.match(html,/R&amp;D et lien dépenses-actif/);
 assert.match(html,/Nexus \/ lien dépenses-actif/);for(const id of [1,2,3])assert.match(html,new RegExp('data-action="edit-motif" data-id="'+id+'"'));
 assert.equal((html.match(/class="dossierMotifGroup"/g)||[]).length,2);
});
test('financial editor does not present an unspecified document gap as a procedural risk',async()=>{
 const h=app();await h.context.qualifyFinanceRisk('IP','2023');
 assert.match(h.shown[0],/id="qrAxis" readonly value="À qualifier"/);
});
test('matrix source drilldown displays the factual object and preserves its exact correction target',async()=>{
 const listeners=[],shown=[],container={querySelector(){return null},append(){}},extensions={};
 const context={console,URLSearchParams,state:{view:'learning'},esc:value=>String(value).replaceAll('<','&lt;').replaceAll('>','&gt;'),modal:html=>shown.push(html),
  document:{querySelector:selector=>selector==='#content'?container:null,createElement:()=>({innerHTML:''}),addEventListener:(type,fn)=>{if(type==='click')listeners.push(fn)}},
  API:{call:async()=>({cells:[{region:'R1',axis:'Technique',documented_count:1,total:1,tracking_only:[],documented:[{family_id:'IP',company:'Client',year:'2023',device:'IP BOX',source:'Pièce validée',motifs:[{id:44,category:'Justificatifs / traçabilité',submotive:'Personnel',fact:'Fact <source> à examiner.',pages:'4',display_label:'Justificatifs — personnel et travaux de R&D',document_ids:[81]}]}]}]})},
  IPBox:{extend:(name,fn)=>{extensions[name]=fn}}};context.window=context;
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/sie_gate_refonte.js'),'utf8'),context);
 await extensions.renderLearning(async()=>{});
 const button={dataset:{sgAction:'matrix-cell',sgRegion:'R1',sgAxis:'Technique',sgKind:'document'}};
 for(const handler of listeners)handler({target:{closest:selector=>selector==='[data-sg-action]'?button:null},preventDefault(){},stopImmediatePropagation(){}});
 assert.match(shown[0],/Fact &lt;source&gt; à examiner/);assert.match(shown[0],/Justificatifs — personnel et travaux de R&D/);
 assert.match(shown[0],/data-action="edit-motif" data-id="44" data-family="IP"/);assert.match(shown[0],/data-action="view-document" data-id="81"/);
});
