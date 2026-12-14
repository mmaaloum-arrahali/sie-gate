/* Shared annual scope: one row per family, fiscal year and incentive. */
(function(root){
 'use strict';
 function filter(records, filters={}, families=null, ignoreStatus=false){
  const ids=families===null?null:new Set(families.map(x=>String(x.id||x.family_id)));
  const seen=new Set(), query=String(filters.query||'').trim().toLocaleLowerCase('fr');
  return records.filter(x=>{
   const key=JSON.stringify([x.family_id,String(x.fiscal_year),x.device]);
   if(seen.has(key))return false;seen.add(key);
   if(ids&&!ids.has(String(x.family_id)))return false;
   if(filters.year&&String(x.fiscal_year)!==String(filters.year))return false;
   if(filters.region&&x.region!==filters.region)return false;
   if(filters.device&&x.device!==filters.device)return false;
   if(!ignoreStatus&&filters.status&&filters.status!=='all'&&!(filters.status==='review'?x.needs_review:x.decision===filters.status))return false;
   return !query||[x.company,x.fiscal_year,x.subtype,...(x.procedures||[]),x.dominant_issue?.text||''].join(' ').toLocaleLowerCase('fr').includes(query);
  });
 }
 function group(records=[]){
  const groups=new Map();
  for(const record of records){
   if(!groups.has(record.family_id))groups.set(record.family_id,{family_id:record.family_id,company:record.company,records:[]});
   groups.get(record.family_id).records.push(record);
  }
  for(const g of groups.values())g.records.sort((a,b)=>String(b.fiscal_year).localeCompare(String(a.fiscal_year))||String(a.device).localeCompare(String(b.device)));
  return [...groups.values()];
 }
 const api={filter,group};
 if(typeof module==='object'&&module.exports)module.exports=api;
 else root.SIEGateModel=api;
})(globalThis);
