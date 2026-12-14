const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const file=__dirname+'/../frontend/js/comparable_cards.js',view=fs.existsSync(file)?require(file):{};
const family={family_id:'A',company:'Alpha <script>',region:'Grand Est',sie:'SIE Nancy',cities:['Nancy'],activity:{version:'NAFRev2',code:'62.01Z',division:'62',label:'Programmation',sector:'Informatique'},years:['2020','2023'],matching_years:['2023'],process_lanes:['RPC','Contrôle fiscal'],consultant_in_charge:'Camille',documents:[{id:1,filename:'Décision.pdf',validated:true},{id:2,filename:'Projet.pdf',validated:false}],motifs:[{id:9,category:'Nexus',fact:'Motif sourcé',pages:'2',document_ids:[1]}]};
const data={scope_type:'region',scope_value:'Grand Est',procedure:'RPC',year:'2023',total:81,shown:1,filters:{region:'Grand Est',sector:'NAFRev2:62',activity:'NAFRev2:62.01Z'},cases:[family]};
test('comparison model follows the effective criteria rather than inactive draft fields',()=>{
 assert.equal(typeof view.model,'function');const m=view.model(data);
 assert.equal(m.axis,'cross');assert.equal(m.total,81);assert.equal(m.loaded,1);
 assert.equal(view.model({...data,filters:{region:'Grand Est'}}).axis,'territory');
 assert.equal(view.model({...data,scope_type:'sector',scope_value:'NAFRev2:62',filters:{sector:'NAFRev2:62'}}).axis,'sector');
});
test('documented counters use distinct loaded dossiers and reviewed documents only',()=>{
 const m=view.model({...data,cases:[family,{...family,family_id:'B',documents:[{id:3,validated:false}],motifs:[]}]});
 assert.equal(m.loaded,2);assert.equal(m.withValidatedDocuments,1);assert.equal(m.withMotifs,1);
 assert.equal(m.cases[0].validatedDocumentCount,1);assert.equal(m.cases[1].validatedDocumentCount,0);
 assert.equal(m.cases[1].motifCount,0);
});
test('visual cards retain exact source IDs and access to every observation and piece, with escaped text',()=>{
 const h=view.html(data,{guided:true});assert.match(h,/data-comparison-axis="cross"/);
 assert.match(h,/Alpha &lt;script&gt;/);assert.doesNotMatch(h,/<script>/);
 assert.match(h,/data-exploration-family="A"/);assert.match(h,/data-action="open-family-tab" data-id="A"/);
 assert.match(h,/data-action="view-document" data-id="1"/);assert.match(h,/data-action="view-document" data-id="2"/);
 assert.match(h,/data-action="edit-motif" data-id="9"/);assert.match(h,/2023/);assert.match(h,/Camille/);
 assert.match(h,/sur 1 dossier/);assert.match(h,/data-comparables-limit="50"/);
});
test('unreviewed or foreign documents cannot support displayed rejection motifs',()=>{
 const m=view.model({...data,cases:[{...family,motifs:[{category:'Source non relue',document_ids:[2]},{category:'Pièce étrangère',document_ids:[99]}]}]});
 assert.equal(m.cases[0].motifCount,0);assert.equal(m.withMotifs,0);
});
test('duplicate proof IDs and malformed lists cannot inflate documentary counters',()=>{
 const duplicate={...family,documents:[...family.documents,family.documents[0]],motifs:[family.motifs[0],family.motifs[0]]};
 assert.equal(view.model({...data,cases:[duplicate]}).cases[0].motifCount,1);
 assert.equal(view.model({...data,cases:[{...family,documents:'invalid',motifs:'invalid',cities:'invalid'}]}).withMotifs,0);
});
test('empty and bounded cohorts do not suggest a global result or a fictitious match score',()=>{
 const empty=view.html({...data,total:0,shown:0,cases:[]});assert.match(empty,/Aucun dossier/);assert.doesNotMatch(empty,/data-exploration-family/);
 const h=view.html(data);assert.match(h,/1.*chargé/);assert.match(h,/81/);assert.doesNotMatch(h,/%/);
 const many=view.html({...data,total:4,shown:4,cases:Array.from({length:4},(_,i)=>({...family,family_id:String(i)}))});
 assert.match(many,/comparableMore/);assert.match(many,/1 autre/);
});
test('scope, procedure and year must be acknowledged by the comparable response',()=>{
 const local=require('../frontend/js/local_learning.js');
 const filters={region:'Grand Est',procedure:'RPC',year:'2023'};
 const response={scope_type:'region',scope_value:'Grand Est',procedure:'CF',year:'2023',filters:{region:'Grand Est'}};
 assert.equal(local.acceptsFilters(response,filters,true,{type:'region',value:'Grand Est'}),false);
 assert.equal(local.acceptsFilters({...response,procedure:'RPC',year:'2022'},filters,true),false);
 assert.equal(local.acceptsFilters({...response,procedure:'RPC'},filters,true,{type:'region',value:'Occitanie'}),false);
 assert.equal(local.acceptsFilters({...response,procedure:'RPC'},filters,true,{type:'region',value:'Grand Est'}),true);
});
test('DigiBot separates cohorts with equal dossiers but different crossed criteria',()=>{
 const bot=require('../frontend/js/digibot_assistant.js');
 const a=bot.cohortContext(data,{scope_key:'same'}),b=bot.cohortContext({...data,filters:{...data.filters,city:'Nancy'}},{scope_key:'same'});
 assert.notEqual(a.scope_key,b.scope_key);
});
test('DigiBot receives the compared procedure and years without inheriting the prepared dossier people',()=>{
 const bot=require('../frontend/js/digibot_assistant.js');
 const c=bot.cohortContext(data,{scope_key:'draft',inspector:'Inspecteur du dossier préparé',consultant_in_charge:'Consultant du dossier préparé',region:'Occitanie',sie:'SIE Toulouse'});
 assert.deepEqual(c.related_cases[0].years,['2023']);assert.deepEqual(c.related_cases[0].process_lanes,['RPC']);
 assert.equal(c.inspector,'');assert.equal(c.consultant_in_charge,'');assert.equal(c.sie,'');assert.equal(c.region,'Grand Est');
 const answer=bot.localAnswer('Résume ces cas',c).text;assert.doesNotMatch(answer,/2020|Contrôle fiscal/);
});
test('an annual DigiBot cohort does not attribute every portfolio procedure to the selected year',()=>{
 const bot=require('../frontend/js/digibot_assistant.js'),c=bot.cohortContext({...data,procedure:''},{});
 assert.deepEqual(c.related_cases[0].process_lanes,[]);assert.deepEqual(c.related_cases[0].years,['2023']);
});
test('comparison years exist before a dossier is selected and use only known portfolio years',()=>{
 assert.equal(typeof view.availableYears,'function');
 assert.deepEqual(view.availableYears({}, {}, [{years:['2020','2023']}]),['2023','2020']);
 assert.deepEqual(view.availableYears({years:['2021']},{years:['2022']},[], '2024'),['2024','2022','2021']);
 assert.deepEqual(view.availableYears({}, {}, []),[]);
});
