const test = require('node:test');
const assert = require('node:assert/strict');
const policy = require('../static/playback-policy.js');

const routes = input => policy.buildPlaybackRoutePlan({hasTranscodeUrl:true, ...input});
test('manual transcoding is first',()=>assert.equal(routes({manualTranscodeEnabled:true})[0],'transcode'));
test('automatic compatible video selects direct',()=>assert.equal(routes({})[0],'direct'));
test('cached failure excludes direct',()=>assert.deepEqual(routes({hasDirectFailCache:true}),['transcode']));
test('direct startup failure advances without a loop',()=>{
  assert.equal(policy.nextUnattemptedPlaybackRoute(routes({}),new Set(['direct'])),'transcode');
});
test('shared resolver failure stops switching',()=>assert.equal(policy.isTerminalPlaybackError('link_generation_failed'),true));
test('manual transcode startup failure can use compatible direct',()=>{
  assert.equal(policy.nextUnattemptedPlaybackRoute(routes({manualTranscodeEnabled:true}),new Set(['transcode'])),'direct');
});
test('post-start network errors must not be cached as incompatible',async()=>{
  const {canCache}=await import('../feedback-source/frontend/schedule.mjs');
  assert.equal(canCache('video_error_2'),false);
});

test('direct fail cache key is stable across platforms', () => {
  assert.equal(
    policy.mediaFailKey({ source: 'alist', raw_path: '/video/demo.mkv' }),
    'alist::/video/demo.mkv'
  );
});

test('markDirectFailRecord writes a 30 minute TTL entry', () => {
  const now = 1700000000000;
  const media = { source: 'alist', raw_path: '/video/demo.mkv' };
  const cache = policy.markDirectFailRecord({}, media, now);
  const key = policy.mediaFailKey(media);

  assert.equal(cache[key].ts, now);
  assert.equal(cache[key].until, now + 30 * 60 * 1000);
});

test('shouldUseDirectFailCache respects TTL', () => {
  const now = 1700000000000;
  const media = { source: 'alist', raw_path: '/video/demo.mkv' };
  const key = policy.mediaFailKey(media);
  const cache = {
    [key]: { until: now + 1000, ts: now },
  };

  assert.equal(policy.shouldUseDirectFailCache(cache, media, now), true);
  assert.equal(policy.shouldUseDirectFailCache(cache, media, now + 1001), false);
});

test('prefers media.name for overlay text', () => {
  assert.equal(
    policy.getDisplayMediaName({ name: 'Demo Clip.mp4', raw_path: '/video/fallback.mkv' }),
    'Demo Clip.mp4'
  );
});

test('falls back to basename from raw_path', () => {
  assert.equal(
    policy.getDisplayMediaName({ raw_path: '/video/long-name-demo-file.mkv' }),
    'long-name-demo-file.mkv'
  );
});

test('returns empty text when media name sources are missing', () => {
  assert.equal(policy.getDisplayMediaName({}), '');
  assert.equal(policy.getDisplayMediaName(null), '');
});

test('hides overlay for image media', () => {
  assert.equal(policy.shouldShowMediaName({ type: 'image', name: 'cover.jpg' }), false);
  assert.equal(policy.shouldShowMediaName({ type: 'video', name: 'clip.mp4' }), true);
});
