const assert = require('assert');
const fs = require('fs');

const html = fs.readFileSync('./web/index.html','utf8');
const assets = require('./web/build.json').assets;
const js = fs.readFileSync('./web/assets/'+assets[0],'utf8');
const css = fs.readFileSync('./web'+html.match(/href="(\/assets\/[^"]+.css)"/)[1],'utf8');
assert.ok(html.includes(assets[0]));
for(const asset of assets)assert.ok(fs.readFileSync('./sw.js','utf8').includes(asset));
const sw = fs.readFileSync('./sw.js', 'utf8');
const uiPolicy = require('./static/ui-policy.js');

function testSpriteIsHiddenWithoutDisplayNone() {
  const spriteTag = html.match(/<svg[^>]+id="iconSprite"[^>]*>/)?.[0] || '';
  assert.ok(spriteTag, 'icon sprite must have a stable id');
  assert.ok(!/display\s*:\s*none/i.test(spriteTag), 'icon sprite must not use display:none');
  assert.ok(/aria-hidden="true"/.test(spriteTag));
}

function testFolderIconsDoNotDependOnEmoji() {
  assert.strictEqual(uiPolicy.folderIconId('group'), 'i-folder-open');
  assert.strictEqual(uiPolicy.folderIconId('direct'), 'i-folder');
  assert.ok(!/slot-icon[^\n]*[📁📂]/u.test(html));
}

function testLargeListsRenderInBoundedBatches() {
  assert.strictEqual(uiPolicy.FILE_RENDER_BATCH_SIZE, 100);
  assert.strictEqual(uiPolicy.nextRenderLimit(0, 7050), 100);
  assert.strictEqual(uiPolicy.nextRenderLimit(100, 7050), 200);
  assert.strictEqual(uiPolicy.nextRenderLimit(7000, 7050), 7050);
  assert.ok(js.includes('slice(a.start,a.end)'));
  assert.ok(js.includes('fileRenderLimit=0'));
}

function testServiceWorkerUpdateHandshake() {
  assert.ok(sw.includes("message.action === 'SKIP_WAITING'"));
  assert.ok(sw.includes('self.skipWaiting()'));
  assert.ok(sw.includes('self.clients.claim()'));
  assert.ok(js.includes("updateViaCache:`none`"));
  assert.ok(js.includes("navigator.serviceWorker.addEventListener(`controllerchange`"));
}

function testServiceWorkerOnlyDeletesTikplayerCaches() {
  assert.ok(sw.includes("const CACHE_PREFIX = 'tikplayer-'"));
  assert.ok(sw.includes('k.startsWith(CACHE_PREFIX)'));
  assert.ok(sw.includes("p.startsWith('/v1/hls')"));
}

function testPlayerFeaturesArePreserved() {
  assert.ok(js.includes('airplay: !0'));
  assert.ok(js.includes('pip: !0'));
  assert.ok(html.includes('interactive-widget=resizes-content'));
}

function testDegradedDirectPlaybackIsStillAttempted() {
  assert.ok(!html.includes("finishCurrentRoute('range_unsupported')"));
  assert.ok(js.includes("direct_range_degraded"));
}

function testPreloadUsesTheSameRoutePlanAsPlayback() {
  assert.ok(!html.includes('chooseInitialPlaybackRoute'));
  assert.ok(!html.includes('getStartupFallbackDecision'));
  assert.ok(js.includes("mobileRisky: !!e?.mobile_risky"));
  assert.ok(js.includes('recommendTranscode: !!e?.recommend_transcode'));
}

function testPlaybackProfilesGateDirectPlaybackAndFrameWatchdogIsInstalled() {
  assert.ok(js.includes('await ot(e, signal)'));
  assert.ok(js.includes('/v1/playback/profile'));
  assert.ok(js.includes('requestVideoFrameCallback'));
  assert.ok(js.includes('no_video_frames'));
}

function testInitialSourceUnavailableOffersRetry() {
  assert.ok(js.includes('来源暂时无法读取，请重试'));
  assert.ok(html.includes('playbackRetry') && js.includes('retryPlayback()'));
}

function testQuickArchiveUsesFixedHeaderScrollableGrid() {
  assert.ok(!html.includes('archive-root-mode'), 'root archive drawer must not use compact fit mode');
  assert.ok(html.includes('id="archiveSearchPanel"'), 'archive search wrapper must have a stable id');
  assert.ok(css.includes('min-height:0'), 'archive grid must be allowed to shrink inside the flex drawer');
  assert.ok(css.includes('padding-bottom:20px'), 'archive grid must reserve space below its final row');
  assert.ok(css.includes('archive-has-more'), 'archive drawer must expose a scroll-more hint state');
  assert.ok(js.includes('classList.toggle(`archive-has-more`'), 'archive scroll hint must be synchronized from scroll position');
  assert.ok(js.includes("addEventListener(`scroll`,At"), 'archive grid must update the hint while scrolling');
}

testSpriteIsHiddenWithoutDisplayNone();
testFolderIconsDoNotDependOnEmoji();
testLargeListsRenderInBoundedBatches();
testServiceWorkerUpdateHandshake();
testServiceWorkerOnlyDeletesTikplayerCaches();
testPlayerFeaturesArePreserved();
testDegradedDirectPlaybackIsStillAttempted();
testPreloadUsesTheSameRoutePlanAsPlayback();
testPlaybackProfilesGateDirectPlaybackAndFrameWatchdogIsInstalled();
testInitialSourceUnavailableOffersRetry();
testQuickArchiveUsesFixedHeaderScrollableGrid();
