const fs = require('fs');
const assert = require('assert');

const html = fs.readFileSync('index.html', 'utf8');
const sw = fs.readFileSync('sw.js', 'utf8');

function cssRule(selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const match = html.match(new RegExp(`${escaped}\\s*\\{([^}]*)\\}`, 'm'));
  assert(match, `Missing CSS rule for ${selector}`);
  return match[1].replace(/\s+/g, ' ').trim();
}

function jsFunction(name) {
  const start = html.indexOf(`const ${name} =`);
  assert(start !== -1, `Missing JS function ${name}`);
  const next = html.indexOf('\n            const ', start + 1);
  assert(next !== -1, `Could not isolate JS function ${name}`);
  return html.slice(start, next);
}

const progressContainer = cssRule('.progress-container');
assert(progressContainer.includes('--seek-edge-guard: 32px'), 'progress container must define a 32px default seek edge guard');
assert(progressContainer.includes('--seek-right-control-guard: 76px'), 'progress container must reserve the right-side action controls column');
assert(progressContainer.includes('height: 44px'), 'progress touch target must be 44px tall');
assert(
  progressContainer.includes('bottom: calc(var(--nav-height) + env(safe-area-inset-bottom) + 12px)'),
  'progress touch target must sit above bottom nav and safe area'
);
assert(progressContainer.includes('right: var(--seek-right-control-guard)'), 'progress touch target must not cover the right-side delete/action controls');
assert(progressContainer.includes('width: auto'), 'progress touch target width must be constrained by left/right instead of full viewport');
assert(!progressContainer.includes('width: 100%'), 'progress touch target must not be full-width over the delete/action controls');
assert(progressContainer.includes('padding-inline: var(--seek-edge-guard)'), 'progress rail must be inset from screen edges');
assert(progressContainer.includes('align-items: center'), 'progress rail should be centered within the touch target');

const rightControls = cssRule('.right-controls');
assert(/z-index:\s*13\d{2}/.test(rightControls), 'right-side controls must stack above the seek layer');

assert(!/\.art-controls\s*\{[^}]*display:\s*flex\s*!important/.test(html), 'Artplayer controls must not be forced visible alongside the custom seek rail');
assert(/\.art-bottom\s*\{[^}]*display:\s*none\s*!important/.test(html), 'Artplayer bottom controls/progress must be hidden to avoid a second progress bar');

assert(
  /@media\s*\(\s*pointer:\s*coarse\s*\)[\s\S]*--seek-edge-guard:\s*40px/.test(html),
  'coarse pointer devices must get a 40px edge guard'
);

const progressBg = cssRule('.progress-bg');
assert(progressBg.includes('height: 3px') || progressBg.includes('height: 4px'), 'visible rail must be easier to hit than a 1px line');
assert(progressBg.includes('border-radius'), 'visible rail should be rounded');

const progressThumb = cssRule('.progress-thumb');
assert(progressThumb.includes('width: 14px'), 'thumb must be large enough for mobile feedback');
assert(progressThumb.includes('height: 14px'), 'thumb must be large enough for mobile feedback');

assert(/\.seeking-active\s+\.bottom-nav\s*\{[^}]*pointer-events:\s*none/.test(html), 'bottom nav must ignore touches while seeking');

assert(html.includes("const rail = bar.querySelector('.progress-bg')"), 'seek math must target the inset visual rail');
assert(jsFunction('isSafeSeekStart').includes('getSeekRailRect'), 'safe start check must use the inset rail rect');
assert(jsFunction('progressFromClientX').includes('getSeekRailRect'), 'progress math must use the inset rail rect');
assert(!jsFunction('progressFromClientX').includes('bar.getBoundingClientRect'), 'progress math must not use full-screen bar width');
assert(jsFunction('endPointerDrag').includes('if (!dragging) return'), 'global pointerup must not intercept navigation taps when not seeking');

assert(html.includes('setSeekingUiActive(true)'), 'drag start must activate seeking UI isolation');
assert(html.includes('setSeekingUiActive(false)'), 'drag end/cancel must restore seeking UI isolation');
assert(html.includes('lastSeekPointerEndAt'), 'ghost click guard must be present after touch/pointer seek');

const buildMediaMatch = html.match(/function buildMediaFromFileItem\(item, path\) \{([\s\S]*?)\n        function onFileClick/);
assert(buildMediaMatch, 'buildMediaFromFileItem must be present');
assert(buildMediaMatch[1].includes('img_url'), 'file-page media must include img_url so Artplayer poster is always a string');
assert(
  /poster:\s*media\.img_url\s*\|\|\s*''/.test(html),
  'renderPlayer must pass a string poster fallback to Artplayer'
);

assert(html.includes('randomPlaybackSnapshot'), 'file playback must keep a snapshot of the previous random session');
assert(html.includes("data-action=\"return-random-playback\""), 'player controls must expose a return-to-random action');
assert(html.includes("action === 'return-random-playback'"), 'return-to-random action must be wired to the event dispatcher');
assert(/function\s+captureRandomPlaybackSnapshot\s*\(/.test(html), 'random session capture helper must exist');
assert(/function\s+returnToRandomPlayback\s*\(/.test(html), 'return-to-random helper must exist');
assert(/function\s+updateReturnRandomVisibility\s*\(/.test(html), 'return-to-random visibility helper must exist');
assert(/captureRandomPlaybackSnapshot\(\);\s*resetPlayerUI\(\);\s*state\.playMode = 'folder'/.test(html), 'folder playback must capture random state before replacing the queue');
assert(/captureRandomPlaybackSnapshot\(\);\s*resetPlayerUI\(\);\s*state\.playMode = 'file'/.test(html), 'single-file playback must capture random state before replacing the queue');

assert(/SW_VERSION\s*=\s*'tikplayer-shell-v2\.6-light-icon'/.test(sw), 'service worker cache version must be bumped for PWA rollout');

console.log('android seek contract ok');
