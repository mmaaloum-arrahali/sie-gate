/* Scope and export formatting shared by BI and annual decisions. */
(function(root){
 'use strict';
 const names={region:'Région',city:'Ville',sie:'SIE',inspector:'Inspecteur',control_direction:'Direction',tribunal:'Juridiction',year:'Exercice',procedure:'Procédure',outcome:'Issue actuelle',axis:'Axe',motif:'Motif adverse',amount_nature:'Nature financière',q:'Recherche'};
 function formatDate(value){
  if(!value)return 'date non renseignée';
  const date=new Date(value);if(Number.isNaN(date.getTime()))return 'date non renseignée';
  const parts=new Intl.DateTimeFormat('fr-FR',{timeZone:'UTC',day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).formatToParts(date);
  const p=Object.fromEntries(parts.map(x=>[x.type,x.value]));return `${p.day}/${p.month}/${p.year} ${p.hour}:${p.minute} UTC`;
 }
 function filterText(filters={}){return Object.entries(names).filter(([key])=>filters[key]).map(([key,label])=>`${label} : ${filters[key]}`).join(' · ')||'France entière · tous les exercices';}
 function csvCell(value){
  let text=String(value??'');if(typeof value==='string'&&/^[\s]*[=+@-]/u.test(text))text="'"+text;
  return '"'+text.replaceAll('"','""')+'"';
 }
 function annualCsv(records,{scope={},localFilters={},loadedCount=records.length,totalCount=loadedCount,labels={}}={}){
  const partial=Number(totalCount)>Number(loadedCount),definition=scope.definitions||{};
  const columns=['record_type','Entreprise','Exercice','Dispositif','Région','Décision','Base de qualification','À fiabiliser','Procédures','Références sources','Références financières et pièces','Référence de l’arbitrage humain','Note humaine','Divergences et incertitudes','Motif dominant','Filtres BI','Critères décisions','Dossiers exportés','Décisions exportées','Décisions chargées','Décisions portefeuille','Complétude','Calcul UTC','Données UTC','Définitions'];
  const common=[JSON.stringify(scope.filters||{}),JSON.stringify(localFilters),new Set(records.map(x=>x.family_id)).size,records.length,loadedCount,totalCount,partial?'vue partielle : export limité aux décisions chargées':'toutes les décisions filtrées chargées',scope.generated_at||'',scope.data_updated_at||'',JSON.stringify(definition)];
  const rows=(records.length?records:[null]).map(x=>[
   x?'annual_decision':'scope_metadata',x?.company||'',x?.fiscal_year||'',x?.device||'',x?.region||'',x?(labels[x.decision]||x.decision):'',x?.decision_basis||'',x?(x.needs_review?'Oui':'Non'):'',(x?.procedures||[]).join(' / '),JSON.stringify(x?.source_rows||[]),JSON.stringify(x?.finance_sources||[]),x?.manual_evidence||'',x?.manual_note||'',JSON.stringify(x?.discrepancies||[]),JSON.stringify(x?.dominant_issue||null),...common
  ]);
  return '\ufeff'+[columns,...rows].map(row=>row.map(csvCell).join(';')).join('\r\n')+'\r\n';
 }
 function download(text,filename){
  const url=URL.createObjectURL(new Blob([text],{type:'text/csv;charset=utf-8'}));
  const link=document.createElement('a');link.href=url;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 const api={formatDate,filterText,annualCsv,download};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.SIEGateAudit=api;
})(globalThis);
