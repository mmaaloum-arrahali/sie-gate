(function(root){
 'use strict';
 function initialTheme(storage){try{return storage?.getItem('ipbox_theme')==='dark'?'dark':'light'}catch{return 'light'}}
 const nextTheme=value=>value==='dark'?'light':'dark';
 function luminance(color){const values=String(color).match(/[\d.]+/g);if(!values||values.length<3||values.length===4&&Number(values[3])<.25)return null;const rgb=values.slice(0,3).map(v=>{v=Number(v)/255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4});return rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722}
 const isLightSurface=color=>{const light=luminance(color);return light!==null&&light>.55};
 function isLightGradient(image){const colors=String(image||'').match(/rgba?\([^)]+\)/g)||[];return /gradient\(/.test(image)&&colors.length>1&&colors.every(isLightSurface)}
 const api={initialTheme,nextTheme,isLightSurface,isLightGradient};if(typeof module!=='undefined'&&module.exports)module.exports=api;
 if(!root.document)return;
 const doc=root.document;
 // Cover fixed colors in older dossier components; charts and original PDFs keep their own palette.
 function adaptLegacy(container){
  if(doc.documentElement.dataset.theme!=='dark'||!container?.querySelectorAll)return;
  const surfaces=[],text=[],pseudo=[];
  for(const node of [container,...container.querySelectorAll('*')]){
   if(node.nodeType!==1||node.namespaceURI!=='http://www.w3.org/1999/xhtml'||node.matches('html,body,script,style,iframe,object,embed,canvas,img,.shell,.main,.content,.homeWorkspace')||node.closest('svg,.biHeatmap,.biMapCanvas,.workspaceDonut,.familyPageTabs,[data-theme-preserve]'))continue;
   const style=getComputedStyle(node);
   if(!node.classList.contains('themeSurface')&&(isLightSurface(style.backgroundColor)||isLightGradient(style.backgroundImage)))surfaces.push(node);
   const hasText=[...node.childNodes].some(n=>n.nodeType===3&&n.textContent.trim());
   const value=luminance(style.color);if(hasText&&value!==null&&value<.3&&!node.classList.contains('themeText'))text.push(node);
   for(const [selector,cls] of [['::before','themeBeforeSurface'],['::after','themeAfterSurface']]){
    if(node.classList.contains(cls))continue;
    const decoration=getComputedStyle(node,selector);
    if(decoration.content!=='none'&&(isLightSurface(decoration.backgroundColor)||isLightGradient(decoration.backgroundImage)))pseudo.push([node,cls]);
   }
  }
  surfaces.forEach(n=>n.classList.add('themeSurface'));text.forEach(n=>n.classList.add('themeText'));pseudo.forEach(([node,cls])=>node.classList.add(cls));
 }
 doc.querySelector('#profileButton')?.insertAdjacentHTML('beforebegin','<button type="button" class="workspaceThemeToggle" data-theme-toggle aria-label="Activer le thème sombre" title="Activer le thème sombre">☾</button>');
 function apply(theme){
  doc.documentElement.dataset.theme=theme;
  const button=doc.querySelector('[data-theme-toggle]'),dark=theme==='dark';
  if(button){button.textContent=dark?'☀':'☾';button.setAttribute('aria-pressed',String(dark));button.title=button.ariaLabel=dark?'Activer le thème clair':'Activer le thème sombre';}
  root.dispatchEvent(new CustomEvent('sie:theme-change',{detail:{theme}}));
  adaptLegacy(doc.body);
 }
 let preference;try{preference=root.localStorage}catch{}
 apply(initialTheme(preference));
 doc.addEventListener('click',event=>{if(event.target.closest('[data-theme-toggle]')){const theme=nextTheme(doc.documentElement.dataset.theme);try{preference?.setItem('ipbox_theme',theme)}catch{}apply(theme)}});
 root.addEventListener('storage',event=>{if(event.key==='ipbox_theme')apply(initialTheme(preference))});
 const pending=new Set();let scheduled=false;
 new MutationObserver(records=>{
  if(doc.documentElement.dataset.theme!=='dark')return;
  records.forEach(r=>{
  if(r.type==='attributes')pending.add(r.target);
  else if(r.type==='characterData'&&r.target.parentElement)pending.add(r.target.parentElement);
  else r.addedNodes.forEach(n=>{if(n.nodeType===1)pending.add(n);else if(n.nodeType===3&&n.parentElement)pending.add(n.parentElement)});
 });if(!scheduled&&pending.size){scheduled=true;requestAnimationFrame(()=>{scheduled=false;const nodes=[...pending];pending.clear();nodes.filter(n=>n.isConnected&&!nodes.some(p=>p!==n&&p.contains(n))).forEach(adaptLegacy)})}}).observe(doc.body,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['class','style','hidden','open']});
})(typeof window!=='undefined'?window:globalThis);
