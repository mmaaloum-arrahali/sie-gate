const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const map=require('../frontend/js/bi_map_interactions.js');
test('magnification is reversible, bounded and leaves the source box unchanged',()=>{
 const base=[10,20,400,600],copy=[...base];
 const zoomed=map.zoomBox(base,base,2);assert.deepEqual(zoomed,[110,170,200,300]);
 assert.deepEqual(map.zoomBox(base,zoomed,.5),base);assert.deepEqual(base,copy);
 assert.equal(map.zoomBox(base,base,100)[2],50);
 const edge=map.zoomBox(base,base,2,{x:1,y:1});assert.deepEqual(edge,[210,320,200,300]);
});
const data={regions:[{region:'Occitanie',families:3,pdf_families:2,pdf_coverage:66.7,amounts:{tracked:1000,active:300,secured:200,redressed:500}}],families:[
 {family_id:'A',region:'Occitanie',city:'Toulouse',tracked:100,active:20,secured:30,redressed:50,has_pdf:true},
 {family_id:'A',region:'Occitanie',city:'Toulouse',tracked:100,active:20,secured:30,redressed:50,has_pdf:true},
 {family_id:'B',region:'Occitanie',city:'Ville sans point',tracked:60,active:60,has_pdf:false},
 {family_id:'C',region:'Autre région',city:'Toulouse',tracked:40,secured:40,has_pdf:true},
 {family_id:'D',region:'Occitanie',city:'À qualifier',tracked:9}
]};

test('regional preview uses the authoritative current BI region totals',()=>{
 const s=map.regionSummary(data,'Occitanie');
 assert.deepEqual(s,{region:'Occitanie',families:3,tracked:1000,active:300,secured:200,redressed:500,pdf:2,coverage:66.7});
 const html=map.tooltipHtml(s);
 for(const label of ['Dossiers','Enjeu suivi','Actif','Sécurisé','Refusé / redressé','Documents','66,7'])assert.ok(html.includes(label),label);
 assert.ok(!html.includes('family_id'));
});

test('a city preview shows the city alone with its own figures',()=>{
 const city=map.cityRows(data).find(c=>c.city==='Toulouse'&&c.region==='Occitanie');
 const html=map.tooltipHtml(city,'Toulouse');
 assert.ok(html.includes('<strong>Toulouse</strong>'));
 assert.ok(!html.includes('<strong>Occitanie</strong>'));
 assert.ok(html.includes('1/1 dossiers'));
 assert.ok(html.includes('Cliquer pour ouvrir cette ville'));
 assert.ok(!html.includes('Cliquer pour explorer la région'));
 assert.ok(!map.tooltipHtml(map.regionSummary(data,'Occitanie'),'<script>').includes('<script>'));
});

test('city choices retain matching regions and count each family once',()=>{
 const cities=map.cityRows(data);
 assert.equal(cities.length,3);
 assert.equal(cities.find(c=>c.region==='Occitanie'&&c.city==='Toulouse').families,1);
 assert.equal(cities.find(c=>c.region==='Occitanie'&&c.city==='Toulouse').tracked,100);
 assert.equal(cities.filter(c=>c.city==='Toulouse').length,2);
 assert.ok(!cities.some(c=>c.city==='À qualifier'));
});

test('unknown cities are selectable in the list and never receive invented marker coordinates',()=>{
 const points={toulouse:[294,503]};
 const pins=map.cityMarkers(data,points),list=map.cityPicker(data);
 assert.ok(pins.includes('cx="294" cy="503"'));
 assert.ok(!pins.includes('Ville sans point'));
 assert.ok(list.includes('Ville sans point'));
 assert.ok(list.includes('data-region="Autre région"'));
 assert.equal(map.cityPoint('Ville sans point',points),null);
});

test('a known city point cannot be drawn inside a contradictory region',()=>{
 const shapes={Occitanie:{p:'M250 450 L350 450 L350 550 L250 550 Z'},'Autre région':{p:'M0 0 L100 0 L100 100 L0 100 Z'}};
 const pins=map.cityMarkers(data,{toulouse:[294,503]},shapes);
 assert.equal((pins.match(/class="biCityMarker"/g)||[]).length,1);
 assert.ok(pins.includes('data-region="Occitanie"'));
 assert.ok(!pins.includes('data-region="Autre région"'));
 assert.ok(map.cityPicker(data).includes('data-region="Autre région"'));
});

test('choosing a city applies its region with it and preserves business filters',()=>{
 const original={region:'Autre région',city:'Ancienne',sie:'SIE ancien',control_direction:'Ancienne direction',tribunal:'TA ancien',year:'2024',procedure:'CF',outcome:'defavorable',axis:'Nexus',motif:'R&D',q:'Actif'};
 const next=map.cityFilters(original,{city:'Toulouse',region:'Occitanie'});
 assert.deepEqual(next,{...original,region:'Occitanie',city:'Toulouse',sie:'',control_direction:'',tribunal:''});
 assert.equal(original.region,'Autre région');
});

test('changing city within the same region keeps the existing control and court scope',()=>{
 assert.deepEqual(map.cityFilters({region:'Occitanie',sie:'SIE',tribunal:'TA Toulouse',control_direction:'DIRCOFI',year:'2022'},{region:'Occitanie',city:'Toulouse'}),
  {region:'Occitanie',city:'Toulouse',sie:'',tribunal:'TA Toulouse',control_direction:'DIRCOFI',year:'2022'});
});

test('tooltip stays inside the viewport at its right and bottom edges',()=>{
 assert.deepEqual(map.clampTooltip({x:290,y:190},{width:180,height:120},{width:300,height:200}),{left:108,top:58});
 const near=map.clampTooltip({x:-5,y:-10},{width:180,height:120},{width:300,height:200});
 assert.ok(near.left>=12&&near.top>=12);
});

test('city and region labels remain escaped in list, markers and tooltip',()=>{
 const hostile={regions:[{region:'<img src=x>',families:1}],families:[{family_id:'A',region:'<img src=x>',city:'"<script>',has_pdf:true}]};
 for(const html of [map.cityPicker(hostile),map.cityMarkers(hostile,{'"<script>':[1,2]}),map.tooltipHtml(map.regionSummary(hostile,'<img src=x>'))])
  assert.ok(!html.includes('<script>')&&!html.includes('<img src=x>'));
});

test('city click updates shared BI filters before one refresh and ignores stale city choices',async()=>{
 const listeners=[],context={console,state:{biData:data,biFilters:{year:'2024',procedure:'CF',region:'',city:'',sie:'Old'}},document:{addEventListener(type,fn){if(type==='click')listeners.push(fn)},querySelector(){return null}},refreshes:0,renderBI:async()=>{context.refreshes++},showPageError:err=>{throw err}};
 context.window=context;vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/bi_map_interactions.js'),'utf8'),context);
 const click=async(city,region)=>{const target={dataset:{action:'bi-map-select-city',city,region}};for(const fn of listeners)await fn({target:{closest:selector=>selector==='[data-action="bi-map-select-city"]'?target:null},preventDefault(){}})};
 await click('Toulouse','Occitanie');
 assert.equal(context.state.biFilters.region,'Occitanie');assert.equal(context.state.biFilters.city,'Toulouse');
 assert.equal(context.state.biFilters.year,'2024');assert.equal(context.state.biFilters.procedure,'CF');assert.equal(context.refreshes,1);
 await click('Invented','Occitanie');assert.equal(context.refreshes,1);
});

function visibilityFixture(saved=new Map()){
 const listeners=new Map(),attributes=()=>{
  const values=new Map();return {setAttribute:(key,value)=>values.set(key,String(value)),removeAttribute:key=>values.delete(key),
   toggleAttribute(key,on){if(on)values.set(key,'');else values.delete(key)},getAttribute:key=>values.has(key)?values.get(key):null};
 };
 const marker=attributes(),group=attributes(),picker=attributes(),control={checked:true};
 const filters={region:'Occitanie',city:'Toulouse',year:'2024',procedure:'CF'},context={console,state:{biFilters:filters},refreshes:0,
  localStorage:{getItem:key=>saved.get(key)??null,setItem:(key,value)=>saved.set(key,String(value))},
  document:{addEventListener(type,fn){if(!listeners.has(type))listeners.set(type,[]);listeners.get(type).push(fn)},querySelectorAll(selector){
   if(selector==='[data-bi-map-cities-toggle]')return [control];
   if(selector==='#bi-national-city-markers,#bi-national-city-picker')return [group,picker];
   if(selector==='.biCityMarker')return [marker];return [];
  }},renderBI(){context.refreshes++}};
 context.window=context;vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/bi_map_interactions.js'),'utf8'),context);
 const change=checked=>{control.checked=checked;for(const fn of listeners.get('change')||[])fn({target:{closest:selector=>selector==='[data-bi-map-cities-toggle]'?control:null}})};
 return {api:context.BIMapInteractions,change,marker,group,picker,context,filters,control,saved};
}

test('cities are shown by default with a native labelled switch',()=>{
 const f=visibilityFixture();
 assert.equal(f.api.citiesShown(),true);
 assert.match(f.api.cityToggle(),/type="checkbox"[^>]*role="switch"[^>]*checked/);
 assert.ok(f.api.cityToggle().includes('Afficher les villes'));
});

test('hiding cities removes markers from keyboard focus and hides the picker without changing the BI scope',()=>{
 const f=visibilityFixture(),original=JSON.stringify(f.filters);f.change(false);
 assert.equal(f.api.citiesShown(),false);
 assert.equal(f.group.getAttribute('hidden'),'');assert.equal(f.picker.getAttribute('hidden'),'');
 assert.equal(f.marker.getAttribute('tabindex'),'-1');assert.equal(f.marker.getAttribute('aria-hidden'),'true');
 assert.equal(JSON.stringify(f.context.state.biFilters),original);assert.equal(f.context.refreshes,0);
 f.change(true);assert.equal(f.group.getAttribute('hidden'),null);assert.equal(f.picker.getAttribute('hidden'),null);
 assert.equal(f.marker.getAttribute('tabindex'),'0');assert.equal(f.marker.getAttribute('aria-hidden'),'false');
});

test('hidden city preference survives fresh renderers and a reload',()=>{
 const f=visibilityFixture();f.change(false);
 assert.match(f.api.cityMarkers(data,{toulouse:[294,503]}),/id="bi-national-city-markers"[^>]*hidden/);
 assert.match(f.api.cityMarkers(data,{toulouse:[294,503]}),/class="biCityMarker"[^>]*tabindex="-1"/);
 assert.match(f.api.cityPicker(data),/id="bi-national-city-picker"[^>]*hidden/);
 const reloaded=visibilityFixture(f.saved);
 assert.equal(reloaded.api.citiesShown(),false);assert.doesNotMatch(reloaded.api.cityToggle(),/\schecked(?:\s|>)/);
 assert.match(reloaded.api.cityPicker(data),/id="bi-national-city-picker"[^>]*hidden/);
});
