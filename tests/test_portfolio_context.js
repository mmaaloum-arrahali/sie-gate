const {test}=require('node:test');
const assert=require('node:assert/strict');
const model=require('../frontend/js/sie_gate_model.js');
test('annual grouping preserves each exercise and separates namesakes',()=>{
 const records=[{family_id:'A',company:'Example',fiscal_year:'2021',device:'IP BOX'},
  {family_id:'B',company:'Example',fiscal_year:'2022',device:'IP BOX'},
  {family_id:'A',company:'Example',fiscal_year:'2023',device:'IP BOX'}];
 const groups=model.group(records);
 assert.equal(groups.length,2);
 assert.deepEqual(groups[0].records.map(x=>x.fiscal_year),['2023','2021']);
 assert.equal(groups[1].family_id,'B');
 assert.equal(model.filter(records,{year:'2021'}).length,1);
});
const assistant=require('../frontend/js/digibot_assistant.js');
test('geographic synthesis carries exact cases and documented motifs without promoting tracking status',()=>{
 const data={scope_type:'region',scope_value:'Grand Est',total:2,procedure:'CF',year:'',cases:[
  {family_id:'A',company:'Alpha',years:'2023',process_lanes:['CF'],documents:[],motifs:[]},
  {family_id:'B',company:'Beta',years:'2024',process_lanes:['CF','RPC'],documents:[{id:4,filename:'lettre.pdf',case_id:'C',years:['2024']}],motifs:[{category:'Technique',submotive:'NEXUS',fact:'Dépenses à justifier',pages:'2',document_ids:[4]}]}
 ]};
 const c=assistant.cohortContext(data,{scope_key:'draft',region:'Grand Est',view:'control'});
 assert.deepEqual(c.family_ids,['A','B']);
 const answer=assistant.localAnswer('Résumer ces cas',c);
 assert.match(answer.text,/Alpha/);assert.match(answer.text,/NEXUS/);assert.match(answer.text,/Aucun motif validé/);
 assert.deepEqual(assistant.requestPayload([],c,'').context.related_cases.map(x=>x.family_id),['A','B']);
 assert.equal(assistant.validateReply({text:'Résumé',actions:[{kind:'family',family_id:'unknown',tab:'case'}]},c).actions.length,0);
});
const dashboard=require('../frontend/js/workspace_dashboard.js');
test('portfolio searches activity labels and filters versioned sectors and subclasses',()=>{
 const families=[{family_id:'A',company:'Alpha',activity:{version:'NAFRev2',code:'62.01Z',division:'62',sector:'Programmation informatique',label:'Programmation informatique'}},
  {family_id:'B',company:'Beta',activity:{version:'NAF2025',code:'62.10Y',division:'62',sector:'Programmation informatique',label:'Programmation informatique'}},
  {family_id:'C',company:'Gamma'}];
 assert.equal(dashboard.selectFamilies(families,{query:'informatique'}).length,2);
 assert.deepEqual(dashboard.selectFamilies(families,{sector:'NAFRev2:62'}).map(x=>x.family_id),['A']);
 assert.deepEqual(dashboard.selectFamilies(families,{activity:'NAF2025:62.10Y'}).map(x=>x.family_id),['B']);
 assert.equal(dashboard.selectFamilies(families,{sector:'missing'}).length,1);
 const csv=dashboard.exportCsv([families[0]],{sector:'NAFRev2:62',activity:'NAFRev2:62.01Z'});
 assert.match(csv,/NAFRev2:62/);assert.match(csv,/62\.01Z/);assert.match(csv,/Programmation informatique/);
 const navigation=require('../frontend/js/connected_navigation.js');
 assert.equal(navigation.commandItems(families,'62.01Z').find(x=>x.kind==='family')?.family_id,'A');
});
