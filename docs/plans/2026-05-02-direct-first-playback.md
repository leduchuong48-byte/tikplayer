# Direct-First Playback Strategy Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make automatic playback default to direct streaming on all clients and fall back to transcoding only when startup fails, while preserving manual transcoding as a transcode-first mode.

**Architecture:** Extract playback route selection and direct-failure cache helpers from the inline player script into a small shared module under `static/`, then wire `index.html` to use those helpers for initial route selection and startup-failure fallback. Keep backend endpoints unchanged and verify the new policy with a minimal Node test file.

**Tech Stack:** FastAPI backend, inline browser JavaScript in `index.html`, static browser helper module, Node 22 built-in test runner.

---

### Task 1: Add failing tests for playback policy helpers

**Files:**
- Create: `tests/playback-policy.test.js`
- Create: `static/playback-policy.js`

**Step 1: Write the failing test**

```javascript
const test = require('node:test');
const assert = require('node:assert/strict');
const policy = require('../static/playback-policy.js');

test('automatic mode without fail cache chooses direct first', () => {
  const result = policy.chooseInitialPlaybackRoute({
    manualTranscodeEnabled: false,
    forceDirect: false,
    hasDirectFailCache: false,
    hasTranscodeUrl: true,
  });

  assert.equal(result.route, 'direct');
});
```

Add additional failing tests in the same file for:
- manual transcoding enabled chooses `transcode`
- automatic mode with fail cache chooses `transcode`
- direct failure cache write/read behavior
- startup fallback decision from `direct` to `transcode`
- startup fallback decision from manual `transcode` to `direct`
- post-start failure decision returns `next` or `ignore` instead of route switching

**Step 2: Run test to verify it fails**

Run: `node --test tests/playback-policy.test.js`
Expected: FAIL because `static/playback-policy.js` or exported functions do not exist yet

**Step 3: Write minimal implementation**

```javascript
function chooseInitialPlaybackRoute(input) {
  if (input.manualTranscodeEnabled && !input.forceDirect) return { route: 'transcode' };
  if (!input.manualTranscodeEnabled && input.hasDirectFailCache && input.hasTranscodeUrl) {
    return { route: 'transcode' };
  }
  return { route: 'direct' };
}

module.exports = { chooseInitialPlaybackRoute };
```

Expand only as needed to satisfy the tests.

**Step 4: Run test to verify it passes**

Run: `node --test tests/playback-policy.test.js`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/playback-policy.test.js static/playback-policy.js
git commit -m "test: add playback policy coverage"
```

Note: this directory is not a git repository, so skip the commit step locally.

### Task 2: Load the helper module into the browser page

**Files:**
- Modify: `index.html:15-16`
- Modify: `index.html:903-962`

**Step 1: Write the failing test**

Extend `tests/playback-policy.test.js` with a case that imports the browser helper and verifies the exported API shape includes:
- `chooseInitialPlaybackRoute`
- `shouldUseDirectFailCache`
- `markDirectFailRecord`
- `shouldFallbackAfterStartupFailure`

```javascript
test('policy module exports the expected helper surface', () => {
  assert.equal(typeof policy.chooseInitialPlaybackRoute, 'function');
  assert.equal(typeof policy.shouldFallbackAfterStartupFailure, 'function');
});
```

**Step 2: Run test to verify it fails**

Run: `node --test tests/playback-policy.test.js`
Expected: FAIL because the helper surface is incomplete

**Step 3: Write minimal implementation**

- Add `<script src="/static/playback-policy.js"></script>` in `index.html` before the inline script uses it.
- Replace the inline mobile-only cache helpers with wrappers around the shared helper module, or remove them and call the shared helper directly.
- Keep browser compatibility by exposing the helper as `window.PlaybackPolicy` and CommonJS exports in Node.

**Step 4: Run test to verify it passes**

Run: `node --test tests/playback-policy.test.js`
Expected: PASS

**Step 5: Commit**

```bash
git add index.html static/playback-policy.js tests/playback-policy.test.js
git commit -m "refactor: share playback policy helpers"
```

Note: this directory is not a git repository, so skip the commit step locally.

### Task 3: Switch initial route selection to direct-first automatic mode

**Files:**
- Modify: `index.html:1051-1088`
- Review only: `main.py:1581-1598`

**Step 1: Write the failing test**

Add cases proving:
- automatic mode chooses `direct` even on files that previously matched mobile-risky logic
- automatic mode chooses `transcode` only when a direct-fail cache record exists and a transcode URL is available
- manual transcoding still chooses `transcode`

```javascript
test('automatic mode ignores old mobile heuristics and stays direct-first', () => {
  const result = policy.chooseInitialPlaybackRoute({
    manualTranscodeEnabled: false,
    forceDirect: false,
    hasDirectFailCache: false,
    hasTranscodeUrl: true,
  });

  assert.equal(result.route, 'direct');
});
```

**Step 2: Run test to verify it fails**

Run: `node --test tests/playback-policy.test.js`
Expected: FAIL until the route-selection helper and `renderPlayer()` are aligned

**Step 3: Write minimal implementation**

- Remove `shouldForceTranscodeOnHttpsMobile()` and `shouldPreferDirectOnMobile()` from the initial selection path.
- In `renderPlayer()`, derive the first route from the shared helper using:
  - `state.useTranscode`
  - `forceDirect`
  - direct-fail cache state
  - presence of `media.transcode_url`
- Keep `state.mediaState.disableSeekReason` tied only to the actual active route.
- Remove the toast that suggests manually enabling transcoding for direct-capable playback.

**Step 4: Run test to verify it passes**

Run: `node --test tests/playback-policy.test.js`
Expected: PASS

**Step 5: Commit**

```bash
git add index.html static/playback-policy.js tests/playback-policy.test.js
git commit -m "feat: make autoplay direct-first"
```

Note: this directory is not a git repository, so skip the commit step locally.

### Task 4: Rework startup-failure fallback decisions

**Files:**
- Modify: `index.html:1090-1148`
- Modify: `index.html:1290-1360`
- Test: `tests/playback-policy.test.js`

**Step 1: Write the failing test**

Add cases proving:
- direct startup failure in automatic mode chooses fallback route `transcode` and requests cache write
- manual transcode startup failure chooses fallback route `direct`
- once playback has started, later failures do not request route switching

```javascript
test('direct startup failure falls back to transcode and records cache', () => {
  const result = policy.shouldFallbackAfterStartupFailure({
    activeRoute: 'direct',
    manualTranscodeEnabled: false,
    hasTranscodeUrl: true,
    playbackStarted: false,
  });

  assert.deepEqual(result, {
    action: 'fallback',
    nextRoute: 'transcode',
    markDirectFailure: true,
  });
});
```

**Step 2: Run test to verify it fails**

Run: `node --test tests/playback-policy.test.js`
Expected: FAIL because fallback behavior is not implemented yet

**Step 3: Write minimal implementation**

- Move startup-failure decisions into the helper module.
- Update `recoverPlayback()` to branch on helper output instead of mobile-only checks.
- Replace the mobile-only startup-timeout fallback with a route-aware timeout that applies to direct attempts on all clients.
- Preserve the existing post-`playing` short-circuit so `waiting`, `stalled`, and runtime errors keep using soft recovery.

**Step 4: Run test to verify it passes**

Run: `node --test tests/playback-policy.test.js`
Expected: PASS

**Step 5: Commit**

```bash
git add index.html static/playback-policy.js tests/playback-policy.test.js
git commit -m "feat: unify playback fallback routing"
```

Note: this directory is not a git repository, so skip the commit step locally.

### Task 5: Verify page behavior and remove dead policy code

**Files:**
- Modify: `index.html:903-962`
- Modify: `index.html:1051-1148`
- Review only: `main.py:1581-1598`
- Test: `tests/playback-policy.test.js`

**Step 1: Write the failing test**

Add a regression case ensuring that direct-fail cache helpers are platform-agnostic and keyed by `source::raw_path`.

```javascript
test('direct fail cache key is stable across platforms', () => {
  assert.equal(
    policy.mediaFailKey({ source: 'alist', raw_path: '/video/demo.mkv' }),
    'alist::/video/demo.mkv'
  );
});
```

**Step 2: Run test to verify it fails**

Run: `node --test tests/playback-policy.test.js`
Expected: FAIL until the final helper surface is complete and dead branches are removed cleanly

**Step 3: Write minimal implementation**

- Remove unused mobile-only policy helpers and comments.
- Keep backend payload compatibility; no change required in `main.py` unless comments need cleanup.
- Manually verify browser route selection using network requests for `/v1/stream` and `/v1/transcode`.

**Step 4: Run test to verify it passes**

Run: `node --test tests/playback-policy.test.js`
Expected: PASS

Then run manual verification:

```bash
python3 -m py_compile main.py
node --test tests/playback-policy.test.js
```

Expected:
- `py_compile` exits 0
- Node tests all pass

**Step 5: Commit**

```bash
git add index.html static/playback-policy.js tests/playback-policy.test.js main.py
git commit -m "refactor: finalize direct-first playback policy"
```

Note: this directory is not a git repository, so skip the commit step locally.
