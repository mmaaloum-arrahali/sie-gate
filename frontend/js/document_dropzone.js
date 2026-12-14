/* The same native file/drop interaction is reused in the dataroom and contextual uploads. */
(function(root){
 'use strict';
 function bind(zone,input,onFiles){
  if(!zone||!input||zone.dataset.documentDropBound)return;
  zone.dataset.documentDropBound='1';let depth=0;
  input.addEventListener('change',()=>{if(!input.disabled)onFiles([...input.files])});
  zone.addEventListener('click',event=>{if(input.disabled||event.target===input||event.target.closest('button,a,select,textarea'))return;event.preventDefault();input.click()});
  zone.addEventListener('dragenter',event=>{event.preventDefault();if(!input.disabled){depth++;zone.classList.add('drag')}});
  zone.addEventListener('dragover',event=>{event.preventDefault();if(event.dataTransfer)event.dataTransfer.dropEffect=input.disabled?'none':'copy'});
  zone.addEventListener('dragleave',event=>{event.preventDefault();depth=Math.max(0,depth-1);if(!depth)zone.classList.remove('drag')});
  zone.addEventListener('drop',event=>{
   event.preventDefault();event.stopPropagation();depth=0;zone.classList.remove('drag');
   if(input.disabled||!event.dataTransfer?.files?.length)return;
   try{input.files=event.dataTransfer.files}catch{}
   onFiles([...event.dataTransfer.files]);
  });
 }
 const api={bind};if(typeof module!=='undefined'&&module.exports)module.exports=api;root.IPBoxDocumentDropzone=api;
 if(root.document)root.document.addEventListener('click',async event=>{
  const button=event.target.closest('[data-action="retry-document-analysis"]');if(!button)return;
  event.preventDefault();event.stopImmediatePropagation();button.disabled=true;
  try{await root.API.json('POST','/api/documents/'+Number(button.dataset.id)+'/retry-analysis',{});await root.refreshJobs(true);await root.openDocumentAnalysis(Number(button.dataset.id))}
  catch(error){root.toast(error.message)}finally{if(button.isConnected)button.disabled=false}
 },true);
})(typeof window!=='undefined'?window:globalThis);
