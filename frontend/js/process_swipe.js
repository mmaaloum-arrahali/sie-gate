/* Swipe existing procedural steps without copying their details, sources or editors. */
(function(root){
 'use strict';
 const dragIntent=(dx,dy)=>Math.abs(dx)>=10&&Math.abs(dx)>Math.abs(dy)*1.3?'horizontal':Math.abs(dy)>=10&&Math.abs(dy)>Math.abs(dx)?'vertical':'pending';
 const nearestIndex=(offsets,left)=>offsets.reduce((best,offset,index)=>Math.abs(offset-left)<Math.abs(offsets[best]-left)?index:best,0);
 const nextIndex=(current,change,count)=>Math.max(0,Math.min(Math.max(0,count-1),current+change));
 function viewportSteps(offsets,widths,left,viewport,maxScroll){
  const visible=offsets.map((offset,index)=>({offset,index})).filter(x=>Math.min(x.offset+widths[x.index],left+viewport)-Math.max(x.offset,left)>=Math.min(widths[x.index]/2,viewport/2));
  return {first:visible[0]?.index??0,last:visible[visible.length-1]?.index??0,atStart:left<=1,atEnd:left>=maxScroll-1};
 }
 if(typeof module!=='undefined'&&module.exports)module.exports={dragIntent,nearestIndex,nextIndex,viewportSteps};
 if(!root.document||!root.IPBox)return;
 const document=root.document;
 let serial=0,blockedClick=null;
 const reduced=()=>!!root.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
 const button=(text,label)=>{const node=document.createElement('button');node.type='button';node.className='btn secondary small';node.textContent=text;if(label)node.setAttribute('aria-label',label);return node};
 function enhance(host,track,cards,kind){
  if(cards.length<2||host.dataset.processSwipe)return;
  host.dataset.processSwipe='1';host.dataset.processView='steps';host.classList.add('processSwipeHost');track.classList.add('processSwipeTrack');track.id='process-swipe-'+(++serial);track.tabIndex=0;
  track.setAttribute('aria-label',kind==='bi'?'Jalons de cette voie : faire défiler les étapes':'Étapes du parcours : faire défiler, puis ouvrir les détails');
  const toolbar=document.createElement('div');toolbar.className='processSwipeToolbar';
  const views=document.createElement('div');views.className='processSwipeViews';views.setAttribute('role','group');views.setAttribute('aria-label','Présentation des étapes');
  const stepView=button('Étapes'),listView=button('Liste');stepView.dataset.processView='steps';listView.dataset.processView='list';stepView.setAttribute('aria-pressed','true');listView.setAttribute('aria-pressed','false');views.append(stepView,listView);
  const navigation=document.createElement('nav');navigation.className='processSwipeNavigation';navigation.setAttribute('aria-label','Navigation entre les étapes');
  const previous=button('←','Étape précédente'),next=button('→','Étape suivante'),status=document.createElement('output');
  status.className='processSwipeStatus';status.setAttribute('aria-live','polite');status.setAttribute('aria-atomic','true');previous.setAttribute('aria-controls',track.id);next.setAttribute('aria-controls',track.id);navigation.append(previous,status,next);toolbar.append(views,navigation);track.before(toolbar);
  let position=0,gesture=null,frame=0;
  const offsets=()=>{const left=track.getBoundingClientRect().left+track.clientLeft;return cards.map(card=>card.getBoundingClientRect().left-left+track.scrollLeft)};
  const update=()=>{
   position=nearestIndex(offsets(),track.scrollLeft);
   const range=viewportSteps(offsets(),cards.map(c=>c.getBoundingClientRect().width),track.scrollLeft,track.clientWidth,Math.max(0,track.scrollWidth-track.clientWidth));
   const list=host.dataset.processView==='list',multiple=kind==='bi'&&range.first!==range.last;
   status.textContent=list?cards.length+' étapes':multiple?'Étapes '+(range.first+1)+'–'+(range.last+1)+' / '+cards.length:'Étape '+(position+1)+' / '+cards.length;
   previous.disabled=list||range.atStart;next.disabled=list||range.atEnd;
   cards.forEach((card,index)=>{if(index===position&&!list)card.setAttribute('aria-current','step');else card.removeAttribute('aria-current')});
  };
  const go=index=>{position=nextIndex(index,0,cards.length);track.scrollTo({left:offsets()[position],behavior:reduced()?'instant':'smooth'});update()};
  const setView=view=>{
   const chosen=view==='list'?'list':'steps';host.dataset.processView=chosen;stepView.setAttribute('aria-pressed',String(chosen==='steps'));listView.setAttribute('aria-pressed',String(chosen==='list'));track.tabIndex=chosen==='steps'?0:-1;
   // An open detail and every editor remain the same DOM node in both views.
   track.scrollLeft=0;update();
  };
  previous.addEventListener('click',()=>go(nextIndex(position,-1,cards.length)));next.addEventListener('click',()=>go(nextIndex(position,1,cards.length)));stepView.addEventListener('click',()=>setView('steps'));listView.addEventListener('click',()=>setView('list'));
  track.addEventListener('scroll',()=>{if(frame)return;frame=root.requestAnimationFrame(()=>{frame=0;update()})},{passive:true});
  track.addEventListener('keydown',event=>{
   if(event.target!==track||host.dataset.processView!=='steps'||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
   event.preventDefault();go(event.key==='Home'?0:event.key==='End'?cards.length-1:nextIndex(position,event.key==='ArrowRight'?1:-1,cards.length));
  });
  track.addEventListener('pointerdown',event=>{
   if(event.pointerType!=='mouse'||event.button!==0||host.dataset.processView!=='steps')return;
   // Dossier buttons and links retain their usual tap/click behavior. BI cards are
   // themselves buttons; only a completed horizontal drag suppresses their click.
   const control=event.target.closest('button,a,input,textarea,select,[contenteditable],[data-action]');
   if(control&&!(kind==='bi'&&control.classList.contains('biMilestoneNode')))return;
   gesture={id:event.pointerId,x:event.clientX,y:event.clientY,left:track.scrollLeft,active:false};
  });
  track.addEventListener('pointermove',event=>{
   if(!gesture||event.pointerId!==gesture.id)return;
   const dx=event.clientX-gesture.x,dy=event.clientY-gesture.y,intent=dragIntent(dx,dy);
   if(!gesture.active&&intent==='vertical'){gesture=null;return}
   if(!gesture.active&&intent!=='horizontal')return;
   if(!gesture.active){gesture.active=true;track.classList.add('processSwipeDragging');track.setPointerCapture?.(event.pointerId)}
   event.preventDefault();track.scrollLeft=gesture.left-dx;
  });
  const endGesture=event=>{
   if(!gesture||event.pointerId!==gesture.id)return;
   const active=gesture.active;gesture=null;track.classList.remove('processSwipeDragging');
   if(active){blockedClick={track,until:Date.now()+350};if(track.hasPointerCapture?.(event.pointerId))track.releasePointerCapture(event.pointerId);if(event.type!=='pointercancel')go(nearestIndex(offsets(),track.scrollLeft))}
  };
  track.addEventListener('pointerup',endGesture);track.addEventListener('pointercancel',endGesture);
  track.addEventListener('lostpointercapture',event=>{if(gesture?.id===event.pointerId){gesture=null;track.classList.remove('processSwipeDragging')}});
  if(root.ResizeObserver)new root.ResizeObserver(update).observe(track);
  update();
 }
 function mountDossier(){
  document.querySelectorAll('.familyWorkspace .compactTimeline:not([data-process-swipe])').forEach(host=>{
   const cards=[...host.children].filter(node=>node.classList.contains('compactStepGroup'));if(cards.length<2)return;
   const track=document.createElement('div');cards[0].before(track);cards.forEach(card=>track.append(card));enhance(host,track,cards,'dossier');
  });
 }
 function mountBI(){
  document.querySelectorAll('.biMilestoneTrack:not(.processSwipeTrack)').forEach(track=>{
   const cards=[...track.children].filter(node=>node.classList.contains('biMilestoneNode'));if(cards.length<2)return;
   const host=document.createElement('div');track.before(host);host.append(track);enhance(host,track,cards,'bi');
  });
 }
 // Window capture runs before delegated document actions after an actual mouse
 // drag. Native touch scrolling produces no synthetic action to suppress here.
 root.addEventListener('click',event=>{if(!blockedClick)return;const blocked=blockedClick;blockedClick=null;if(Date.now()<=blocked.until&&blocked.track.contains(event.target)){event.preventDefault();event.stopImmediatePropagation()}},true);
 root.IPBox.extend('renderFamilyModal',function(next,...args){const result=next(...args);mountDossier();return result},{id:'process_swipe',mode:'around'});
 root.IPBox.extend('renderBIBody',function(next,...args){const result=next(...args);mountBI();return result},{id:'process_swipe',mode:'around'});
})(typeof window!=='undefined'?window:globalThis);
