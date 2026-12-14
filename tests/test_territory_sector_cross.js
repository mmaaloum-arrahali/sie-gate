const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const file=__dirname+'/../frontend/js/territory_sector_cross.js';
const cross=fs.existsSync(file)?require(file):{};

const data={filters:{},families:[
 {family_id:'A&1',company:'Alpha <script>',region:'Nord'},
 {family_id:'B',company:'Beta',region:'Nord'},
 {family_id:'C',company:'Gamma',region:'Sud'},
 {family_id:'D',company:'Delta',region:'Sud'},
 {family_id:'U',company:'Sans activité',region:'Nord'},
 {family_id:'L',company:'Sans localisation',region:''}
],sector_bi:{summary:{families:6,classified:5,unclassified:1,sectors:2},sectors:[
 {key:'NAFRev2:58',version:'NAFRev2',code:'58',label:'Édition <logiciels>',family_ids:['A&1','B','C','L'],families:4,regions:[{region:'Nord',families:2,family_ids:['A&1','B']},{region:'Sud',families:1,family_ids:['C']},{region:'Non localisé',families:1,family_ids:['L']}]},
 {key:'NAFRev2:25',version:'NAFRev2',code:'25',label:'Fabrication',family_ids:['D'],families:1,regions:[{region:'Sud',families:1,family_ids:['D']}]}
],unclassified_family_ids:['U']},filter_options:{sectors:[{value:'NAFRev2:99',label:'Autre secteur'}]}};
const shapes={Nord:{p:'M100 50 L250 50 L250 200 L100 200 Z',x:175,y:125,l:'Nord'},Sud:{p:'M100 200 L250 200 L250 400 L100 400 Z',x:175,y:300,l:'Sud'}};

test('cross exploration exposes pure browser and Node renderers',()=>{
 assert.equal(typeof cross.model,'function');
 assert.equal(typeof cross.html,'function');
 assert.equal(typeof cross.selection,'function');
 const context={};vm.runInNewContext(fs.readFileSync(file,'utf8'),context);
 assert.equal(typeof context.SIEGateTerritorySectorCross.html,'function');
});

test('every cell contains the exact source dossier intersection',()=>{
 const m=cross.model(data),north=m.regions.find(r=>r.region==='Nord');
 assert.equal(m.families,6);assert.equal(north.families,3);
 assert.deepEqual(m.cells.find(c=>c.region==='Nord'&&c.sector==='NAFRev2:58').family_ids,['A&1','B']);
 assert.deepEqual(m.cells.find(c=>c.region==='Sud'&&c.sector==='NAFRev2:58').family_ids,['C']);
 assert.deepEqual(m.cells.find(c=>c.region==='Nord'&&c.sector==='NAFRev2:25').family_ids,[]);
 assert.deepEqual(m.cells.find(c=>c.region==='Nord'&&c.sector==='__unclassified__').family_ids,['U']);
 assert.deepEqual(m.cells.find(c=>c.region==='Non localisé'&&c.sector==='NAFRev2:58').family_ids,['L']);
});

test('map and sector alternatives remain visible and count the opposite selection',()=>{
 const current={...data,filters:{region:'Nord',sector:'NAFRev2:58'},families:data.families.slice(0,2)};
 const m=cross.model(current,{baseline:data});
 assert.deepEqual(m.family_ids,['A&1','B']);assert.equal(m.families,2);assert.equal(m.baseline_families,6);
 assert.equal(m.regions.find(r=>r.region==='Sud').families,1);
 assert.equal(m.sectors.find(s=>s.key==='NAFRev2:25').families,0);
 assert.equal(m.sectors.find(s=>s.key==='__unclassified__').families,1);
 assert.deepEqual(m.cells.find(c=>c.region==='Sud'&&c.sector==='NAFRev2:25').family_ids,['D']);
 assert.deepEqual(cross.selection(current,{baseline:data}),['A&1','B']);
});

test('an empty filtered response stays empty while baseline choices remain usable',()=>{
 const empty={...data,families:[],filters:{region:'Nord',sector:'NAFRev2:25'}};
 const m=cross.model(empty,{baseline:data});
 assert.equal(m.families,0);assert.deepEqual(m.family_ids,[]);
 assert.equal(m.regions.find(r=>r.region==='Sud').families,1);
 assert.ok(m.sectors.some(s=>s.key==='NAFRev2:58'));
 const html=cross.html(empty,{baseline:data,shapes});
 assert.match(html,/Aucun dossier dans ce croisement/);
 assert.match(html,/data-action="bi-cross-dossiers"[^>]*disabled/);
 assert.match(html,/data-action="bi-cross-clear" data-dimension="sector"/);
});

test('duplicates, inflated aggregate counts and unknown source IDs never inflate dossiers',()=>{
 const changed=structuredClone(data);
 changed.families.push({...changed.families[0]},{family_id:'',region:'Nord'},{region:'Nord'});
 changed.sector_bi.sectors[0].family_ids.push('A&1','missing',null,'');
 changed.sector_bi.sectors[0].families=999;
 changed.sector_bi.sectors[0].regions[0].families=999;
 changed.sector_bi.unclassified_family_ids.push('U','missing');
 const m=cross.model(changed);
 assert.equal(m.families,6);
 assert.equal(m.sectors.find(s=>s.key==='NAFRev2:58').baseline_families,4);
 assert.deepEqual(m.cells.find(c=>c.region==='Nord'&&c.sector==='NAFRev2:58').family_ids,['A&1','B']);
 assert.ok(m.cells.every(c=>c.family_ids.every(id=>['A&1','B','C','D','U','L'].includes(id))));
});

test('stale or absent selections remain explicit and produce no fabricated membership',()=>{
 const m=cross.model(data,{filters:{region:'Région absente',sector:'NAFRev2:99'}});
 assert.equal(m.filters.region,'Région absente');assert.equal(m.filters.sector,'NAFRev2:99');
 assert.equal(m.families,0);
 assert.ok(m.regions.some(r=>r.region==='Région absente'&&r.selected&&r.families===0));
 assert.ok(m.sectors.some(s=>s.key==='NAFRev2:99'&&s.label==='Autre secteur'&&s.selected&&s.families===0));
 assert.deepEqual(cross.selection(data,{filters:{sector:'unclassified'}}),['U']);
 assert.equal(cross.model({families:[],sector_bi:{sectors:[]}}).families,0);
 assert.doesNotThrow(()=>cross.html(null));
});

test('selection identity survives source reordering without mutating the payload',()=>{
 const frozen=JSON.stringify(data),a=cross.model(data,{filters:{region:'Nord',sector:'NAFRev2:58'}});
 const changed=structuredClone(data);changed.families.reverse();changed.sector_bi.sectors.reverse();
 const b=cross.model(changed,{filters:{region:'Nord',sector:'NAFRev2:58'}});
 assert.deepEqual(a.family_ids,b.family_ids);
 assert.deepEqual(a.cells,b.cells);
 assert.equal(JSON.stringify(data),frozen);
});

test('map, bars, matrix and clear controls expose escaped filter values and keyboard semantics',()=>{
 const changed=structuredClone(data);changed.filters={region:'Nord',sector:'NAFRev2:58'};
 const html=cross.html(changed,{shapes});
 assert.match(html,/viewBox="25 25 580 590"/);
 assert.match(html,/d="M100 50 L250 50 L250 200 L100 200 Z"/);
 assert.match(html,/role="button" tabindex="0"[^>]*data-action="bi-cross-region"/);
 assert.match(html,/data-action="bi-cross-sector" data-sector="NAFRev2:58"[^>]*aria-pressed="true"/);
 assert.match(html,/data-action="bi-cross-cell" data-region="Nord" data-sector="NAFRev2:58"[^>]*aria-pressed="true"/);
 assert.match(html,/data-action="bi-cross-clear" data-dimension="all"/);
 assert.match(html,/Non localisé/);assert.match(html,/Activité à qualifier/);
 assert.match(html,/Édition &lt;logiciels&gt;/);assert.ok(!html.includes('<script>'));
 assert.match(html,/scope="row"/);assert.match(html,/scope="col"/);
 const hostile=cross.html({filters:{region:'R" onclick="bad',sector:'S" onclick="bad'},families:[]},{shapes:{'R" onclick="bad':{p:'M0" onload="bad',x:'bad',y:1,l:'<img>'}}});
 assert.ok(!hostile.includes(' onclick="bad'));assert.ok(!hostile.includes('<img>'));
});
