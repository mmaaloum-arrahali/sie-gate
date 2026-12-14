const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const path=__dirname+'/../frontend/js/rejection_motifs.js',view=fs.existsSync(path)?require(path):{};
const observations=[
 {id:1,case_id:'RPC23',category:'R&D éligible',submotive:'Travaux',fact:'Travaux insuffisants',rejection_axis:'Technique',pages:'2',navigation:{group:'R&D et lien dépenses-actif'},documents:[{id:7,filename:'Décision.pdf',role:'evidence'}]},
 {id:2,case_id:'RPC23',category:'Originalité / droit d’auteur',submotive:'Architecture',fact:'Originalité non démontrée',rejection_axis:'Technique',pages:'3',navigation:{group:'Originalité / droit d’auteur'},documents:[{id:7,filename:'Décision.pdf',role:'evidence'}]},
 {id:3,case_id:'RPC23',category:'Ventilation des revenus',fact:'Ventilation absente',rejection_axis:'Financier',navigation:{group:'Revenus de concession et ventilation'},documents:[{id:7,filename:'Décision.pdf',role:'evidence'}]},
 {id:4,case_id:'RPC23',category:'Justificatifs / traçabilité',fact:'L’originalité <script> et la ventilation ne sont pas démontrées.',rejection_axis:'À qualifier',navigation:{group:'Justificatifs — originalité ; revenus',families:['Technique','Financier']},documents:[{id:8,filename:'Contexte.pdf',role:'context'}],evidence_id:40},
];
const data={family_id:'A',rejection_motifs:{observation_count:4,observation_ids:[1,2,3,4],observations,source_count:1}};

test('multiple same-axis grounds remain distinct and a mixed fact is counted once',()=>{
 assert.equal(typeof view.model,'function');const m=view.model(data);
 assert.equal(m.observation_count,4);assert.equal(m.axis_count,2);assert.equal(m.unqualified_count,1);
 assert.deepEqual(m.axes.map(x=>[x.axis,x.observation_count]),[['Technique',2],['Financier',1],['À qualifier',1]]);
 assert.deepEqual(m.observation_ids,[1,2,3,4]);assert.equal(m.source_count,1);
 assert.deepEqual(m.source_document_ids,[7]);assert.deepEqual(m.context_document_ids,[8]);
});

test('summary cannot inflate observation totals with duplicates, draft rows, or tracker hints',()=>{
 const m=view.model({observations:[...observations,observations[0],{id:5,category:'Formel',human_status:'draft'},{id:6,category:'Nexus',human_status:''},{category:'Nexus',source:'tracker'}],observation_count:900});
 assert.equal(m.observation_count,4);assert.equal(m.axes[0].observation_count,2);
 assert.equal(view.model({observations:'invalid'}).observation_count,0);
 assert.equal(view.model(null).observation_count,0);
});

test('compact view exposes every ground in an expandable accessible list',()=>{
 const h=view.compactHTML(data);
 assert.match(h,/<details/);assert.match(h,/<summary/);assert.match(h,/4 observations/);
 for(const id of [1,2,3,4])assert.match(h,new RegExp('data-rejection-motif-id="'+id+'"'));
 assert.match(h,/Architecture/);assert.match(h,/Ventilation absente/);
 assert.doesNotMatch(h,/dominant/i);
});

test('details retain source and correction identity while separating contextual documents',()=>{
 const h=view.detailsHTML(data,{familyId:'A'});
 assert.match(h,/data-action="edit-motif" data-id="4" data-family="A"/);
 assert.match(h,/href="\/api\/documents\/7\/file"/);
 assert.match(h,/Contexte[^<]*·[^<]*Contexte.pdf/);
 assert.match(h,/Observation #4/);assert.match(h,/proposition #40/);
 assert.match(h,/Pages[^<]*2/);assert.match(h,/Travaux insuffisants/);
 assert.match(h,/&lt;script&gt;/);assert.doesNotMatch(h,/<script>/);
 assert.match(h,/À qualifier/);
});

test('links are rebuilt from numeric source IDs and every user field is escaped',()=>{
 const h=view.detailsHTML({observations:[{...observations[0],case_id:'<img>',documents:[{id:'javascript:alert(1)',url:'javascript:alert(1)',filename:'bad'},{id:7,url:'javascript:alert(1)',filename:'<svg onload=x>'}]}]},{familyId:'A" onclick="x'});
 assert.doesNotMatch(h,/javascript:|<svg|<img|onclick="x/);
 assert.match(h,/href="\/api\/documents\/7\/file"/);assert.match(h,/&lt;svg/);
});

test('no documented grounds yields an explicit empty state without a fabricated axis',()=>{
 const h=view.compactHTML({rejection_motifs:{observations:[]}});
 assert.match(h,/Aucun motif/);assert.doesNotMatch(h,/Technique|Financier|data-rejection-motif-id/);
});

test('comparable document references keep their context role without a precise attachment',()=>{
 const value={documents:[{id:7,filename:'Dossier.pdf'}],rejection_motifs:{observations:[{id:10,category:'R&D',document_ids:[7],document_link_basis:'case_context'}]}};
 const m=view.model(value);assert.equal(m.observation_count,1);assert.equal(m.source_count,0);assert.deepEqual(m.context_document_ids,[7]);
 assert.match(view.detailsHTML(value),/Contexte · Dossier.pdf/);
});
