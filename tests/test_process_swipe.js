const assert=require('node:assert/strict');
const {test}=require('node:test');
const swipe=require('../frontend/js/process_swipe.js');

test('a horizontal drag must cross the threshold and clearly dominate vertical movement',()=>{
 assert.equal(swipe.dragIntent(8,1),'pending');
 assert.equal(swipe.dragIntent(40,4),'horizontal');
 assert.equal(swipe.dragIntent(4,40),'vertical');
 assert.equal(swipe.dragIntent(12,11),'pending');
});

test('step position follows the nearest existing card including the final partially aligned card',()=>{
 assert.equal(swipe.nearestIndex([0,500,1000],0),0);
 assert.equal(swipe.nearestIndex([0,500,1000],480),1);
 assert.equal(swipe.nearestIndex([0,500,1000],920),2);
 assert.equal(swipe.nearestIndex([],10),0);
});

test('previous and next never navigate past real steps',()=>{
 assert.equal(swipe.nextIndex(0,-1,3),0);
 assert.equal(swipe.nextIndex(0,1,3),1);
 assert.equal(swipe.nextIndex(2,1,3),2);
 assert.equal(swipe.nextIndex(0,1,0),0);
});
test('desktop overview stops at the scroll boundary and reports the visible final steps',()=>{
 assert.equal(typeof swipe.viewportSteps,'function');
 const offsets=Array.from({length:8},(_,i)=>i*218),widths=offsets.map(()=>206);
 assert.deepEqual(swipe.viewportSteps(offsets,widths,738,1000,738),{first:3,last:7,atStart:false,atEnd:true});
 assert.deepEqual(swipe.viewportSteps(offsets,widths,0,1000,738),{first:0,last:4,atStart:true,atEnd:false});
 assert.deepEqual(swipe.viewportSteps([0,218],[206,206],0,1000,0),{first:0,last:1,atStart:true,atEnd:true});
 assert.deepEqual(swipe.viewportSteps([0,300],[280,280],0,320,260),{first:0,last:0,atStart:true,atEnd:false});
});
