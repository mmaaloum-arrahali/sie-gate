const {test}=require('node:test');
const assert=require('node:assert/strict');
const ui=require('../frontend/js/control_followups.js');
const item={family_id:'A',company:'Société <A>',from_process_id:'rpc-1',to_process_id:'cf-1',from_type:'RPC',to_type:'CF',
 from_date:'2023-01-02',to_date:'2024-02-03',from_years:['2020'],to_years:['2021'],shared_years:[],
 status:'chronological_followup',explanation:'Actes successifs, causalité non établie.',evidence:[{document_id:12,page:3,quote:'Demande <exacte>',role:'control_opening'},{document_id:null,page:null,quote:'Avis signalé dans le suivi',role:'earlier_request'}]};
test('chronology is not described as a proven trigger and fiscal scopes stay distinct',()=>{
 const html=ui.itemsHtml([item]);
 assert.match(html,/Succession chronologique/);assert.match(html,/Exercices distincts/);
 assert.match(html,/2020/);assert.match(html,/2021/);assert.doesNotMatch(html,/déclenché par/);
 assert.match(html,/Société &lt;A&gt;/);assert.match(html,/Demande &lt;exacte&gt;/);
});
test('only actual documentary evidence links a PDF and the exact page',()=>{
 const html=ui.itemsHtml([item]);assert.match(html,/\/api\/documents\/12\/file#page=3/);
 assert.doesNotMatch(html,/\/api\/documents\/(?:null|0|undefined)/);
 assert.match(html,/Suivi structuré/);assert.match(html,/data-tab="case"/);
});
test('filters distinguish same-year and different-year sequences without losing family identity',()=>{
 const rows=[item,{...item,family_id:'B',company:'Beta',from_type:'DIC',shared_years:['2020'],to_years:['2020'],status:'documented_link'}];
 assert.deepEqual(ui.selectItems(rows,{scope:'shared'}).map(x=>x.family_id),['B']);
 assert.deepEqual(ui.selectItems(rows,{scope:'different'}).map(x=>x.family_id),['A']);
 assert.deepEqual(ui.selectItems(rows,{query:'societe',kind:'RPC'}).map(x=>x.family_id),['A']);
 assert.deepEqual(ui.selectItems(rows,{status:'documented_link'}).map(x=>x.family_id),['B']);
});
