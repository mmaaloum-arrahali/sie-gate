const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const file=__dirname+'/../frontend/js/guided_exploration.js',path=fs.existsSync(file)?require(file):{};
const context={region:'Grand Est',city:'Nancy',sie:'SIE Nancy',sector:'NAFRev2:62',activity:'NAFRev2:62.01Z'};
test('a territory entry applies only geography until the consultant explicitly crosses with activity',()=>{
 assert.equal(typeof path.project,'function');
 const c=path.project(context,{entry:'territory',cross:false});
 assert.equal(c.region,'Grand Est');assert.equal(c.city,'Nancy');assert.equal(c.sie,'SIE Nancy');assert.equal(c.sector,'');assert.equal(c.activity,'');
 assert.equal(context.activity,'NAFRev2:62.01Z');
 assert.deepEqual(path.project(context,{entry:'territory',cross:true}),context);
});
test('a sector entry searches across territories until an explicit geographic refinement',()=>{
 const c=path.project(context,{entry:'sector',cross:false});
 assert.equal(c.region,'');assert.equal(c.city,'');assert.equal(c.sie,'');assert.equal(c.sector,'NAFRev2:62');assert.equal(c.activity,'NAFRev2:62.01Z');
 assert.deepEqual(path.project(context,{entry:'sector',cross:true}),context);
});
test('an incomplete entry never becomes a global comparable search',()=>{
 assert.equal(path.ready({}, {entry:''}),false);
 assert.equal(path.ready({region:'Grand Est'}, {entry:'sector'}),false);
 assert.equal(path.ready({sector:'NAFRev2:62'}, {entry:'territory'}),false);
 assert.equal(path.ready(context,{entry:'sector'}),true);
 assert.equal(path.ready(context,{entry:'territory'}),true);
 assert.equal(path.ready({region:'À qualifier'},{entry:'territory'}),false);
});
test('an existing dossier preserves its supplied context while a blank entry asks how to begin',()=>{
 assert.deepEqual(path.initial({}),{entry:'',cross:false});
 assert.deepEqual(path.initial({sector:'NAFRev2:62'}),{entry:'sector',cross:false});
 assert.deepEqual(path.initial(context),{entry:'territory',cross:true});
});
test('both missions show two entry choices and their own continuation without a new tracking module',()=>{
 for(const view of ['learning','control']){
  const h=path.header({entry:'sector',cross:false},view);
  assert.match(h,/data-exploration-entry="territory"/);assert.match(h,/data-exploration-entry="sector"/);
  assert.match(h,/Par territoire/);assert.match(h,/Par secteur/);assert.match(h,/aria-pressed="true"/);
  assert.match(h,/Choisir le dossier/);
 }
});
