const {test}=require('node:test'),assert=require('node:assert/strict');
const ui=require('../frontend/js/mission_comparison.js');
const data={context:{region:'Grand Est',sector:'NAFRev2:62'},axes:{territory:{total:7,cases:[{family_id:'A'}]},sector:{total:5,cases:[{family_id:'B'}]},cross:{total:0,cases:[]}}};
test('an empty intersection defaults to a useful independent axis without changing the empty intersection',()=>{
 assert.equal(ui.selection(data).axis,'sector');assert.equal(ui.selection(data,'cross').result.total,0);
 assert.equal(ui.selection(data,'sector').result.cases[0].family_id,'B');
});
test('unknown and empty axes cannot broaden the selection',()=>{
 assert.equal(ui.selection({axes:{}}).result.cases.length,0);
 assert.equal(ui.selection(data,'unknown').axis,'sector');
});
test('three axis choices retain exact global counts and never offer choosing the comparable as the new dossier',()=>{
 const html=ui.html(data);
 for(const key of ['territory','sector','cross'])assert.match(html,new RegExp('data-mission-comparison-axis="'+key+'"'));
 assert.match(html,/>7</);assert.match(html,/>5</);assert.match(html,/>0</);
 assert.doesNotMatch(html,/data-exploration-family/);
});
test('proximity presents exact, adjacent, missing and different criteria with safe escaped content',()=>{
 const html=ui.relevanceHTML({score:72,level:'proche',matched:['Ville'],partial:['Sous-activité NAF'],different:['SIE <test>'],missing:['Région']});
 assert.match(html,/72/);assert.match(html,/SIE &lt;test&gt;/);assert.match(html,/À renseigner/);
 assert.match(html,/Sous-activité NAF/);assert.doesNotMatch(html,/probabilité|succès/i);
});
