import test from 'node:test';
import assert from 'node:assert/strict';
import {prioritize,operations,remember,finish,canCache} from '../frontend/schedule.mjs';
test('manual and direct failure take precedence over session',()=>{
 assert.deepEqual(prioritize(['transcode','hls','direct'],'direct',true,false),['transcode','hls','direct']);
 assert.deepEqual(prioritize(['hls','transcode'],'direct',false,true),['hls','transcode']);
 assert.deepEqual(prioritize(['direct','hls','transcode'],'hls',false,false),['hls','transcode']);
});
test('operation result is scoped and idempotent',()=>{
 const op={operationId:'x',origin:{sourceKey:'A',path:'/a'}};
 remember(op); assert.equal(operations.size,1);
 assert.equal(finish({...op,status:'unknown'}),undefined);
 assert.equal(finish({...op,status:'failed'}).operationId,'x');
 assert.equal(finish({...op,status:'confirmed'}),undefined);
});
test('do not poison direct cache on missing or network errors',()=>{
 for (const reason of ['not_found','video_error_2','startup_timeout','auth_failed'])assert.equal(canCache(reason),false);
 assert.equal(canCache('video_error_3'),true);
});
