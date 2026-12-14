const assert=require('node:assert/strict');
const cards=require('../frontend/js/comparable_cards.js');

const data={
 scope_type:'sie',scope_value:'SIE Alpha',total:1,shown:1,filters:{sie:'SIE Alpha'},cases:[{
  family_id:'A',company:'Alpha',region:'Grand Est',cities:['Nancy'],sie:'SIE Alpha',inspector:'Mme Dupont',
  activity:{code:'62.01Z',label:'Programmation',sector:'Information et communication'},years:['2024'],documents:[],motifs:[]
 }]
};
const html=cards.html(data);
assert.match(html,/Mme Dupont/);
assert.match(html,/Secteur/);
assert.match(html,/Information et communication/);
console.log('OK comparable context: inspector, SIE and sector are explicit');
