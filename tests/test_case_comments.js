const {test}=require('node:test'),assert=require('node:assert/strict');
const {consolidate,render}=require('../frontend/js/case_comments.js');
test('4311 and 4902 style histories become one comment retaining the later MED and both correction targets',()=>{
 const base='DIC adressée le 24/06/2024. Réponse du 23/08/2024. Rejet RPC le 18/03/2025. Saisine TA le 19/05/2025.';
 const rows=[{id:4311,family_id:'F',fiscal_years:'2020 2021 2022',comments:base,problematic:'Originalité + dépenses R&D + revenus'},{id:4902,family_id:'F',fiscal_years:'2020 2021 2022',comments:base+'\n04/08/2026 : Réception MED'}];
 const grouped=consolidate(rows);assert.equal(grouped.length,1);assert.equal(grouped[0].rows.length,2);assert.match(grouped[0].comment,/Réception MED/);
 const html=render({id:'F',source_records:rows});assert.equal((html.match(/class="caseCommentCard"/g)||[]).length,1);assert.match(html,/data-source="4311"/);assert.match(html,/data-source="4902"/);assert.match(html,/Originalité/);assert.match(html,/revenus/);
});
test('different years, families, or divergent corrections are never collapsed',()=>{
 const a={id:1,family_id:'F',fiscal_years:'2022',comments:'Same complete history of a claim with enough text for conservative matching.'};
 assert.equal(consolidate([a,{...a,id:2,fiscal_years:'2023'}]).length,2);
 assert.equal(consolidate([a,{...a,id:2,family_id:'G'}]).length,2);
 assert.equal(consolidate([a,{...a,id:2,comments_display:'Different corrected decision date and outcome.'}]).length,2);
});
