import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {followOperation,retireMedia} from '../frontend/operation-feedback.mjs';
const origin={sourceKey:'N97',path:'/N97/test.mp4'};
const media={source:'N97',raw_path:origin.path};
const other={source:'N97',raw_path:'/N97/next.mp4'};
const op={operationId:'op123',kind:'delete',origin,status:'prepared'};
function clock(){let time=0;return {now:()=>time,sleep:async ms=>{time+=ms;}};}
test('quick completion is returned instead of queued',async()=>{let calls=0;const r=await followOperation({request:async()=>{calls++;return {...op,status:calls===1?'submitting':'confirmed'};}},op,clock());assert.equal(r.status,'confirmed');assert.equal(calls,2);});
test('failure returned without advancing',async()=>{const r=await followOperation({request:async()=>({...op,status:'failed',message:'no permission'})},op,clock());assert.equal(r.status,'failed');});
test('long move continues watching same id in background',async()=>{let calls=0,done;const completed=new Promise(r=>done=r);const r=await followOperation({request:async url=>{assert.equal(url,'/v1/operations/op123');return {...op,status:++calls<4?'pending':'confirmed'};}},op,{...clock(),foregroundMs:250,onBackgroundResult:done});assert.equal(r.status,'pending');assert.equal((await completed).status,'confirmed');});
test('lost status response retries reads without resubmitting',async()=>{let reads=0;const r=await followOperation({request:async()=>{if(++reads===1)throw Error('network');return {...op,status:'confirmed'};}},op,clock());assert.equal(r.status,'confirmed');assert.equal(reads,2);});
test('remove current and all history/preload duplicates, point before next',()=>{const state={videoStack:[media,media,other,media],currentIndex:1,randomPlaybackSnapshot:{videoStack:[media,other],currentIndex:0}};assert.equal(retireMedia(state,origin),true);assert.deepEqual(state.videoStack,[other]);assert.equal(state.currentIndex,-1);assert.deepEqual(state.randomPlaybackSnapshot.videoStack,[other]);});
test('completion after navigation preserves current media',()=>{const state={videoStack:[media,other],currentIndex:1};assert.equal(retireMedia(state,origin),false);assert.equal(state.currentIndex,0);assert.equal(state.videoStack[0],other);});
test('same path in different source retained',()=>{const otherSource={...media,source:'Disk'};const state={videoStack:[otherSource],currentIndex:0};assert.equal(retireMedia(state,origin),false);assert.equal(state.videoStack[0],otherSource);});
function handler(state){const events=[];const context={feedbackHandled:new Set(),A:state,D:{draft:{operationId:op.operationId},close(){events.push('close');}},Q:x=>events.push(x),W:()=>events.push('next'),retireMedia,jt:()=>events.push('used'),vn:()=>false,J:()=>events.push('refresh')};vm.createContext(context);vm.runInContext(readFileSync(new URL('../handler.js',import.meta.url),'utf8'),context);return {events,fire:detail=>context.feedbackConfirmed({detail})};}
test('confirmed deletion closes panel and auto advances exactly once',()=>{const h=handler({videoStack:[media,other],currentIndex:0,currentTab:'play'});h.fire({...op,status:'confirmed'});h.fire({...op,status:'confirmed'});assert.deepEqual(h.events,['close','已删除','next']);});
test('confirmed movement advances and records target',()=>{const h=handler({videoStack:[media,other],currentIndex:0,currentTab:'play'});h.fire({...op,kind:'move',status:'confirmed',destination:{sourceKey:'Disk',directory:'/disk'}});assert.deepEqual(h.events,['close','used','已移动','next']);});
test('failed/unconfirmed operation never removes media',()=>{const state={videoStack:[media,other],currentIndex:0,currentTab:'play'};const h=handler(state);h.fire({...op,status:'failed'});h.fire({...op,status:'pending'});assert.equal(state.videoStack.length,2);assert.deepEqual(h.events,[]);});
test('late completion does not skip media user navigated to',()=>{const h=handler({videoStack:[media,other],currentIndex:1,currentTab:'play'});h.fire({...op,status:'confirmed'});assert.ok(!h.events.includes('next'));});
