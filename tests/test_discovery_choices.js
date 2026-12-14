const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const file=__dirname+'/../frontend/js/discovery_choices.js',view=fs.existsSync(file)?require(file):{};
const cats=['NAFRev2','NAF2025'].map(version=>JSON.parse(fs.readFileSync(__dirname+'/../seed/naf_'+version+'.json','utf8')));

test('choice menus contain only distinct positive represented options with dossier counts',()=>{
 assert.equal(typeof view.menuModel,'function');
 const rows=view.menuModel([{value:'B',label:'Bretagne',count:3},{value:'A',label:'Grand Est',count:4},{value:'C',label:'Vide',count:0},{value:'B',label:'Bretagne',count:3}]);
 assert.deepEqual(rows.map(x=>[x.value,x.count]),[['A',4],['B',3]]);
 const html=view.optionsHTML(rows,'',{emptyLabel:'Choisir une région'});
 assert.match(html,/Grand Est · 4 dossiers/);assert.match(html,/Bretagne · 3 dossiers/);assert.doesNotMatch(html,/Vide/);
});

test('a manually chosen absent value is retained as a zero-result selection without populating other empty values',()=>{
 const rows=view.menuModel([{value:'A',label:'Grand Est',count:4}],'Autre région');
 assert.equal(rows.length,2);assert.equal(rows.find(x=>x.value==='Autre région').count,0);
 assert.match(view.optionsHTML(rows,'Autre région'),/value="Autre région" selected/);
 assert.match(view.optionsHTML(rows,'Autre région'),/0 dossier/);
});

test('unavailable counts never become zero counts and malformed entries are excluded',()=>{
 const rows=view.menuModel([{value:'bad',count:'NaN'},{value:'negative',count:-1},{value:'badfraction',count:1.2}], 'Nancy', {known:false});
 assert.equal(rows.length,1);assert.equal(rows[0].count,null);
 assert.doesNotMatch(view.optionsHTML(rows,'Nancy'),/0 dossier/);
});

test('the add-code catalogue finds official codes by code or activity with a bounded list',()=>{
 assert.equal(typeof view.catalogueMatches,'function');
 assert.equal(view.catalogueMatches(cats,'6201Z',{version:'NAFRev2'})[0].code,'62.01Z');
 assert.ok(view.catalogueMatches(cats,'programmation',{version:'NAFRev2'}).some(x=>x.code==='62.01Z'));
 assert.ok(view.catalogueMatches(cats,'',{version:'NAFRev2'}).length<=12);
 assert.deepEqual(view.catalogueMatches(cats,'00.00Z',{version:'NAFRev2'}),[]);
});

test('manual geography and official activities produce explicit draft changes without altering a saved dossier',()=>{
 assert.deepEqual(view.choicePatch('region','Bretagne'),{region:'Bretagne',city:'',sie:''});
 assert.deepEqual(view.choicePatch('city','Rennes'),{city:'Rennes',sie:''});
 assert.deepEqual(view.choicePatch('activity','NAFRev2:62.01Z'),{sector:'NAFRev2:62',activity:'NAFRev2:62.01Z'});
 assert.throws(()=>view.choicePatch('activity','unknown'));
});

test('facet responses must acknowledge the entire active perimeter including the excluded dossier',()=>{
 const filters={region:'Grand Est',city:'Nancy',procedure:'RPC',year:'2023',exclude:'A'};
 const response={procedure:'RPC',year:'2023',filters:{region:'Grand Est',city:'Nancy',exclude:'A'}};
 assert.equal(view.accepts(response,filters),true);
 assert.equal(view.accepts({...response,filters:{...response.filters,exclude:''}},filters),false);
 assert.equal(view.accepts({...response,year:'2022'},filters),false);
});

test('option labels are escaped and zero results are never described as a saved new NAF category',()=>{
 const html=view.optionsHTML(view.menuModel([{value:'<A>',label:'<script>',count:1}]),'');
 assert.doesNotMatch(html,/<script>/);assert.match(html,/&lt;script&gt;/);assert.match(html,/1 dossier/);
});

test('a late facet response cannot replace the counts for a newer territory',async()=>{
 const vm=require('node:vm'),pending=[],hint={innerHTML:''};let filters={region:'Grand Est',procedure:'RPC'};
 const node={isConnected:true,querySelector:selector=>selector==='[data-local-activity-status]'?hint:null,querySelectorAll:()=>[],addEventListener(){}};
 const context={URLSearchParams,document:{},API:{call(){return new Promise(resolve=>pending.push(resolve))}}};context.window=context;
 vm.runInNewContext(fs.readFileSync(file,'utf8'),context);
 const control=context.SIEGateDiscovery.attach({node,getContext:()=>({...filters,family_id:''}),getFilters:()=>filters,onChoose(){}});
 const first=control.refresh();filters={region:'Bretagne',procedure:'RPC'};const second=control.refresh();
 pending[1]({procedure:'RPC',year:'',filters:{region:'Bretagne'},facets:{},unclassified:{activity:2}});await second;
 pending[0]({procedure:'RPC',year:'',filters:{region:'Grand Est'},facets:{},unclassified:{activity:99}});await first;
 assert.match(hint.innerHTML,/2 dossiers/);assert.doesNotMatch(hint.innerHTML,/99/);
});

test('a human data update can refresh counts without changing the selected filters',async()=>{
 const vm=require('node:vm'),hint={innerHTML:''};let count=1,calls=0;
 const node={isConnected:true,querySelector:selector=>selector==='[data-local-activity-status]'?hint:null,querySelectorAll:()=>[],addEventListener(){}};
 const context={URLSearchParams,document:{},API:{async call(){calls++;return {procedure:'RPC',year:'',filters:{region:'Grand Est'},facets:{},unclassified:{activity:count}}}}};context.window=context;
 vm.runInNewContext(fs.readFileSync(file,'utf8'),context);
 const control=context.SIEGateDiscovery.attach({node,getContext:()=>({region:'Grand Est'}),getFilters:()=>({region:'Grand Est',procedure:'RPC'}),onChoose(){}});
 await control.refresh();count=2;await control.refresh();assert.equal(calls,1);
 await control.refresh({force:true});assert.equal(calls,2);assert.match(hint.innerHTML,/2 dossiers/);
});
