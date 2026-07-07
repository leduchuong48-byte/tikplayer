# Progress Filename Overlay Design

**Date:** 2026-05-02
**Scope:** Add a Douyin-style filename overlay above the playback progress bar in `index.html`.

## Goal

Show part of the current video filename above the progress bar, always visible, left-aligned, and truncated with an ellipsis when it exceeds the available width.

## Approved Behavior

- The filename is shown above the progress bar on the play page.
- The filename is always visible rather than tied to tap or control reveal state.
- The text is left-aligned and single-line with ellipsis truncation.
- The overlay avoids the right-side control column and does not block progress-bar dragging.
- Image media shows no filename.
- Display-name priority:
  1. `media.name`
  2. basename of `media.raw_path`
  3. empty string

## UI Design

Add a lightweight `media-name-overlay` element immediately above the existing progress bar container. Keep it in the fixed bottom control stack so it does not affect page layout or player sizing.

Style rules:
- fixed positioning aligned with the progress bar
- left and right padding matching the current bottom UI rhythm
- single line with `overflow: hidden`, `text-overflow: ellipsis`, and `white-space: nowrap`
- `pointer-events: none` so it never steals tap or drag interactions

## Data Flow

Update the overlay text from the same `renderPlayer(media)` path that initializes video playback. Clear it in `resetPlayerUI()` so stale text does not survive across media switches, deletions, or image playback.

To keep the string handling testable, expose tiny pure helpers from `static/playback-policy.js`:
- `getDisplayMediaName(media)`
- `shouldShowMediaName(media)`

## Testing Strategy

Add Node tests for:
1. prefer `media.name` when present
2. derive basename from `raw_path` when `name` is absent
3. return empty string for invalid or empty media names
4. hide the overlay for images

Manual verification:
- play a video from random mode
- play a video from the file list
- play an image and confirm the filename overlay clears
- ensure the filename does not overlap the right-side controls or break progress dragging

## Constraints

- The deployment directory used during investigation was not a git repository, so the design doc could be written but not committed in place.
- Keep the feature minimal: no marquee, no subtitle row, no animation.
