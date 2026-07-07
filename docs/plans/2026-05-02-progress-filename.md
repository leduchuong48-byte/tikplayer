# Progress Filename Overlay Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add an always-visible, left-aligned filename overlay above the play-page progress bar without changing playback behavior.

**Architecture:** Reuse the existing `static/playback-policy.js` helper module for tiny media-name helpers so the string logic is unit-testable. Wire `index.html` to render a fixed overlay element above the progress bar and update it from `renderPlayer()` and `resetPlayerUI()`.

**Tech Stack:** Inline browser JavaScript, static helper module, Node 22 built-in test runner.

---

### Task 1: Add failing tests for media-name helpers

**Files:**
- Modify: `tests/playback-policy.test.js`
- Modify: `static/playback-policy.js`

**Step 1: Write the failing test**

```javascript
test('prefers media.name for overlay text', () => {
  assert.equal(
    policy.getDisplayMediaName({ name: 'Demo Clip.mp4', raw_path: '/video/fallback.mkv' }),
    'Demo Clip.mp4'
  );
});
```

Add failing coverage for:
- basename fallback from `raw_path`
- empty string when neither source exists
- `shouldShowMediaName()` returns `false` for images

**Step 2: Run test to verify it fails**

Run: `node --test tests/playback-policy.test.js`
Expected: FAIL because the helper functions do not exist yet

**Step 3: Write minimal implementation**

```javascript
function getDisplayMediaName(media) {
  if (media && typeof media.name === 'string' && media.name.trim()) return media.name.trim();
  return '';
}
```

Expand only as needed to satisfy the tests.

**Step 4: Run test to verify it passes**

Run: `node --test tests/playback-policy.test.js`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/playback-policy.test.js static/playback-policy.js
git commit -m "test: add media name overlay helpers"
```

Note: this directory is not a git repository, so skip the commit step locally.

### Task 2: Add the overlay element and style

**Files:**
- Modify: `index.html:49-56`
- Modify: `index.html:208-210`

**Step 1: Write the failing test**

Add a small syntax-preserving test comment case if needed, then rely on the DOM hook expected by the implementation:

```javascript
test('shows no overlay text for image media', () => {
  assert.equal(policy.shouldShowMediaName({ type: 'image', name: 'cover.jpg' }), false);
});
```

**Step 2: Run test to verify it fails**

Run: `node --test tests/playback-policy.test.js`
Expected: FAIL until the helper API is complete

**Step 3: Write minimal implementation**

- Add a `media-name-overlay` element above `#progressBar`
- Add fixed-position CSS with left alignment, ellipsis truncation, right-side breathing room, and `pointer-events: none`

**Step 4: Run test to verify it passes**

Run: `node --test tests/playback-policy.test.js`
Expected: PASS

**Step 5: Commit**

```bash
git add index.html static/playback-policy.js tests/playback-policy.test.js
git commit -m "feat: add progress filename overlay shell"
```

Note: this directory is not a git repository, so skip the commit step locally.

### Task 3: Wire overlay updates into playback lifecycle

**Files:**
- Modify: `index.html:1011-1046`
- Modify: `index.html:1034-1065`

**Step 1: Write the failing test**

Add coverage for:
- basename fallback from `raw_path`
- empty overlay text when media is missing

```javascript
test('falls back to basename from raw_path', () => {
  assert.equal(
    policy.getDisplayMediaName({ raw_path: '/video/long-name-demo-file.mkv' }),
    'long-name-demo-file.mkv'
  );
});
```

**Step 2: Run test to verify it fails**

Run: `node --test tests/playback-policy.test.js`
Expected: FAIL until basename fallback is implemented

**Step 3: Write minimal implementation**

- Add a tiny DOM updater in `index.html` that writes overlay text from the helper module
- Call it from `renderPlayer(media)` before player setup
- Clear the overlay from `resetPlayerUI()`

**Step 4: Run test to verify it passes**

Run: `node --test tests/playback-policy.test.js`
Expected: PASS

**Step 5: Commit**

```bash
git add index.html static/playback-policy.js tests/playback-policy.test.js
git commit -m "feat: update filename overlay with current media"
```

Note: this directory is not a git repository, so skip the commit step locally.

### Task 4: Verify no regressions in player controls

**Files:**
- Modify: `index.html:49-56`
- Test: `tests/playback-policy.test.js`

**Step 1: Write the failing test**

Ensure the helper keeps image media hidden:

```javascript
test('hides overlay for image media', () => {
  assert.equal(policy.shouldShowMediaName({ type: 'image', raw_path: '/image/demo.jpg' }), false);
});
```

**Step 2: Run test to verify it fails**

Run: `node --test tests/playback-policy.test.js`
Expected: FAIL until the visibility helper is implemented cleanly

**Step 3: Write minimal implementation**

- Keep the overlay non-interactive with `pointer-events: none`
- Leave existing progress-bar and right-control DOM structure untouched

**Step 4: Run test to verify it passes**

Run: `node --test tests/playback-policy.test.js`
Expected: PASS

Then run verification:

```bash
node --check /tmp/tikplayer-inline.js
node --test tests/playback-policy.test.js
python3 -m py_compile main.py
```

Expected:
- inline script syntax check passes
- Node tests all pass
- Python compile check passes

**Step 5: Commit**

```bash
git add index.html static/playback-policy.js tests/playback-policy.test.js
git commit -m "refactor: finalize progress filename overlay"
```

Note: this directory is not a git repository, so skip the commit step locally.
