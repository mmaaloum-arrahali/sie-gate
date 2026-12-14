const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),file=__dirname+'/../frontend/js/process_atlas.js';
const atlas=fs.existsSync(file)?require(file):{};
const lanes=[{type:'RPC',label:'Réclamation',count:0,observed_count:0,unobserved_count:0,stages:[]},{type:'CF',label:'Contrôle fiscal',count:7,scope_count:10,observed_count:5,unobserved_count:2,stages:[{code:'start',label:'Ouverture',count:5,denominator:7},{code:'proposal',label:'Proposition',count:0,denominator:7},{code:'manual_round',label:'À qualifier',count:2,denominator:7,kind:'to_qualify'}]}];
test('process atlas selects a useful lane without losing an explicit choice',()=>{
 assert.equal(typeof atlas.selectLane,'function');
 assert.equal(atlas.selectLane(lanes,''),'CF');
 assert.equal(atlas.selectLane(lanes,'RPC'),'RPC');
 assert.equal(atlas.selectLane([],'CF'),'');
});
test('lane and observed stage counters remain distinct with exact detail actions',()=>{
 const html=atlas.render({scope_count:10,lanes},'CF');
 assert.match(html,/7 \/ 10/);assert.match(html,/5 \/ 7/);assert.match(html,/2 \/ 7/);
 assert.ok(html.includes('data-bi-subset="observed"'));
 assert.ok(html.includes('data-bi-stage="start"'));
 assert.ok(html.includes('data-bi-stage="proposal"'));
 assert.ok(html.includes('data-bi-stage="manual_round"'));
 assert.ok(html.includes('Pas de trace'));
});
test('each procedural lane has a labelled tab and one visible panel',()=>{
 const html=atlas.render({scope_count:10,lanes},'CF');
 assert.equal((html.match(/role="tab"/g)||[]).length,2);
 assert.equal((html.match(/role="tabpanel"/g)||[]).length,2);
 assert.equal((html.match(/role="tabpanel"[^>]* hidden/g)||[]).length,1);
});
test('empty lanes and hostile labels do not create spurious stages or markup',()=>{
 const html=atlas.render({lanes:[{type:'X',label:'<script>',count:0,stages:[]}]});
 assert.ok(!html.includes('<script>'));
 assert.ok(html.includes('Aucun jalon'));
 assert.ok(!html.includes('NaN'));
 assert.equal(atlas.render(null),'');
});
