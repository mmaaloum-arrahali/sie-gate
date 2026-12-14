const assert = require('node:assert/strict');
const model = require('../frontend/js/sie_gate_model.js');
const records = [
 {family_id:'a', fiscal_year:'2022', device:'IP BOX', company:'Alpha', region:'Nord', decision:'accepte'},
 {family_id:'a', fiscal_year:'2023', device:'IP BOX', company:'Alpha', region:'Nord', decision:'en_cours'},
 {family_id:'b', fiscal_year:'2023', device:'CIR', company:'Beta', region:'Sud', decision:'refuse_redresse', needs_review:true},
];
assert.deepEqual(model.filter(records,{year:'2023'}).map(x=>x.family_id), ['a','b']);
assert.equal(model.filter(records,{year:'2023',device:'IP BOX'}).length,1);
assert.equal(model.filter(records,{},[]).length,0);
assert.equal(model.filter(records,{},[{id:'b'}]).length,1);
assert.equal(model.filter(records,{status:'review'}).length,1);
assert.equal(model.filter(records,{query:'ALPHA',year:2022}).length,1);
assert.equal(model.filter([...records,records[0]],{}).length,3);
assert.equal(model.filter(records,{status:'accepte'},null,true).length,3);
console.log('8 contrôles de périmètre annuel OK');
