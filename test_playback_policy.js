const assert = require('assert');
const policy = require('./static/playback-policy.js');

function testImagesAreExcludedFromFolderPlayback() {
  assert.strictEqual(policy.isPlayableVideoItem({ is_dir: false, type: 'image', name: 'folder.jpg' }), false);
  assert.strictEqual(policy.isPlayableVideoItem({ is_dir: false, name: 'backdrop.jpg' }), false);
  assert.strictEqual(policy.isPlayableVideoItem({ is_dir: false, type: 'video', name: 'movie.mp4' }), true);
  assert.strictEqual(policy.isPlayableVideoItem({ is_dir: false, path: '/短剧/movie.mkv' }), true);
}

function testEveryRouteUsesANonStreamingPreflight() {
  assert.deepStrictEqual(policy.getPlaybackProbeRequest('direct'), {
    method: 'GET',
    headers: { Range: 'bytes=0-0' },
  });
  assert.deepStrictEqual(policy.getPlaybackProbeRequest('hls'), {
    method: 'HEAD',
    headers: {},
  });
  assert.deepStrictEqual(policy.getPlaybackProbeRequest('transcode'), {
    method: 'HEAD',
    headers: {},
  });
}

function testSharedPlaybackErrorsAreTerminalForEveryRoute() {
  for (const errorType of ['link_generation_failed', 'auth_failed', 'upstream_unavailable', 'not_found']) {
    assert.strictEqual(policy.isTerminalPlaybackError(errorType), true, errorType);
  }
  assert.strictEqual(policy.isTerminalPlaybackError('hls_generation_failed'), false);
  assert.strictEqual(policy.isTerminalPlaybackError('transcode_busy'), false);
}

function testAutomaticRoutePlanHasNoBackEdge() {
  assert.deepStrictEqual(
    policy.buildPlaybackRoutePlan({
      manualTranscodeEnabled: false,
      hasDirectFailCache: false,
      hasDirectUrl: true,
      hasHlsUrl: true,
      hasTranscodeUrl: true,
    }),
    ['direct', 'hls', 'transcode']
  );

  const attempted = new Set();
  const plan = ['direct', 'hls', 'transcode'];
  assert.strictEqual(policy.nextUnattemptedPlaybackRoute(plan, attempted), 'direct');
  attempted.add('direct');
  assert.strictEqual(policy.nextUnattemptedPlaybackRoute(plan, attempted), 'hls');
  attempted.add('hls');
  assert.strictEqual(policy.nextUnattemptedPlaybackRoute(plan, attempted), 'transcode');
  attempted.add('transcode');
  assert.strictEqual(policy.nextUnattemptedPlaybackRoute(plan, attempted), '');
}

function testCachedDirectFailureIsNotRetriedInSameAttempt() {
  assert.deepStrictEqual(
    policy.buildPlaybackRoutePlan({
      manualTranscodeEnabled: false,
      hasDirectFailCache: true,
      hasDirectUrl: true,
      hasHlsUrl: true,
      hasTranscodeUrl: true,
    }),
    ['hls', 'transcode']
  );
}

function testManualTranscodePlanFallsBackOncePerRoute() {
  assert.deepStrictEqual(
    policy.buildPlaybackRoutePlan({
      manualTranscodeEnabled: true,
      hasDirectFailCache: false,
      hasDirectUrl: true,
      hasHlsUrl: true,
      hasTranscodeUrl: true,
    }),
    ['transcode', 'hls', 'direct']
  );
}

function testMobileCompatibleMp4StillPrefersDirect() {
  assert.deepStrictEqual(
    policy.buildPlaybackRoutePlan({
      manualTranscodeEnabled: false,
      hasDirectFailCache: false,
      mobileRisky: true,
      hasDirectUrl: true,
      hasHlsUrl: true,
      hasTranscodeUrl: true,
    }),
    ['direct', 'hls', 'transcode']
  );
}

function testCodecUnsafeMediaNeverFallsBackToDirectPlayback() {
  assert.deepStrictEqual(
    policy.buildPlaybackRoutePlan({
      manualTranscodeEnabled: false,
      hasDirectFailCache: false,
      directSafe: false,
      hasDirectUrl: true,
      hasHlsUrl: true,
      hasTranscodeUrl: true,
    }),
    ['hls', 'transcode']
  );
}

function testNoFrameWatchdogDetectsAudioOnlyDirectPlayback() {
  assert.strictEqual(policy.shouldTriggerNoFrameWatchdog({
    route: 'direct',
    now: 12_000,
    playbackStartedAt: 1_000,
    lastFrameAt: 1_000,
    currentTime: 8,
    videoWidth: 0,
    videoHeight: 0,
    timeoutMs: 8_000,
    paused: false,
    ended: false,
    seeking: false,
  }), true);
  assert.strictEqual(policy.shouldTriggerNoFrameWatchdog({
    route: 'direct',
    now: 12_000,
    playbackStartedAt: 1_000,
    lastFrameAt: 1_000,
    currentTime: 8,
    videoWidth: 1280,
    videoHeight: 720,
    frameCallbackSupported: true,
    timeoutMs: 8_000,
    paused: false,
    ended: false,
    seeking: false,
  }), true, 'dimensions without an rVFC frame must fall back');
  assert.strictEqual(policy.shouldTriggerNoFrameWatchdog({
    route: 'direct',
    now: 12_000,
    playbackStartedAt: 1_000,
    lastFrameAt: 1_000,
    currentTime: 8,
    videoWidth: 1280,
    videoHeight: 720,
    frameCallbackSupported: false,
    timeoutMs: 8_000,
    paused: false,
    ended: false,
    seeking: false,
  }), false, 'legacy browsers use dimensions as the fallback signal');
  assert.strictEqual(policy.shouldTriggerNoFrameWatchdog({
    route: 'hls',
    now: 12_000,
    playbackStartedAt: 1_000,
    lastFrameAt: 1_000,
    currentTime: 8,
    videoWidth: 0,
    videoHeight: 0,
    timeoutMs: 8_000,
    paused: false,
    ended: false,
    seeking: false,
  }), false);
}

function testHlsFatalRecoveryIsBounded() {
  assert.deepStrictEqual(
    policy.classifyHlsFatalError({ type: 'networkError', mediaRecoveries: 0 }),
    { action: 'next_route', reason: 'hls_fatal_network' }
  );
  assert.deepStrictEqual(
    policy.classifyHlsFatalError({ type: 'mediaError', mediaRecoveries: 0 }),
    { action: 'recover_media', reason: 'hls_fatal_media' }
  );
  assert.deepStrictEqual(
    policy.classifyHlsFatalError({ type: 'mediaError', mediaRecoveries: 1 }),
    { action: 'next_route', reason: 'hls_media_recovery_exhausted' }
  );
}

function testStallWatchdogRequiresSustainedNoProgress() {
  assert.strictEqual(policy.shouldTriggerPlaybackWatchdog({
    now: 20_000,
    stalledAt: 10_000,
    lastProgressAt: 10_000,
    timeoutMs: 8_000,
    readyState: 2,
    paused: false,
    ended: false,
    seeking: false,
  }), true);
  assert.strictEqual(policy.shouldTriggerPlaybackWatchdog({
    now: 20_000,
    stalledAt: 10_000,
    lastProgressAt: 19_000,
    timeoutMs: 8_000,
    readyState: 2,
    paused: false,
    ended: false,
    seeking: false,
  }), false);
  assert.strictEqual(policy.shouldTriggerPlaybackWatchdog({
    now: 20_000,
    stalledAt: 10_000,
    lastProgressAt: 10_000,
    timeoutMs: 8_000,
    readyState: 2,
    paused: true,
    ended: false,
    seeking: false,
  }), false);
}

testImagesAreExcludedFromFolderPlayback();
testEveryRouteUsesANonStreamingPreflight();
testSharedPlaybackErrorsAreTerminalForEveryRoute();
testAutomaticRoutePlanHasNoBackEdge();
testCachedDirectFailureIsNotRetriedInSameAttempt();
testManualTranscodePlanFallsBackOncePerRoute();
testMobileCompatibleMp4StillPrefersDirect();
testCodecUnsafeMediaNeverFallsBackToDirectPlayback();
testNoFrameWatchdogDetectsAudioOnlyDirectPlayback();
testHlsFatalRecoveryIsBounded();
testStallWatchdogRequiresSustainedNoProgress();
