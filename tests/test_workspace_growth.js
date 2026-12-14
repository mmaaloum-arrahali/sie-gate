const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const load=name=>fs.existsSync(__dirname+'/../frontend/js/'+name+'.js')?require('../frontend/js/'+name+'.js'):{};
test('theme preference is explicit, persistent and survives unavailable browser storage',()=>{
 const t=load('workspace_theme');assert.equal(typeof t.initialTheme,'function');
 assert.equal(t.initialTheme({getItem:()=> 'dark'}),'dark');assert.equal(t.initialTheme({getItem:()=> 'bad'}),'light');
 assert.equal(t.initialTheme({getItem:()=>{throw Error('blocked')}}),'light');assert.equal(t.nextTheme('dark'),'light');
 assert.equal(t.isLightSurface('rgb(255, 255, 255)'),true);assert.equal(t.isLightSurface('rgb(25, 39, 58)'),false);assert.equal(t.isLightSurface('rgba(255, 255, 255, 0)'),false);
});
test('consultant responsibility inherits dossier then procedure, with a distinct milestone override',()=>{
 const a=load('consultant_assignments');assert.equal(typeof a.effective,'function');
 const list=[{scope_type:'family',scope_key:'',consultant_name:'Alice'},{scope_type:'process',scope_key:'CF1',consultant_name:'Bob'},{scope_type:'event',scope_key:'1',consultant_name:'Claire'}];
 assert.equal(a.effective(list,{process:'CF1',event:1}).consultant_name,'Claire');
 assert.equal(a.effective(list,{process:'CF1',event:2}).consultant_name,'Bob');assert.equal(a.effective(list,{}).consultant_name,'Alice');
});
test('research scope never broadens an empty selection and preserves process document restrictions',()=>{
 const r=load('document_research');assert.equal(typeof r.searchParams,'function');
 let p=r.searchParams('nexus',{family_ids:[],years:[]});assert.equal(p.get('scope'),'selection');
 p=r.searchParams('nexus',{family_id:'A',process_key:'RPC1',documents:[],years:['2023']});assert.equal(p.get('documents_scope'),'selection');assert.equal(p.get('fiscal_year'),'2023');
 assert.equal(r.searchParams('nexus',{family_id:'A'},{all:true}).get('scope'),'portfolio');
 assert.ok(r.workflowHtml({loading:true}).includes('disabled'));
});
test('local learning offers only explicit places, without deriving a city from a SIE name',()=>{
 const l=load('local_learning');assert.equal(typeof l.scopes,'function');
 assert.deepEqual(l.scopes({region:'Bretagne',sie:'SIE Rennes'}).map(s=>s.type),['region','sie']);
 assert.deepEqual(l.scopes({region:'Bretagne',city:'Rennes',sie:'SIE Rennes'}).map(s=>s.type),['region','city','sie']);
});
test('the rescrit lane directly names its dossiers even when no milestone is observed',()=>{
 const atlas=load('process_atlas');const html=atlas.render({scope_count:1,lanes:[{type:'RESCRIT',label:'Rescrit',count:1,family_ids:['TF'],observed_count:0,unobserved_count:1,stages:[]}]},'RESCRIT',[{family_id:'TF',company:'TF1',years:[]}]);
 assert.ok(html.includes('TF1'));assert.ok(html.includes('data-atlas-family="TF"'));assert.ok(html.includes('0 / 1'));
});
