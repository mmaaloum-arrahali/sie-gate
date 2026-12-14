const assert=require('node:assert/strict');
const {test}=require('node:test');
const workspace=require('../frontend/js/module_workspace.js');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');

test('procedure finance links open the exact annual decision section without repeating amounts',()=>{
 const html=workspace.threadFinanceLinks({}, {years:['2021','2023','2021']});
 assert.equal((html.match(/data-module-year="2021"/g)||[]).length,1);
 assert.match(html,/data-tab="decisions"[^>]*data-module-year="2023"/);
 assert.doesNotMatch(html,/<table|€|Montant accepté/);
});

test('an unqualified procedure keeps an annual navigation path without inventing a fiscal year',()=>{
 const html=workspace.threadFinanceLinks({}, {years:[]});
 assert.match(html,/data-tab="decisions"/);
 assert.doesNotMatch(html,/data-module-year=/);
});

test('motif evidence links use only documents explicitly attached to its source case',()=>{
 const f={documents:[{id:7,case_id:'PIECE_A',filename:'Décision "7".pdf'},{id:8,case_id:'PIECE_B',filename:'Autre.pdf'}]};
 const html=workspace.motifEvidenceLinks(f,{case_id:'PIECE_A',fiscal_years:'2023'});
 assert.match(html,/data-module-document="7"/);
 assert.match(html,/Décision &quot;7&quot;\.pdf/);
 assert.doesNotMatch(html,/data-module-document="8"/);
});

test('a motif without a linked document goes to source qualification and never fabricates proof',()=>{
 const html=workspace.motifEvidenceLinks({documents:[{id:7,case_id:'A'}]},{case_id:'B'});
 assert.match(html,/data-tab="documents"/);
 assert.match(html,/Source à rapprocher/);
 assert.doesNotMatch(html,/data-module-document=/);
});

test('annual and quality destinations survive core tab aliases and invalid destinations stay safe',()=>{
 for(const [input,want] of [['finance','decisions'],['process','case'],['decisions','decisions'],['quality','quality'],['untrusted','overview']]){
  assert.equal(workspace.resolveTab(input),want);
 }
});

test('document targets reject nonpositive or malformed identifiers',()=>{
 for(const id of ['',null,0,-1,'7bad','<script>'])assert.equal(workspace.documentTarget(id),'');
 assert.equal(workspace.documentTarget('7'),'module-document-7');
});

test('CIR and CII context requires both explicit related devices and an actual fiscal-control procedure',()=>{
 assert.equal(workspace.cfContext({cf_related_devices:['CIR','CII'],journeys:{processes:[{type:'DIC'}]}}),'');
 assert.equal(workspace.cfContext({journeys:{processes:[{type:'CF'}]}}),'');
 const html=workspace.cfContext({cf_related_devices:['CIR','CII'],journeys:{processes:[{type:'CF'}]}});
 assert.match(html,/CF couvrant également le CIR\/CII/);
 assert.doesNotMatch(html,/<button|data-action|data-device/);
});

test('an annual cell links to its exact procedure, validated document and actual tracker source',()=>{
 const listeners=[],detail={innerHTML:''};
 const context={console,esc:x=>String(x),enc:encodeURIComponent,state:{currentFamily:'A'},document:{addEventListener(type,fn){if(type==='click')listeners.push(fn)},querySelector(){return null}},IPBox:{extend(name,impl){context[name]=(...args)=>impl(()=>{},...args)}}};
 context.window=context;
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/js/annual_matrix.js'),'utf8'),context);
 context.renderFamilyModal({id:'A',documents:[{id:7,case_id:'CF_2023',filename:'CF source.pdf'},{id:8,case_id:'RPC_2021',filename:'Unrelated.pdf'}]});
 const host={__annualData:{'2023':[{type:'CF',status:'confirmed',case_ids:['CF_2023'],source_record_ids:[42],event_ids:[3]}]},querySelector(){return detail},querySelectorAll(){return []}};
 const cell={dataset:{ihAnnualYear:'2023',ihAnnualType:'CF'},closest(){return host}};
 const event={target:{closest(selector){return selector==='[data-ih-annual-year][data-ih-annual-type]'?cell:null}},preventDefault(){},stopPropagation(){}};
 listeners.forEach(listener=>listener(event));
 assert.match(detail.innerHTML,/data-module-procedure="CF"/);
 assert.match(detail.innerHTML,/data-module-year="2023"/);
 assert.match(detail.innerHTML,/data-module-document="7"/);
 assert.match(detail.innerHTML,/data-action="timeline-open-source" data-id="42"/);
 assert.doesNotMatch(detail.innerHTML,/Unrelated\.pdf|data-module-document="8"/);
});

test('la frise trie les dates, regroupe les répétitions et indique les étapes intermédiaires',()=>{
 const {timelinePreview}=require('../frontend/js/module_workspace.js');
 const dates=['05','02','01','04','03','01'];
 const html=timelinePreview([{events:dates.map(d=>({event_date:'2025-01-'+d,stage_label:'Étape '+d}))}]);
 assert.match(html,/01\/01\/2025.*\+2 jalons.*04\/01\/2025.*05\/01\/2025/);
 assert.equal(timelinePreview([{events:[{stage_label:'Sans date'}]}]),'');
});
