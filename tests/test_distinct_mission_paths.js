const {test}=require('node:test'),assert=require('node:assert/strict');
global.SIEGateMissionBrief=require('../frontend/js/mission_brief.js');
const missions=require('../frontend/js/workspace_missions.js'),brief=global.SIEGateMissionBrief;
test('CF/DIC starts from the received questions and correspondence before relevant precedents',()=>{
 const html=missions.intakeHtml({mode:'new',procedure:'DIC',summary:'Justifier le lien des dépenses',files:[]});
 assert.match(html,/Questions de l’administration/);
 assert.ok(html.indexOf('name="summary"')<html.indexOf('data-mission-comparison-slot'));
 assert.ok(html.indexOf('name="files"')<html.indexOf('data-mission-comparison-slot'));
 assert.match(html,/Réponse en préparation/);
});
test('the proactive route chooses a claim or advice request and asks for its objective',()=>{
 const html=missions.rpcHeaderHtml({mode:'new',procedure:'RESCRIT'});
 assert.match(html,/data-rpc-intent="RPC"/);assert.match(html,/data-rpc-intent="RESCRIT"/);
 assert.match(html,/Objet de la demande/);assert.doesNotMatch(html,/Questions de l’administration/);
 assert.ok(html.indexOf('name="summary"')<html.indexOf('data-mission-comparison-slot'));
});
test('advice preparation stays a distinct non-filed process and keeps questions/response as content only',()=>{
 const advice=brief.payload({request_id:'request1234',mode:'new',company:'Client',procedure:'RESCRIT',fiscal_years:'2023',summary:'Éligibilité du logiciel'});
 assert.equal(advice.stage_code,'rescrit_preparation');assert.equal(advice.procedure,'RESCRIT');
 const control=brief.payload({request_id:'request5678',procedure:'DIC',summary:'Question AF',response_plan:'Pièces à rassembler'});
 assert.match(control.summary,/Question AF/);assert.match(control.summary,/Pièces à rassembler/);
});
