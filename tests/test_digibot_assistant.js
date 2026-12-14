const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const file=__dirname+'/../frontend/js/digibot_assistant.js',a=fs.existsSync(file)?require(file):{};
const ctx={scope_key:'a:A',family_id:'A',company:'ÉLAN',view:'family',years:['2023'],sie:'SIE Rennes',region:'Bretagne',inspector:'Durand',processes:[{type:'CF',years:['2023']}],documents:[{id:10,filename:'Décision.pdf'}],motifs:[{category:'NEXUS',fact:'Motif confirmé',document_ids:[10],pages:'2'}]};
test('local guide stays grounded, keeps every confirmed motif and labels its origin',()=>{
 assert.equal(typeof a.localAnswer,'function');
 const answer=a.localAnswer('motifs de rejet',ctx);
 assert.equal(answer.origin,'local');assert.ok(answer.text.includes('NEXUS'));
 assert.equal(a.localAnswer('motifs', {...ctx,motifs:[]}).text.includes('Aucun motif validé'),true);
 assert.ok(a.localAnswer('voir les pièces',ctx).actions.some(x=>x.kind==='document'&&x.document_id===10));
 assert.ok(a.localAnswer('résumer',{family_ids:['A','B'],portfolio_count:2,filters:{region:'Bretagne'}}).text.includes('2 dossiers'));
});
test('prepared brief is editable text with scope and sources, without raw tracking or auto-validation',()=>{
 const brief=a.buildBrief('Préparer une RPC',ctx);
 assert.ok(brief.includes('2023'));assert.ok(brief.includes('Décision.pdf'));assert.ok(brief.includes('NEXUS'));
 assert.ok(brief.includes('validation humaine'));assert.ok(!brief.includes('source_records'));
});
test('connector responses allow only existing references and read-only navigation actions',()=>{
 const r=a.validateReply({text:'Une réponse <script>',sources:[{document_id:10,page:2},{document_id:999,page:1}],actions:[{kind:'document',document_id:10},{kind:'document',document_id:999},{kind:'family',family_id:'OTHER',tab:'overview'},{kind:'family',family_id:'A',tab:'documents'},{kind:'delete',family_id:'A'},{kind:'route',view:'quality'},{kind:'url',url:'javascript:evil()'}]},ctx);
 assert.equal(r.text,'Une réponse <script>');assert.deepEqual(r.sources,[{document_id:10,page:2}]);
 assert.deepEqual(r.actions,[{kind:'document',document_id:10},{kind:'family',family_id:'A',tab:'documents'}]);
 assert.deepEqual(a.validateReply({text:'Vue portefeuille',actions:[{kind:'family',family_id:'A',tab:'documents'},{kind:'family',family_id:'B',tab:'overview'}]},{family_ids:['A'],documents:[]}).actions,[{kind:'family',family_id:'A',tab:'documents'}]);
 assert.throws(()=>a.validateReply({text:''},ctx));
});
test('a connector request contains only the chosen context and user-approved brief',()=>{
 const p=a.requestPayload([{role:'user',text:'Question'},{role:'assistant',text:'Réponse'}],ctx,'Consigne corrigée');
 assert.equal(p.context.scope_key,ctx.scope_key);assert.equal(p.brief,'Consigne corrigée');assert.equal(p.messages.length,2);
 assert.ok(!('source_records' in p.context));
 assert.equal(a.requestPayload([{role:'assistant',text:'Ancien motif rejeté',stale:true},{role:'user',text:'Question actuelle'}],ctx,'').messages.length,1);
});
test('closing or changing context cancels even a connector which ignores the abort signal',async()=>{
 assert.equal(typeof a.runConnector,'function');
 const controller=new AbortController();let requestedSignal;
 const promise=a.runConnector({send:async(p,{signal})=>{requestedSignal=signal;return new Promise(()=>{})}},{},{signal:controller.signal,timeoutMs:1000});
 controller.abort();await assert.rejects(promise);assert.equal(requestedSignal.aborted,true);
});

test('le brief conserve les extraits et leur statut et relie une citation à sa page connue',()=>{
 const fact={document_id:10,page:2,topic:'Nexus',status:'Passage à qualifier',kind:'Position exprimée',quote:'Le service conteste le calcul présenté.'};
 const c={...ctx,piece_facts:[fact,{...fact,topic:'Calcul'}]};
 const brief=a.buildBrief('Analyser le nexus',c);
 assert.equal(brief.split(fact.quote).length,2);
 assert.match(brief,/Passage à qualifier/);
 assert.deepEqual(a.validateReply({text:'Voir #10 p. 2 et #10 p. 9'},c).sources,[{document_id:10,page:2}]);
 assert.match(a.localAnswer('Quels faits ?',c).text,/Le service conteste/);
});
