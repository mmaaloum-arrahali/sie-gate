const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const file=__dirname+'/../frontend/js/reference_catalogues.js',refs=fs.existsSync(file)?require(file):{};
const catalogue=version=>JSON.parse(fs.readFileSync(__dirname+'/../seed/naf_'+version+'.json','utf8'));
const data={regions:['Grand Est','Occitanie'],activities:{NAFRev2:catalogue('NAFRev2'),NAF2025:catalogue('NAF2025')}};
test('sector choices come from shipped official catalogues even when the open server has no catalogue endpoint',async()=>{
 assert.equal(typeof refs.createProvider,'function');let requests=0;
 const provider=refs.createProvider({data,request:async()=>{requests++;throw Error('not_found')}});
 const catalogues=await provider.catalogues();
 assert.equal(catalogues.length,2);assert.equal(requests,0);
 assert.equal(catalogues.find(c=>c.version==='NAFRev2').divisions.length,88);
 assert.equal(catalogues.find(c=>c.version==='NAF2025').activities.length,747);
});
test('one unavailable NAF version does not discard the other available catalogue',async()=>{
 const provider=refs.createProvider({data:{activities:{NAFRev2:data.activities.NAFRev2}},request:async()=>{throw Error('not_found')}});
 const catalogues=await provider.catalogues();assert.equal(catalogues.length,1);assert.equal(catalogues[0].version,'NAFRev2');
});
test('region options stay available without a server options response and preserve the consultant current value',()=>{
 const provider=refs.createProvider({data,request:async()=>{throw Error('unavailable')}});
 assert.deepEqual(provider.regions([], 'Région à corriger'),['Grand Est','Occitanie','Région à corriger']);
 assert.deepEqual(provider.regions(['Grand Est','Bretagne']),['Grand Est','Occitanie','Bretagne']);
});
test('a broken local catalogue is validated before it can produce an empty successful selector',async()=>{
 const provider=refs.createProvider({data:{activities:{NAFRev2:{version:'NAFRev2',divisions:[],activities:[]}}},request:async()=>data.activities.NAFRev2});
 assert.equal((await provider.catalogue('NAFRev2')).activities.length,732);
 await assert.rejects(provider.catalogue('UNKNOWN'),/Nomenclature/);
});
test('a server which ignores activity or city filters cannot supply supposedly scoped learning',()=>{
 const local=require('../frontend/js/local_learning.js');assert.equal(typeof local.acceptsFilters,'function');
 assert.equal(local.acceptsFilters({scope:{cross_filters:{region:'Grand Est'}}},{sector:'NAFRev2:62'}),false);
 assert.equal(local.acceptsFilters({scope:{cross_filters:{city:'Nancy',sector:'NAFRev2:62'}}},{city:'Nancy',sector:'NAFRev2:62'}),true);
 assert.equal(local.acceptsFilters({filters:{}},{activity:'NAFRev2:62.01Z'},true),false);
 assert.equal(local.acceptsFilters({filters:{activity:'NAFRev2:62.01Z'}},{activity:'NAFRev2:62.01Z'},true),true);
});
