const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
function harness(lens='territories'){
 const content={innerHTML:''},listeners={},modals=[],calls=[];
 const data={families:[{family_id:'F1',company:'Alpha',activity:{version:'NAFRev2',division:'62',code:'62.01Z'},motif_evidence:[{id:1,rejection_axis:'Technique'},{id:2,rejection_axis:'Financier'}]}],
  rejection_region_matrix:{rows:[{region:'Grand Est',technical_motif_ids:[1],technical_family_ids:['F1'],financial_motif_ids:[2],financial_family_ids:['F1']}]},
  rejection_sector_matrix:{rows:[{key:'NAFRev2:62',label:'Informatique',financial_motif_ids:[2],financial_family_ids:['F1']}]}};
 const context={API:{profile:()=>({role:'manager'})},console,URLSearchParams,state:{view:'bi',biLens:lens,biFilters:{region:'Grand Est',year:'2023',procedure:'RPC',sector:'',activity:'',naf_version:''},biData:data},
  esc:x=>String(x??''),fmt:x=>String(x??0),$:(selector)=>selector==='#content'?content:null,
  document:{querySelector:()=>null,addEventListener(type,fn){(listeners[type]??=[]).push(fn)}},IPBox:{extend(){}},
  modal:(html)=>modals.push(html),SIEGateSectorBI:{html:()=>'<div>SECTOR_VIEW</div>',previewHTML:()=>'<div>SECTOR_PREVIEW</div>',matrixHTML:()=>'<div>REGION_MATRIX</div>',sectorMatrixHTML:()=>'<div>SECTOR_MATRIX</div>',drilldownHTML:(d,options)=>JSON.stringify(options)},
  mountSieTerritoryMap:async()=>{},mountActorExplorer:async()=>{}};
 context.window=context;vm.runInNewContext(fs.readFileSync(__dirname+'/../frontend/js/bi.js','utf8'),context);
 for(const key of ['pageHead','biKpis','biDetailedNumbers','biSmartRules','biQualification','biPostureTable','biIntegratedMap','sieLookupPanel','biVisualSummary'])context[key]=()=>'';
 context.renderBI=async()=>calls.push({...context.state.biFilters});
 return {context,data,content,modals,calls,
  async click(dataset){for(const fn of listeners.click||[])await fn({target:{closest:selector=>selector==='[data-action]'?{dataset}:null}})},
  async change(key,value){const field={dataset:{biFilter:key},value};for(const fn of listeners.change||[])await fn({target:{closest:()=>field}})}};
}

test('a missing amount remains distinct from a recorded zero',()=>{
 const {biMoneyShort}=harness().context;
 for(const value of [null,undefined,'',' ',NaN])assert.equal(biMoneyShort(value),'Non renseigné');
 assert.equal(biMoneyShort(0),'0 €');
 assert.equal(biMoneyShort(-12000000),'-12 M€');
});

test('the overview offers sector BI and keeps Lecture visuelle in objections only',()=>{
 const h=harness();h.context.renderBIBody(h.data);
 assert.match(h.content.innerHTML,/SECTOR_PREVIEW/);assert.match(h.content.innerHTML,/data-lens="sectors"/);
 assert.doesNotMatch(h.content.innerHTML,/Lecture visuelle/);
 h.context.state.biLens='motifs';h.context.renderBIBody(h.data);
 assert.match(h.content.innerHTML,/Lecture visuelle/);assert.match(h.content.innerHTML,/REGION_MATRIX/);
});

test('sector composition opens without changing filters and explicit apply preserves the fiscal scope',async()=>{
 const h=harness();h.context.SIEGateSectorBI.compositionHTML=(data,key)=>'NAF_COMPOSITION:'+key;
 let closed=0;h.context.closeModal=()=>closed++;
 const original=JSON.stringify(h.context.state.biFilters);
 await h.click({action:'bi-sector-composition',sector:'NAFRev2:62'});
 assert.equal(h.modals[0],'NAF_COMPOSITION:NAFRev2:62');
 assert.equal(JSON.stringify(h.context.state.biFilters),original);assert.equal(h.calls.length,0);
 await h.click({action:'bi-sector-apply',sector:'NAFRev2:62'});
 assert.equal(closed,1);
 assert.equal(h.calls.length,1);assert.equal(h.calls[0].sector,'NAFRev2:62');
 assert.equal(h.calls[0].region,'Grand Est');assert.equal(h.calls[0].year,'2023');assert.equal(h.calls[0].procedure,'RPC');
});

test('the sector lens and the sector rejection dimension use their respective BI projections',()=>{
 const h=harness('sectors');h.context.renderBIBody(h.data);assert.match(h.content.innerHTML,/SECTOR_VIEW/);
 h.context.state.biLens='motifs';h.context.state.biMotifView='sectors';h.context.renderBIBody(h.data);
 assert.match(h.content.innerHTML,/SECTOR_MATRIX/);
});

test('sectors and objections focus on the visual and retain financial indicators in the financial disclosure',()=>{
 for(const lens of ['sectors','motifs']){
  const h=harness(lens);h.context.biKpis=()=>'<div>FINANCIAL_INDICATORS</div>';h.context.renderBIBody(h.data);
  const html=h.content.innerHTML;
  assert.ok(html.indexOf('FINANCIAL_INDICATORS')>html.indexOf('class="biFinancialDeepDive"'));
  assert.ok(html.indexOf(lens==='sectors'?'SECTOR_VIEW':'REGION_MATRIX')<html.indexOf('class="biFinancialDeepDive"'));
 }
 const h=harness();h.context.biKpis=()=>'<div>FINANCIAL_INDICATORS</div>';h.context.renderBIBody(h.data);
 assert.ok(h.content.innerHTML.indexOf('FINANCIAL_INDICATORS')>h.content.innerHTML.indexOf('class="biFinancialDeepDive"'));
});

test('sector selection preserves territory and fiscal scope and clears dependent NAF fields',async()=>{
 const h=harness('sectors');Object.assign(h.context.state.biFilters,{activity:'NAF2025:62.10Y',naf_version:'NAF2025'});
 await h.click({action:'bi-sector-select',sector:'NAFRev2:58'});
 assert.equal(h.context.state.biFilters.sector,'NAFRev2:58');assert.equal(h.context.state.biFilters.activity,'');assert.equal(h.context.state.biFilters.naf_version,'');
 assert.equal(h.context.state.biFilters.region,'Grand Est');assert.equal(h.context.state.biFilters.year,'2023');assert.equal(h.context.state.biFilters.procedure,'RPC');
 await h.click({action:'bi-sector-select',sector:'__unclassified__'});assert.equal(h.context.state.biFilters.sector,'__unclassified__');
});

test('an activity choice sets its versioned parent sector and a sector reset clears its child',async()=>{
 const h=harness();await h.change('activity','NAFRev2:62.01Z');
 assert.equal(h.context.state.biFilters.sector,'NAFRev2:62');assert.equal(h.context.state.biFilters.activity,'NAFRev2:62.01Z');
 await h.change('sector','');assert.equal(h.context.state.biFilters.activity,'');
});

test('a sector geography cell applies both dimensions and clears incompatible local filters',async()=>{
 const h=harness('sectors');Object.assign(h.context.state.biFilters,{sector:'NAFRev2:58',city:'Reims',sie:'SIE Reims',control_direction:'Est',tribunal:'TA Reims'});
 await h.click({action:'bi-sector-select',sector:'NAFRev2:58',region:'Bretagne'});
 assert.equal(h.context.state.biFilters.sector,'NAFRev2:58');assert.equal(h.context.state.biFilters.region,'Bretagne');
 for(const field of ['city','sie','control_direction','tribunal'])assert.equal(h.context.state.biFilters[field],'');
 assert.equal(h.context.state.biFilters.year,'2023');assert.equal(h.context.state.biFilters.procedure,'RPC');
});

test('cross exploration applies both dimensions and keeps the fiscal and procedural context',async()=>{
 const h=harness('cross');Object.assign(h.context.state.biFilters,{city:'Nancy',sie:'SIE Nancy'});
 await h.click({action:'bi-cross-cell',region:'Bretagne',sector:'NAFRev2:58'});
 assert.equal(h.context.state.biFilters.region,'Bretagne');assert.equal(h.context.state.biFilters.sector,'NAFRev2:58');
 assert.equal(h.context.state.biFilters.city,'');assert.equal(h.context.state.biFilters.sie,'');
 assert.equal(h.context.state.biFilters.year,'2023');assert.equal(h.context.state.biFilters.procedure,'RPC');
 await h.click({action:'bi-cross-clear',dimension:'region'});
 assert.equal(h.context.state.biFilters.region,'');assert.equal(h.context.state.biFilters.sector,'NAFRev2:58');
});

test('cross alternatives clear geographic and activity descendants while preserving other BI filters',()=>{
 const h=harness();const original={region:'Grand Est',city:'Nancy',sie:'SIE Nancy',sector:'NAFRev2:62',activity:'NAFRev2:62.01Z',year:'2023',procedure:'RPC',axis:'Financier'};
 const result=h.context.biCrossFilters(original);
 for(const key of ['region','city','sie','sector','activity'])assert.equal(result[key],'');
 assert.equal(result.year,'2023');assert.equal(result.axis,'Financier');assert.equal(original.region,'Grand Est');
});

test('matrix cells open only their exact dossier and observation IDs without broadening the BI filter',async()=>{
 const h=harness('motifs');await h.click({action:'bi-rejection-cell',region:'Grand Est',axis:'Technique'});
 const modal=JSON.parse(h.modals[0]);assert.deepEqual(modal.family_ids,['F1']);assert.deepEqual(modal.motif_ids,[1]);
 assert.equal(h.context.state.biFilters.region,'Grand Est');assert.equal(h.context.state.biFilters.axis,undefined);
 await h.click({action:'bi-sector-rejection-cell',sector:'NAFRev2:62',axis:'Financier'});
 assert.deepEqual(JSON.parse(h.modals[1]).motif_ids,[2]);
});
