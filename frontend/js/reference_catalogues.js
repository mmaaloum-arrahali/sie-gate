(function(root){
 'use strict';
 const versions=['NAFRev2','NAF2025'];
 const valid=(c,version)=>c?.version===version&&Array.isArray(c.divisions)&&c.divisions.length>0&&Array.isArray(c.activities)&&c.activities.length>0;
 function createProvider({data={},request=async()=>{throw Error('Référentiel indisponible.')}}={}){
  const pending=new Map();
  async function catalogue(version='NAFRev2'){
   if(!versions.includes(version))throw Error('Nomenclature non reconnue.');
   const local=data.activities?.[version];if(valid(local,version))return local;
   if(!pending.has(version))pending.set(version,Promise.resolve().then(()=>request('/api/activities/catalogue?version='+version)).then(c=>{if(!valid(c,version))throw Error('Le catalogue des activités est vide ou incomplet.');return c}).catch(e=>{pending.delete(version);throw e}));
   return pending.get(version);
  }
  async function catalogues(){const results=await Promise.allSettled(versions.map(catalogue)),available=results.filter(r=>r.status==='fulfilled').map(r=>r.value);if(!available.length)throw Error('Les secteurs ne sont pas disponibles. Relancez LANCER_IPBOX.bat, puis actualisez cette fenêtre.');return available}
  function regions(available=[],current=''){return [...new Set([...(data.regions||[]),...available,current].filter(v=>typeof v==='string'&&v.trim()))]}
  return {catalogue,catalogues,regions};
 }
 if(typeof module!=='undefined'&&module.exports)module.exports={createProvider};
 root.SIEGateReferences=createProvider({data:root.SIEGateReferenceData||{},request:url=>root.API.call(url,{cacheTtl:3600000})});
})(typeof window!=='undefined'?window:globalThis);
