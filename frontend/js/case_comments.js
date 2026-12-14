/* Consolidate repeated comments for display; retain every original and correction target. */
(function(root){
 const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const norm=v=>String(v||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\s+/g,' ').trim();
 const text=r=>String(r.comments_display??r.comments??r.comments_clean??'').trim();
 function pdfNoteDraft(note){
  const match=/^PDF (\d+) · p\. (\d+(?:, \d+)*)\r?\n([\s\S]+)$/.exec(String(note?.text||'').trim());
  if(!match)return null;
  return {id:Number(match[1]),pages:[...new Set(match[2].split(', ').map(Number))],body:match[3].trim()};
 }
 function pdfNote(note,documents){
  const draft=pdfNoteDraft(note);
  if(!draft)return null;
  const document=(documents||[]).find(d=>Number(d.id)===draft.id);
  if(!document||draft.pages.some(p=>p<1||(Number(document.page_count)>0&&p>Number(document.page_count))))return null;
  return {...draft,document};
 }
 function saveNoteText(draft,value){
  const body=String(value||'').trim();
  return draft&&body?`PDF ${draft.id} · p. ${draft.pages.join(', ')}\n${body}`:body;
 }
 const pdfLinks=(parsed,link)=>parsed.pages.map(page=>link(Number(parsed.document.id),page,'Lire le PDF')).join('');
 function editorNote(note,f,link=root.documentLink){
  const parsed=pdfNote(note,f.documents);
  const title=parsed?(parsed.document.filename||'Lecture du PDF'):(note.fiscal_year||'Dossier');
  return `<article class="caseCommentItem${parsed?' casePdfNote':''}"><div><b>${E(title)}</b>${parsed&&note.fiscal_year?`<small>Exercice ${E(note.fiscal_year)}</small>`:''}<p>${E(parsed?.body||note.text)}</p></div><div class="casePdfNoteActions">${parsed&&link?pdfLinks(parsed,link):''}<button class="btn secondary small" type="button" data-editor-action="edit-note" data-fid="${E(f.id)}" data-note="${Number(note.id)}">Modifier</button><button class="btn ghost small" type="button" data-editor-action="remove-note" data-fid="${E(f.id)}" data-note="${Number(note.id)}">Archiver</button></div></article>`;
 }
 function mountStageNotes(host,f,notes){
  const byDocument=new Map();
  for(const note of notes||[]){
   const parsed=pdfNote(note,f.documents);
   if(!parsed)continue;
   const id=Number(parsed.document.id);
   if(!byDocument.has(id))byDocument.set(id,[]);
   byDocument.get(id).push({note,parsed});
  }
  if(!byDocument.size)return;
  host.querySelectorAll('.compactStepOccurrence').forEach(row=>{
   const ids=[...new Set([...row.querySelectorAll('[data-action="view-document"]')].map(button=>Number(button.dataset.id)))];
   const readings=ids.flatMap(id=>byDocument.get(id)||[]);
   if(!readings.length)return;
   const section=root.document.createElement('details');section.className='stepPdfNotes';
   section.innerHTML=`<summary>Lecture du PDF${readings.length>1?' · '+readings.length+' notes':''}</summary>${readings.map(({note,parsed})=>`<div><p>${E(parsed.body)}</p><div class="casePdfNoteActions">${pdfLinks(parsed,root.documentLink)}<button type="button" class="btn secondary small" data-editor-action="edit-note" data-fid="${E(f.id)}" data-note="${Number(note.id)}">Modifier le commentaire</button></div></div>`).join('')}`;
   row.querySelector('.compactStepDescription')?.append(section);
  });
 }
 function consolidate(records){
  const groups=[];
  for(const row of records||[]){
   const comment=text(row),key=norm(comment),years=String(row.fiscal_years||'').match(/\b(?:19|20)\d{2}\b/g)||[];
   const scope=String(row.family_id||'')+'|'+[...new Set(years)].sort().join(' ');
   const group=groups.find(g=>g.scope===scope&&key&&g.key&&(key===g.key||Math.min(key.length,g.key.length)>=40&&(key.includes(g.key)||g.key.includes(key))));
   if(group){group.rows.push(row);if(key.length>group.key.length){group.comment=comment;group.key=key;group.primary=row;}}
   else groups.push({scope,key,comment,primary:row,rows:[row]});
  }
  return groups;
 }
 function render(f){
  const groups=consolidate(f.source_records||[]).filter(g=>g.comment||g.rows.some(r=>r.problematic));
  return `<section class="sourceDigest caseComments"><div class="sectionHead mini"><h3>Commentaires du dossier</h3></div>${groups.map(g=>{
   const motives=[...new Set(g.rows.flatMap(r=>String(r.problematic||'').split(/\s*\+\s*|\s*;\s*/)).filter(Boolean))];
   return `<article class="caseCommentCard" data-comment-records="${g.rows.map(r=>Number(r.id)).join(',')}"><b>${E(g.primary.fiscal_years||'Exercices à préciser')}</b><p>${E(g.comment||'')}</p>${motives.length?`<div class="commentMotives">${motives.map(m=>`<span>${E(m)}</span>`).join('')}</div>`:''}<details><summary>Corriger ce commentaire</summary>${g.rows.map(r=>`<button class="btn secondary small" data-editor-action="edit-source-comment" data-source="${Number(r.id)}" data-fid="${E(f.id)}">Corriger la version ${Number(r.id)}</button>`).join('')}</details></article>`;
  }).join('')}</section>`;
 }
 const api={consolidate,render,pdfNote,pdfNoteDraft,saveNoteText,editorNote,mountStageNotes};if(typeof module!=='undefined'&&module.exports)module.exports=api;root.SIEComments=api;
})(typeof window!=='undefined'?window:globalThis);
