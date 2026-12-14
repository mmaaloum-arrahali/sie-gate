const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const file=__dirname+'/../frontend/js/bi_map_layers.js';
const atlas=fs.existsSync(file)?require(file):{};
const shapes={Occitanie:{p:'M0 0 L100 0 L100 100 L0 100 Z',box:[0,0,100,100],x:50,y:50,l:'Occitanie'},Autre:{p:'M200 0 L300 0 L300 100 L200 100 Z',box:[200,0,100,100],x:250,y:50,l:'Autre'}};
const points={toulouse:[20,40],montpellier:[70,40]};
const first={family_id:'A',region:'Occitanie',city:'Toulouse',sie:'SIE Toulouse Nord',control_direction:'DIRCOFI Sud',tribunal:'TA Toulouse',tracked:100,has_pdf:true};
const data={filters:{},regions:[],families:[first,first,{family_id:'B',region:'Occitanie',city:'Toulouse',sie:'SIE Toulouse Sud',tribunal:'TA Toulouse',tracked:200},{family_id:'C',region:'Occitanie',city:'Montpellier',sie:'SIE Toulouse Nord',tracked:300},{family_id:'D',region:'Autre',city:'Toulouse',sie:'Non renseigné',tracked:999}]};

test('map exposes the entity and dependency model',()=>assert.equal(typeof atlas.model,'function'));
test('dependencies count shared dossiers once and preserve several SIE for one city',()=>{
 const m=atlas.model(data),city=m.entities.find(e=>e.kind==='city'&&e.label==='Toulouse'&&e.region==='Occitanie');
 assert.equal(city.families,2);assert.equal(city.tracked,300);
 const sies=m.entities.filter(e=>e.kind==='sie');assert.equal(sies.length,2);
 const links=m.links.filter(l=>l.source===city.key||l.target===city.key);
 assert.equal(links.filter(l=>sies.some(s=>s.key===l.source||s.key===l.target)).length,2);
 assert.ok(links.every(l=>new Set(l.family_ids).size===l.family_ids.length));
});
test('a court or direction is a separate organism, never a city or SIE',()=>{
 const m=atlas.model(data);
 assert.equal(m.entities.filter(e=>e.kind==='control').length,1);
 assert.equal(m.entities.filter(e=>e.kind==='tribunal').length,1);
 assert.equal(m.entities.find(e=>e.kind==='tribunal').families,2);
});
test('all explicitly linked courts survive without inventing a TA to CAA procedural link',()=>{
 const m=atlas.model({families:[{...first,tribunal:'CAA à qualifier',tribunals_all:['CAA à qualifier','TA Toulouse','TA Toulouse']}]});
 const courts=m.entities.filter(e=>e.kind==='tribunal');
 assert.equal(courts.length,2);assert.ok(courts.every(e=>e.families===1));
 const keys=new Set(courts.map(e=>e.key));
 assert.ok(!m.links.some(l=>keys.has(l.source)&&keys.has(l.target)));
});
test('labels used as exact server filter values are not silently merged as aliases',()=>{
 const m=atlas.model({families:[{...first},{...first,family_id:'B',sie:'SIE TOULOUSE NORD'}]});
 assert.equal(m.entities.filter(e=>e.kind==='sie').length,2);
});
test('city names alone cannot locate an entity in a contradictory region',()=>{
 const m=atlas.model(data);
 assert.deepEqual(atlas.entityPoint(m.entities.find(e=>e.kind==='city'&&e.region==='Occitanie'&&e.label==='Toulouse'),points,shapes),[20,40]);
 assert.equal(atlas.entityPoint(m.entities.find(e=>e.kind==='city'&&e.region==='Autre'),points,shapes),null);
});
test('services require a named city, not the city of an associated dossier',()=>{
 const m=atlas.model(data);
 assert.equal(atlas.entityPoint(m.entities.find(e=>e.kind==='control'),points,shapes),null);
 assert.deepEqual(atlas.entityPoint(m.entities.find(e=>e.kind==='sie'&&e.label==='SIE Toulouse Nord'),points,shapes),[20,40]);
 assert.equal(atlas.entityPoint({kind:'sie',label:'SIE Toulousette',region:'Occitanie'},points,shapes),null);
});
test('city zoom uses the same normalized point as its marker',()=>{
 const html=atlas.render({filters:{region:'Occitanie',city:'Saint Denis'},families:[{family_id:'A',region:'Occitanie',city:'Saint Denis'}]},shapes,{'saint-denis':[20,40]});
 assert.ok(html.includes('892 %'));
});

test('regional camera is explicit and uses the same bounds for repeat selections',()=>{
 assert.deepEqual(atlas.regionCamera(shapes,'Occitanie'),[-15,-15,130,130]);
 assert.deepEqual(atlas.regionCamera(shapes,''),[25,25,580,590]);
 const html=atlas.render({filters:{region:'Occitanie'},families:[]},shapes,points);
 assert.ok(html.includes('data-region-focus="Occitanie"'));
 assert.ok(!html.includes('>100 %</output>'));
});
test('regions have visible names before any city or service layer is enabled',()=>{
 const html=atlas.render(data,shapes,points);
 assert.match(html,/class="biRegionName"/);
 assert.ok(html.includes('Occitanie')&&html.includes('Autre'));
 assert.ok(!/<g class="biEntityMarker[ "]/.test(html));
});
test('regional defaults distinguish cities from SIE and layers preserve explicit user choices',()=>{
 assert.deepEqual(atlas.layerDefaults('',{}),{city:false,sie:false,control:false,tribunal:false});
 assert.deepEqual(atlas.layerDefaults('Occitanie',{city:false,tribunal:true}),{city:false,sie:true,control:false,tribunal:true});
 const html=atlas.render({...data,filters:{region:'Occitanie'}},shapes,points);
 assert.match(html,/data-entity-kind="city"/);assert.match(html,/data-entity-kind="sie"/);
 assert.ok(html.includes('biDependencyLine'));
});
test('unlocated services stay available in the layer directory',()=>{
 const html=atlas.render(data,shapes,points,{city:false,sie:false,control:true,tribunal:true});
 assert.ok(html.includes('DIRCOFI Sud'));
 assert.ok(html.includes('Repère régional'));
 assert.ok(!html.includes('cx="undefined"'));
});

test('directions with a known region have a regional marker even without a city',()=>{
 const m=atlas.model(data),direction=m.entities.find(e=>e.kind==='control');
 assert.deepEqual(atlas.entityAnchor(direction,points,shapes),{point:[50,50],basis:'region'});
 const html=atlas.render(data,shapes,points,{control:true});
 assert.match(html,/<g class="biEntityMarker[^>]*data-entity-kind="control"/);
 assert.ok(html.includes('data-location-basis="region"'));
 assert.ok(html.includes('Repère régional'));
 // A regional anchor is not a new geographic address.
 assert.equal(atlas.entityPoint(direction,points,shapes),null);
});

test('directions sharing an exact label across regions have dashed coverage links',()=>{
 const m=atlas.model({families:[first,{...first,family_id:'B',region:'Autre'},{...first,family_id:'C',region:'Autre',control_direction:'DIRCOFI SUD'}]});
 const links=atlas.directionLinks(m,points,shapes);
 assert.equal(links.length,1);
 assert.deepEqual(new Set(links[0].regions),new Set(['Occitanie','Autre']));
 assert.equal(m.entities.filter(e=>e.kind==='control').length,3,'Exact regional filters must survive');
 const html=atlas.render({filters:{},families:[first,{...first,family_id:'B',region:'Autre'}]},shapes,points,{control:true});
 assert.ok(html.includes('biDirectionCoverageLine'));
 assert.ok(html.includes('Même libellé'));
});

test('all directions are represented on the map or its unlocated inset',()=>{
 const html=atlas.render({filters:{},families:[first,{...first,family_id:'B',region:'Non localisé',control_direction:'DVNI'}]},shapes,points,{control:true});
 assert.equal((html.match(/data-direction-marker="true"/g)||[]).length,2);
 assert.ok(html.includes('Région à préciser'));
 assert.ok(html.includes('DVNI'));
 assert.ok(!html.includes('NaN'));
});
test('city preview contains city figures rather than region totals and escapes names',()=>{
 const city=atlas.model(data).entities.find(e=>e.kind==='city'&&e.region==='Occitanie'&&e.label==='Toulouse');
 const html=atlas.entityTooltip(city);
 assert.ok(html.includes('<strong>Toulouse</strong>'));
 assert.ok(html.includes('300'));assert.ok(!html.includes('999'));
 assert.ok(!atlas.entityTooltip({...city,label:'<script>'}).includes('<script>'));
});
test('empty or unidentified territories remain renderable without fake coordinates',()=>{
 const html=atlas.render({filters:{},families:[{family_id:'X',region:'',city:'À qualifier',sie:'SIE inconnu'}]},shapes,points,{sie:true});
 assert.ok(html.includes('SIE inconnu'));assert.ok(!html.includes('NaN'));
});
test('moving over an empty map area before a preview exists is harmless',()=>{
 const listeners={},context={BIMapInteractions:require('../frontend/js/bi_map_interactions.js'),document:{addEventListener(type,fn){(listeners[type]??=[]).push(fn)}}};
 context.window=context;vm.runInNewContext(fs.readFileSync(file,'utf8'),context);
 assert.doesNotThrow(()=>{for(const fn of listeners.pointermove)fn({target:{closest:()=>null}})});
});
