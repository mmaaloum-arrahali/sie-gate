const {test}=require('node:test'),assert=require('node:assert/strict');
global.SIEGateMissionBrief=require('../frontend/js/mission_brief.js');
const missions=require('../frontend/js/workspace_missions.js'),comparison=require('../frontend/js/mission_comparison.js');
for(const [name,render] of [['CF/DIC',()=>missions.intakeHtml({mode:'new',procedure:'CF'})],['RPC',()=>missions.rpcHeaderHtml({mode:'new',procedure:'RPC'})]]){
 test(name+' keeps the real form on the left and a separate live companion on the right',()=>{
  const html=render(),form=html.match(/<form\b[\s\S]*?<\/form>/)?.[0];
  assert.match(html,/class="missionLiveWorkspace"/);assert.match(form,/missionLiveForm/);
  assert.doesNotMatch(form,/data-mission-comparison-slot/);
  assert.match(html,/<aside[^>]*missionLiveCompanion[^>]*>[\s\S]*data-mission-comparison-slot/);
  assert.match(html,/data-mission-existing-check/);assert.match(html,/data-mission-live-jump/);
 });
}
test('the activity axis leads assistance while an explicitly chosen territory remains selected',()=>{
 const data={axes:{territory:{total:7,cases:[]},sector:{total:5,cases:[]},cross:{total:2,cases:[]}}};
 assert.equal(comparison.selection(data).axis,'sector');
 assert.equal(comparison.selection(data,'territory').axis,'territory');
 assert.equal(comparison.selection({axes:{territory:{total:4,cases:[]},sector:{total:0,cases:[]}}}).axis,'territory');
});
test('activity and territorial affinity remain explicit rather than guessing from a percentage',()=>{
 const html=comparison.affinityHTML({activity_match:{level:'subactivity',label:'Même sous-activité',value:'62.01Z'},territory_match:{level:'sie',label:'Même SIE',value:'SIE <Nancy>'}});
 assert.match(html,/data-criterion="activity" data-affinity="exact"/);
 assert.match(html,/data-criterion="territory" data-affinity="exact"/);
 assert.match(html,/62\.01Z/);assert.match(html,/SIE &lt;Nancy&gt;/);
 assert.equal(comparison.affinityHTML(null),'');
});
test('the live relevance label follows NAF specificity without presenting the weighted percentage as the priority',()=>{
 const html=comparison.relevanceHTML({score:59,level:'proche',matched:['Sous-activité NAF'],different:['SIE'],activity_match:{level:'subactivity',requested:true},territory_match:{level:'different',requested:true}});
 assert.match(html,/Pertinence forte/);assert.doesNotMatch(html,/59<small>/);assert.match(html,/Sous-activité/);
});
