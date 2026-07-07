const assert = require('assert');
const policy = require('./static/playback-policy.js');

function testDirectFailurePrefersHlsFallback() {
  const initial = policy.chooseInitialPlaybackRoute({
    manualTranscodeEnabled: false,
    forceDirect: false,
    hasDirectFailCache: true,
    hasHlsUrl: true,
    hasTranscodeUrl: true,
  });
  assert.strictEqual(initial.route, 'hls');

  const fallback = policy.shouldFallbackAfterStartupFailure({
    activeRoute: 'direct',
    playbackStarted: false,
    hasHlsUrl: true,
    hasTranscodeUrl: true,
  });
  assert.deepStrictEqual(
    {
      action: fallback.action,
      nextRoute: fallback.nextRoute,
      markDirectFailure: fallback.markDirectFailure,
    },
    {
      action: 'fallback',
      nextRoute: 'hls',
      markDirectFailure: true,
    }
  );
}

function testImagesAreExcludedFromFolderPlayback() {
  assert.strictEqual(policy.isPlayableVideoItem({ is_dir: false, type: 'image', name: 'folder.jpg' }), false);
  assert.strictEqual(policy.isPlayableVideoItem({ is_dir: false, name: 'backdrop.jpg' }), false);
  assert.strictEqual(policy.isPlayableVideoItem({ is_dir: false, type: 'video', name: 'movie.mp4' }), true);
  assert.strictEqual(policy.isPlayableVideoItem({ is_dir: false, path: '/media/movie.mkv' }), true);
}

function testHlsDoesNotNeedHeadPreflight() {
  assert.strictEqual(policy.shouldPreflightPlaybackRoute('direct'), true);
  assert.strictEqual(policy.shouldPreflightPlaybackRoute('hls'), false);
  assert.strictEqual(policy.shouldPreflightPlaybackRoute('transcode'), false);
}

testDirectFailurePrefersHlsFallback();
testImagesAreExcludedFromFolderPlayback();
testHlsDoesNotNeedHeadPreflight();
