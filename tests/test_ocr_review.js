const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),file=__dirname+'/../frontend/js/ocr_review.js';
const review=fs.existsSync(file)?require(file):{};
test('reading coverage exposes weak pages without calling them business validation',()=>{
 const html=review.qualityHtml({extraction_quality:{page_count:3,pages_with_text:2,review_pages:[2],pages:[{page:2,mode:'ocr',confidence:.52,characters:10,needs_review:true}]}});
 assert.ok(html.includes('2 / 3'));assert.ok(html.includes('52'));assert.ok(html.includes('Page 2'));
 assert.ok(!html.includes('validé'));
});
test('field sources keep escaped exact passages and open the original page',()=>{
 const html=review.sourcesHtml({sources:[{page:3,passage:'SIE <Nancy>'}]},9,(did,page)=>`source-${did}-${page}`);
 assert.ok(html.includes('source-9-3'));assert.ok(html.includes('&lt;Nancy&gt;'));assert.ok(!html.includes('<Nancy>'));
 assert.equal(review.qualityHtml({}),'');
});
test('all financial candidates remain visible with their page and an existing dossier correction route',()=>{
 const html=review.financialHtml({financial_candidates:[{amount:123456.78,fiscal_year:'',page:2,label:'Restitution',passage:'Restitution <à lire>'}]},9,'F',()=>'<button>Page 2</button>');
 assert.ok(html.includes('123'));assert.ok(html.includes('Exercice à qualifier'));
 assert.ok(html.includes('Page 2'));assert.ok(html.includes('data-tab="decisions"'));
 assert.ok(!html.includes('<à lire>'));
});
test('rereading is explicit and only offered for unreviewed analyses',()=>{
 assert.ok(review.retryHtml({document_id:9,review_status:'auto',can_reread:true}).includes('retry-document-analysis'));
 assert.equal(review.retryHtml({document_id:9,review_status:'auto'}),'');
 assert.equal(review.retryHtml({document_id:9,review_status:'human_reviewed'}),'');
 assert.equal(review.retryHtml({document_id:9,review_status:'auto',validation_pack:{info_proposals:[{status:'human_reviewed'}]}}),'');
});
test('duplicate detections of the same monetary nature are displayed once',()=>{
 const html=review.financialHtml({financial_candidates:[{page:1,amount:123,kind:'is_gain_claimed',passage:'Long passage'},{page:1,amount:123,kind:'is_gain_claimed',passage:'passage'}]},9,'F',()=>'<button>Page</button>');
 assert.equal((html.match(/<article>/g)||[]).length,1);assert.ok(html.includes('Long passage'));
});
