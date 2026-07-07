# Direct-First Playback Strategy Design

**Date:** 2026-05-02
**Scope:** Tikplayer playback strategy in `index.html`, no backend API contract change.

## Goal

Change automatic playback strategy to direct-first on all clients. If direct playback cannot start, automatically fall back to transcoding. Keep manual transcoding behavior unchanged: when the user explicitly enables transcoding, transcoding remains the first choice.

## Current State

The current frontend logic in `index.html` mixes several policies:
- Mobile HTTPS requests are forced to use transcoding first.
- Some mobile-risky formats prefer direct playback first.
- Direct-play failure cache only applies to mobile clients.
- Manual transcoding and automatic routing are decided in the same branch block.

This makes the effective policy difficult to reason about and no longer matches the requested behavior.

## Approved Behavior

### Manual transcoding enabled

- First attempt uses `media.transcode_url`.
- If transcoding fails during startup, fall back to `media.url` direct playback.
- Existing seek-disable behavior for transcoded streams stays in place.

### Manual transcoding disabled

- First attempt uses `media.url` direct playback on all clients.
- If direct playback fails during startup, record a short-lived failure cache entry and retry with `media.transcode_url`.
- If the same media hits the cache on a later attempt during the cache window, automatic mode may start with transcoding immediately.

### Startup failure definition

A playback attempt counts as failed for routing purposes only before `playing` fires. That includes:
- startup timeout before `playing`
- `video error`
- fatal HLS failure after internal retries are exhausted
- Artplayer reconnect exhaustion

Once `playing` has fired, later `waiting` and `stalled` events should keep using the existing soft-recovery path and must not trigger route switching.

## Data Flow

No backend endpoints change.

Existing response fields remain valid:
- `url`
- `transcode_url`
- `download_url`
- `recommend_transcode`
- `mobile_risky`

The frontend remains responsible for route selection.

## Frontend Design

### 1. Separate playback policy from player wiring

Extract the route decision and failure-cache helpers from the large inline `renderPlayer()` body into a dedicated browser-loadable helper module under `static/`.

Reasons:
- allows direct unit testing without booting Artplayer or HLS
- makes manual vs automatic policy explicit
- reduces regression risk when adjusting fallback behavior

### 2. Replace mobile-only logic with explicit mode-based logic

Policy inputs:
- `manualTranscodeEnabled`
- `forceDirect`
- `hasDirectFailCache`
- `hasTranscodeUrl`

Policy outputs:
- first route: `direct` or `transcode`
- whether seek should be disabled
- whether the current attempt is automatic fallback or manual override

Rules:
- manual transcoding on and not `forceDirect`: choose `transcode`
- otherwise, if direct-fail cache exists and transcoding is available: choose `transcode`
- otherwise: choose `direct`

### 3. Make direct-fail cache cross-platform

The existing cache keyed by `source::raw_path` remains the right shape, but it should no longer depend on mobile detection.

Cache behavior:
- only written when an automatic direct attempt fails during startup
- not written for manual transcoding failures
- short-lived, still 30 minutes unless later tuning is required
- read only for automatic route selection

### 4. Keep existing recovery split

Retain the current distinction between:
- startup failures, which may rebuild the player and change route
- post-start transient issues, which should only attempt soft recovery

This preserves the current anti-flap behavior during active playback.

## Cleanup Decisions

Remove these automatic-mode branches from `index.html`:
- HTTPS mobile force-transcode first
- mobile-risky direct-play special-casing for initial route selection
- mobile-only guard around direct-fail cache read/write
- recommendation toast that nudges the user to manually enable transcoding

Retain:
- transcode queueing and backend endpoints in `main.py`
- transcode seek warning while the active URL is `media.transcode_url`
- debug reporting events around start, fallback, and failure

## Testing Strategy

### Unit coverage

Introduce a minimal Node-based test target for the extracted playback-policy helpers.

Required cases:
1. manual transcoding on chooses transcoding first
2. automatic mode without cache chooses direct first
3. automatic mode with cache chooses transcoding first
4. automatic direct startup failure records cache and switches to transcoding
5. manual transcode startup failure switches to direct
6. post-`playing` errors do not request route switching

### Manual verification

After implementation:
- play with manual transcoding off and confirm first request uses `/v1/stream`
- induce a startup failure and confirm automatic retry uses `/v1/transcode`
- play with manual transcoding on and confirm first request uses `/v1/transcode`
- induce transcoding startup failure and confirm fallback returns to `/v1/stream`

## Constraints

- The deployment directory used during investigation was not a git repository, so this design document could not be committed in place.
- The project currently has no dedicated frontend test harness, so the implementation should add the smallest possible Node test entry for the extracted policy module.
