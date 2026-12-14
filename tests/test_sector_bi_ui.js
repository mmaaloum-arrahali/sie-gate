const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const file=path.join(__dirname,'../frontend/js/sector_bi.js');
const ui=fs.existsSync(file)?require(file):{};

test('preview keeps complete sector labels in a visible legend and opens NAF composition',()=>{
 const sample={sector_bi:{summary:{families:1,sectors:1},sectors:[{key:'NAFRev2:62',code:'62',version:'NAFRev2',label:'Programmation, conseil et autres activités informatiques',families:1,family_ids:['x'],activities:[]}]}};
 const html=ui.previewHTML(sample);
 assert.match(html,/biSectorLegend/);
 assert.match(html,/data-action="bi-sector-composition" data-sector="NAFRev2:62"/);
 assert.match(html,/Programmation, conseil et autres activités informatiques/);
 assert.match(html,/biSectorIcon/);
});

test('composition shows full NAF codes, designations and only the corresponding dossiers',()=>{
 assert.equal(typeof ui.compositionHTML,'function');
 const html=ui.compositionHTML(data,'NAFRev2:58');
 assert.match(html,/58\.29C/);assert.match(html,/Édition de logiciels applicatifs/);
 assert.match(html,/Alpha &lt;script&gt;/);assert.match(html,/Gamma/);
 assert.ok(!html.includes('<h3>Beta</h3>'));
 assert.match(html,/2 dossiers/);
 const unknown=ui.compositionHTML(data,'__unclassified__');
 assert.match(unknown,/Sans activité/);assert.ok(!unknown.includes('Alpha &lt;script&gt;'));
});
const data={filters:{},families:[
 {family_id:'A&1',company:'Alpha <script>',activity:'Édition',region:'Nord',motif_evidence:[{id:11,display_label:'Originalité',fact:'Fait <source>',pages:'2',documents:[{id:71,filename:'preuve <1>.pdf'}]},{id:12,display_label:'Revenus',fact:'Assiette',documents:[]}]},
 {family_id:'B',company:'Beta',activity:'Industrie',region:'Sud',motif_evidence:[{id:13,display_label:'Option'}]},
 {family_id:'C',company:'Gamma',region:'Nord',motif_evidence:[]},
 {family_id:'U',company:'Sans activité',region:'Sud',motif_evidence:[]}
],sector_bi:{summary:{families:4,classified:3,unclassified:1,sectors:2},sectors:[
 {key:'NAFRev2:58',code:'58',version:'NAFRev2',label:'Édition <logiciels>',families:2,family_ids:['A&1','C'],documented_families:1,activities:[{key:'NAFRev2:58.29C',code:'58.29C',label:'Édition de logiciels applicatifs',families:2,family_ids:['A&1','C']}],regions:[{region:'Nord',families:2,family_ids:['A&1','C']}]},
 {key:'NAFRev2:25',code:'25',version:'NAFRev2',label:'Fabrication',families:1,family_ids:['B'],activities:[],regions:[{region:'Sud',families:1,family_ids:['B']}]}
],unclassified_family_ids:['U']},rejection_region_matrix:{summary:{technical:1,financial:1,procedural:1,unassigned:1,total:4,classified:3,families:2},rows:[
 {region:'Nord',technical:1,financial:1,procedural:0,unassigned:0,total:2,technical_motif_ids:[11],financial_motif_ids:[12],procedural_motif_ids:[],unassigned_motif_ids:[],technical_family_ids:['A&1'],financial_family_ids:['A&1'],procedural_family_ids:[],unassigned_family_ids:[]},
 {region:'Sud',technical:0,financial:0,procedural:1,unassigned:1,total:2,technical_motif_ids:[],financial_motif_ids:[],procedural_motif_ids:[13],unassigned_motif_ids:[14],technical_family_ids:[],financial_family_ids:[],procedural_family_ids:['B'],unassigned_family_ids:['B']}
]}};

test('visual module exposes pure renderers without an application runtime',()=>{
 for(const key of ['html','matrixHTML','previewHTML','drilldownHTML','model','sectorTiles'])assert.equal(typeof ui[key],'function',key);
 const context={};vm.runInNewContext(fs.readFileSync(file,'utf8'),context);assert.equal(typeof context.SIEGateSectorBI.html,'function');
});
test('sector areas follow dossier proportions including the exact unknown queue',()=>{
 const tiles=ui.sectorTiles(data),area=tiles.reduce((s,t)=>s+t.width*t.height,0);
 assert.ok(Math.abs(area-10000)<1e-7);
 for(const tile of tiles){assert.ok(Math.abs(tile.width*tile.height/10000-tile.families/4)<1e-7);assert.ok(tile.x>=0&&tile.y>=0&&tile.x+tile.width<=100.00001&&tile.y+tile.height<=100.00001)}
 assert.deepEqual(tiles.find(t=>t.key==='__unclassified__').family_ids,['U']);
 assert.equal(ui.model(data).summary.classified,3);
 assert.equal(ui.model(data).summary.families,4);
});
test('sector color and filtering identity remain stable when ranks change',()=>{
 const changed=structuredClone(data);changed.sector_bi.sectors.reverse();
 for(const original of ui.sectorTiles(data))assert.equal(ui.sectorTiles(changed).find(t=>t.key===original.key).color,original.color);
 const html=ui.html(data);
 assert.match(html,/data-action="bi-sector-select" data-sector="NAFRev2:58"/);
 assert.match(html,/data-action="bi-sector-dossiers" data-sector="__unclassified__"/);
 assert.match(html,/2 dossiers · 50/);
 assert.match(html,/Édition &lt;logiciels&gt;/);
 assert.ok(!html.includes('<script>'));
 assert.match(html,/NAFRev2 · 58/);
});
test('sector details retain full activity labels and real region counts',()=>{
 const html=ui.html(data);
 assert.match(html,/Édition de logiciels applicatifs/);
 assert.match(html,/58\.29C/);
 assert.match(html,/data-sector="NAFRev2:58" data-region="Nord"/);
 assert.match(html,/Nord : 2 dossiers/);
 const unknown=ui.html({families:[{family_id:'U'}],sector_bi:{summary:{families:1,classified:0,unclassified:1,sectors:0},sectors:[],unclassified_family_ids:['U']}});
 assert.match(unknown,/Activité à qualifier/);assert.ok(!unknown.includes('NAFRev2 · 0'));
});
test('matrix counts exclusive observations and keeps overlapping dossier support distinct',()=>{
 const html=ui.matrixHTML(data);
 for(const axis of ['Technique','Financier','Procédural'])assert.ok(html.includes('data-axis="'+axis+'"'));
 assert.match(html,/data-region="Nord" data-axis="Technique"/);
 assert.match(html,/1 dossier · 1 motif/);
 assert.match(html,/Un motif appartient à un seul axe/);
 assert.match(html,/plusieurs axes/);
 assert.match(html,/À qualifier/);
 assert.match(html,/data-region="Sud" data-axis="À qualifier"/);
 assert.match(html,/4 motifs/);
 assert.ok(!html.includes('100 %'));
});
test('source drilldown filters exact motifs, retains real IDs, and escapes evidence',()=>{
 const html=ui.drilldownHTML(data,{title:'Nord <Technique>',family_ids:['A&1'],motif_ids:[11]});
 assert.match(html,/Nord &lt;Technique&gt;/);
 assert.match(html,/Alpha &lt;script&gt;/);
 assert.match(html,/Fait &lt;source&gt;/);
 assert.match(html,/data-action="edit-motif" data-id="11" data-family="A&amp;1"/);
 assert.match(html,/href="\/api\/documents\/71\/file"/);
 assert.match(html,/preuve &lt;1&gt;\.pdf/);
 assert.ok(!html.includes('Assiette'));assert.ok(!html.includes('Beta'));
});
test('empty selections never expand to unrelated families or invent absent motifs',()=>{
 assert.match(ui.drilldownHTML(data,{family_ids:[],motif_ids:[]}),/Aucun dossier/);
 assert.ok(!ui.drilldownHTML(data,{family_ids:['A&1'],motif_ids:[999]}).includes('Fait &lt;source&gt;'));
 assert.match(ui.html({}),/Aucun secteur/);
 assert.match(ui.matrixHTML({}),/Aucun motif/);
 assert.ok(!ui.html({}).includes('NaN'));
});
test('overview preview has its own header and explicit full sector view action',()=>{
 const html=ui.previewHTML(data);
 assert.match(html,/<h3>Secteurs d’activité<\/h3>/);
 assert.match(html,/data-action="bi-lens" data-lens="sectors"/);
});
test('sector rejection cells preserve exact sector keys including unknown activity',()=>{
 const d=structuredClone(data);
 d.rejection_sector_matrix={summary:d.rejection_region_matrix.summary,rows:d.rejection_region_matrix.rows.map((r,i)=>({...r,key:i?'__unclassified__':'NAFRev2:58',label:i?'Activité à qualifier':'Édition <logiciels>'}))};
 const html=ui.sectorMatrixHTML(d);
 assert.match(html,/data-action="bi-sector-rejection-cell" data-sector="NAFRev2:58" data-axis="Technique"/);
 assert.match(html,/data-action="bi-sector-rejection-cell" data-sector="__unclassified__" data-axis="À qualifier"/);
 assert.match(html,/Édition &lt;logiciels&gt;/);
 assert.ok(!html.includes('data-action="bi-rejection-cell"'));
 assert.ok(!html.includes('data-region="undefined"'));
 assert.match(html,/4 motifs/);
});
test('dossier drilldown renders official structured activity metadata as readable text',()=>{
 const d=structuredClone(data);d.families[0].activity={label:'Édition <applicatifs>',code:'58.29C',version:'NAFRev2'};
 const html=ui.drilldownHTML(d,{family_ids:['A&1']});
 assert.match(html,/Édition &lt;applicatifs&gt;/);assert.match(html,/58\.29C/);assert.match(html,/NAFRev2/);
 assert.ok(!html.includes('[object Object]'));
});
