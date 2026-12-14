const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const read=name=>fs.readFileSync(path.join(__dirname,'../frontend/js/',name),'utf8');
const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const sources=[
 {motive_id:11,id:11,family_id:'F1',company:'Source <client>',source_category:'R&D éligible',fact:'Démarche de R&D non démontrée.',pages:'p.4',documents:[1,2,3,4].map(id=>({id,filename:'Pièce '+id})),fiscal_years:['2023'],navigation_families:['Technique'],display_label:'R&D éligible'},
 {motive_id:12,id:12,family_id:'F1',company:'Source <client>',source_category:'Nexus / lien dépenses-actif',fact:'Lien des dépenses à l’actif absent.',pages:'p.5',documents:[{id:5,filename:'Nexus.pdf'}],fiscal_years:['2023'],navigation_families:['Technique'],display_label:'Nexus / lien dépenses-actif'},
 {motive_id:13,id:13,family_id:'F1',company:'Source <client>',source_category:'Justificatifs / traçabilité',fact:'Contrats de concession absents.',pages:'p.6',documents:[],fiscal_years:['2023'],navigation_families:['Financier'],display_label:'Justificatifs — revenus de concession'},
];
const technical={theme:'R&D et lien dépenses-actif',families:['Technique'],support_families:1,observations:2,evidence:sources.slice(0,2)};
const financial={theme:'Justificatifs — revenus de concession',families:['Financier'],support_families:1,observations:1,evidence:[sources[2]]};
const data={summary:{},insights:[technical,financial],navigation_families:[{family:'Technique',support_families:1,groups:[technical]},{family:'Financier',support_families:1,groups:[financial]},{family:'Procédural',support_families:0,groups:[]}],motif_navigation:[{family:'Technique',support_families:1,groups:[{label:technical.theme,count:1}]},{family:'Financier',support_families:1,groups:[{label:financial.theme,count:1}]},{family:'Procédural',support_families:0,groups:[]}],families:[{family_id:'F1',company:'Source <client>',motif_evidence:sources}],heatmap_axes:{},top_motifs:[{label:technical.theme,count:1}]};
function base(view){
 const listeners={},content={innerHTML:'',querySelector:()=>null},calls=[];
 const context={console,URLSearchParams,state:{view,biLens:'motifs',biFilters:{region:'Occitanie',year:'2023',sie:'Service'}},esc,fmt:x=>String(x),renderLearning(){},toast(){},
  $:()=>content,document:{querySelector:selector=>selector==='#content'?content:null,addEventListener(type,fn){(listeners[type]??=[]).push(fn)}},addEventListener(){},
  API:{profile:()=>({role:'manager'}),call(url){calls.push(url);return Promise.resolve(data)}},IPBox:{extend(name,fn){if(name==='renderLearning')context[name]=fn}}};context.window=context;
 return {context,content,calls,click:async(dataset,selector)=>{const button={dataset};for(const fn of listeners.click||[])await fn({target:{closest:q=>q===selector?button:null},preventDefault(){},stopPropagation(){}})}};
}
function biHarness(){
 const h=base('bi');vm.runInNewContext(read('bi.js'),h.context);
 for(const name of ['pageHead','biFiltersHtml','biKpis','biDetailedNumbers','biSmartRules','biQualification','biPostureTable'])h.context[name]=()=>'';
 h.context.renderBI=async()=>{h.calls.push('refresh')};return h;
}
test('BI keeps the three nature groups and canonical subjects alongside the new regional and sector comparison',()=>{
 const h=biHarness();h.context.renderBIBody(data);const html=h.content.innerHTML;
 assert.match(html,/data-bi-motif-sources/);assert.match(html,/data-matrix-family="F1"/);assert.match(html,/Voir les observations/);
 for(const name of ['Technique','Financier','Procédural'])assert.match(html,new RegExp('data-motif-family="'+name+'"'));
 assert.match(html,/data-action="bi-rejection-dimension" data-dimension="regions"/);
 assert.match(html,/data-action="bi-rejection-dimension" data-dimension="sectors"/);
 assert.match(html,/data-action="bi-filter-motif" data-value="R&amp;D et lien dépenses-actif"/);
 assert.match(html,/data-action="bi-filter-axis" data-value="Technique \/ éligibilité"/);
});
test('BI family selection keeps the current territory and year while clearing a stale subtheme',async()=>{
 const h=biHarness();h.context.state.biFilters.motif='Ancien motif';
 await h.click({action:'bi-filter-axis',value:'Financier / valorisation'},'[data-action]');
 assert.equal(h.context.state.biFilters.axis,'Financier / valorisation');assert.equal(h.context.state.biFilters.motif,'');
 assert.equal(h.context.state.biFilters.region,'Occitanie');assert.equal(h.context.state.biFilters.year,'2023');assert.equal(h.calls.length,1);
});
test('BI source drilldown keeps each original observation editable and every linked document',()=>{
 const h=biHarness();h.context.renderBIBody(data);const html=h.content.innerHTML;
 for(const id of [11,12,13])assert.match(html,new RegExp('data-action="edit-motif" data-id="'+id+'" data-family="F1"'));
 assert.match(html,/R&amp;D éligible/);assert.match(html,/Nexus \/ lien dépenses-actif/);assert.match(html,/Justificatifs — revenus de concession/);
 assert.match(html,/Source &lt;client&gt;/);assert.match(html,/p\.6/);for(const id of [1,2,3,4,5])assert.match(html,new RegExp('/api/documents/'+id+'/file'));
});
test('learning groups the current view under three families while preserving source sublabels and edits',async()=>{
 const h=base('learning');vm.runInNewContext(read('learning_hub.js'),h.context);await h.context.renderLearning();
 await h.click({ihAction:'mode',ihValue:'motifs'},'[data-ih-action]');const html=h.content.innerHTML;
 for(const name of ['Technique','Financier','Procédural'])assert.match(html,new RegExp('data-motif-family="'+name+'"'));
 assert.match(html,/R&amp;D et lien dépenses-actif/);assert.match(html,/R&amp;D éligible/);assert.match(html,/Nexus \/ lien dépenses-actif/);
 assert.match(html,/Justificatifs — revenus de concession/);assert.match(html,/data-action="edit-motif" data-id="13" data-family="F1"/);
 assert.match(html,/\/api\/documents\/4\/file/);
});
test('learning family selection is local and keeps access to the other families',async()=>{
 const h=base('learning');vm.runInNewContext(read('learning_hub.js'),h.context);await h.context.renderLearning();
 await h.click({ihAction:'mode',ihValue:'motifs'},'[data-ih-action]');await h.click({ihAction:'family',ihValue:'Financier'},'[data-ih-action]');
 assert.match(h.content.innerHTML,/data-action="edit-motif" data-id="13"/);assert.doesNotMatch(h.content.innerHTML,/data-action="edit-motif" data-id="11"/);assert.equal(h.calls.length,1);
 await h.click({ihAction:'family',ihValue:'Financier'},'[data-ih-action]');assert.match(h.content.innerHTML,/data-action="edit-motif" data-id="11"/);
});
