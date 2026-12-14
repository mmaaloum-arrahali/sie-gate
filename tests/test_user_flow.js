const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject};}
function app(){
 const pending=new Map(),drawn=[],errors=[];
 const controls=new Map(),element=key=>{if(!controls.has(key))controls.set(key,{classList:{add(){},remove(){},toggle(){}},addEventListener(){}});return controls.get(key);};
 const context={console,encodeURIComponent,Intl,Map,Set,Promise,setTimeout,clearTimeout,setInterval,
  document:{querySelector:element,querySelectorAll:()=>[],addEventListener(){}},addEventListener(){},
  API:{profile:()=>({role:'consultant'}),call(url){if(url==='/api/session')return new Promise(()=>{});const d=deferred();pending.set(url,d);return d.promise;}}
 };context.window=context;vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../frontend/js/app.js'),'utf8'),context);
 context.closeModal=()=>{};context.loading=()=>{};context.renderFamilyModal=(family,tab)=>drawn.push({id:family.id,tab});context.showFamilyLoadError=(id,tab,error)=>errors.push({id,error});
 vm.runInContext("state.view='cases'",context);
 return {context,pending,drawn,errors,setView:view=>vm.runInContext('state.view='+JSON.stringify(view),context)};
}
test('a slower dossier cannot replace the more recently selected dossier',async()=>{
 const h=app(),first=h.context.openFamily('A'),second=h.context.openFamily('B','documents');
 h.pending.get('/api/families/B/workspace').resolve({id:'B'});await second;
 h.pending.get('/api/families/A/workspace').resolve({id:'A'});await first;
 assert.deepEqual(h.drawn,[{id:'B',tab:'documents'}]);
});
test('returning to another screen while a dossier loads keeps that screen',async()=>{
 const h=app(),opening=h.context.openFamily('A');h.setView('bi');h.pending.get('/api/families/A/workspace').resolve({id:'A'});await opening;
 assert.equal(h.drawn.length,0);
});
test('an obsolete dossier error does not replace a newer selection',async()=>{
 const h=app(),first=h.context.openFamily('A'),second=h.context.openFamily('B');
 h.pending.get('/api/families/A/workspace').reject(new Error('old request'));await first;
 h.pending.get('/api/families/B/workspace').resolve({id:'B'});await second;
 assert.equal(h.errors.length,0);assert.equal(h.drawn[0].id,'B');
});
test('financial recommendations lead to decisions and procedural recommendations to the journey',()=>{
 const h=app();
 for(const [input,expected] of [['finance','decisions'],['process','case'],['quality','quality'],['documents','documents'],['missing','overview']])assert.equal(h.context.familyActionTab(input),expected);
});
test('all distinct rejection grounds remain visible even within the same category',()=>{
 const h=app(),motifs=Array.from({length:5},(_,i)=>({id:i+1,category:'Originalité',submotive:'Fondement distinct '+i,fiscal_years:'2022',human_status:'confirmed',importance:'Principal'}));
 const html=h.context.threadMotifHtml({motifs,source_records:[]},['2022']);
 for(let i=0;i<5;i++)assert.ok(html.includes('Fondement distinct '+i));
 assert.equal((html.match(/class="motifChip"/g)||[]).length,5);
});
test('next dossier follows the displayed BI perimeter instead of an older portfolio list',async()=>{
 const h=app();vm.runInContext("state.view='bi';state.caseOrder=['OLD'];state.biData={families:[{family_id:'A'},{family_id:'B'},{family_id:'A'}]}",h.context);
 const opening=h.context.openFamily('A');h.pending.get('/api/families/A/workspace').resolve({id:'A'});await opening;
 assert.equal(vm.runInContext("state.familyOrder.join(',')",h.context),'A,B');
 assert.equal(h.context.familyBackLabel(),'Retour au Cockpit');
});
test('return link names the actual home destination',()=>{
 const h=app();vm.runInContext("state.familyReturn={view:'home'}",h.context);
 assert.match(h.context.familyBackLabel(),/mon espace/);
});
test('neighbor dossier navigation preserves the active module and uses short readable labels',()=>{
 const listeners=[],extensions={},bars=[];
 const context={console,encodeURIComponent,esc:value=>String(value),state:{currentFamily:'A',familyOrder:['A','B'],worklist:[{family_id:'B',company:'A very long company name'}]},location:{hash:''},history:{},
  document:{addEventListener(type,fn,capture){if(type==='click')listeners.push({fn,capture})},querySelectorAll:()=>[],querySelector(selector){return selector==='.consultantTabPane.active'?{dataset:{pane:'decisions'}}:null},createElement(){const bar={setAttribute(){},innerHTML:''};bars.push(bar);return bar}},
  addEventListener(){},IPBox:{extend(name,fn){extensions[name]=fn}}
 };context.window=context;vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/flow.js'),'utf8'),context);
 extensions.renderFamilyModal(()=>{},{});
 assert.match(bars.find(bar=>bar.className==='caseFlow').innerHTML,/>Suivant →<\/button>/);
 assert.match(bars.find(bar=>bar.className==='caseFlow').innerHTML,/title="A very long company name"/);
 const button={dataset:{tab:'overview'}};
 for(const {fn,capture} of listeners)if(capture)fn({target:{closest:selector=>selector.startsWith('.caseFlow ')?button:null}});
 assert.equal(button.dataset.tab,'decisions');
});
test('leaving a pending initial dossier link keeps the newer screen and its address',async()=>{
 const pending=deferred(),extensions={},views=[],location={hash:'#/dossier/A/case'};
 const context={console,encodeURIComponent,decodeURIComponent,location,state:{view:'home'},
  history:{state:{ipbox:1},pushState(value,unused,hash){this.state=value;location.hash=hash},replaceState(value,unused,hash){this.state=value;location.hash=hash}},
  document:{addEventListener(){},querySelector(){return null}},addEventListener(){},IPBox:{extend(name,fn){extensions[name]=fn}}
 };context.window=context;vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/flow.js'),'utf8'),context);
 context.openFamily=(...args)=>extensions.openFamily(async()=>{context.state.view='family';await pending.promise},...args);
 const route=view=>extensions.route(async selected=>{context.state.view=selected;views.push(selected)},view);
 const opening=route('home');await route('bi');pending.resolve();await opening;
 assert.deepEqual(views,['bi']);assert.equal(context.state.view,'bi');assert.equal(location.hash,'#/bi');
});
