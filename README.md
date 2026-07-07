# Tikplayer 2.6

[![Docker Pulls](https://img.shields.io/docker/pulls/leduchuong/tikplayer?style=flat-square)](https://hub.docker.com/r/leduchuong/tikplayer)
[![Image Version](https://img.shields.io/badge/version-2.6-2b63d9?style=flat-square)](https://hub.docker.com/r/leduchuong/tikplayer)
[![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)](DISCLAIMER.md)

中文 | [English](README_en.md)

Tikplayer is a self-hosted NAS media browser and vertical streaming player for OpenList/AList and WebDAV sources. It focuses on the everyday pain of browsing large personal video libraries on phones: direct playback can stall, folder playback can mix media types, and mobile seek bars can fight system gestures. Tikplayer keeps the first screen as the player, adds direct-stream plus HLS fallback, and keeps source credentials local to your own deployment. Better alternative to juggling raw OpenList tabs for NAS media playback.

## Why This Tool?

Many home NAS setups can expose files, but they do not feel like a daily-use mobile player. Large MP4 files may have slow startup, Android gestures can interrupt seeking, and switching between random playback and folder playback is awkward. Tikplayer turns those rough edges into a focused PWA experience: tap, play, seek, collect, delete, and return to random playback without moving files into a heavyweight media server.

## Version Highlights

- Version 2.6 adds a lighter PWA icon set and cache-busted manifest links.
- Android seeking uses an elevated, inset seek rail to avoid system edge and bottom gestures.
- File-page playback creates a temporary folder playlist and includes a return-to-random control.
- Progressive MP4 playback keeps Range/HEAD semantics, with HLS fallback for slow-start files.
- Folder playback filters image assets out of video queues.

## UI Preview

The app opens directly into a full-screen mobile player with bottom navigation, right-side playback actions, a dedicated seek rail, source management, folder browsing, and collection/deletion workflows. Public screenshots are intentionally omitted from this package so real NAS paths, filenames, and media thumbnails are not published.

## Quick Start

```bash
docker run -d --name tikplayer -p 8080:8000 -v tikplayer-data:/app/data --restart unless-stopped leduchuong/tikplayer:2.6
```

Open `http://localhost:8080`, add an OpenList/AList or WebDAV source, then scan your media root.

## Docker Compose

```yaml
services:
  tikplayer:
    image: leduchuong/tikplayer:2.6
    container_name: tikplayer
    restart: unless-stopped
    ports:
      - "8080:8000"
    env_file:
      - .env
    devices:
      - /dev/dri:/dev/dri
    group_add:
      - "44"
      - "109"
    environment:
      - LIBVA_DRIVER_NAME=iHD
      - TRANSCODE_BACKENDS=qsv,vaapi,cpu
    volumes:
      - tikplayer-data:/app/data
      - tikplayer-image:/app/image
    shm_size: "2gb"

volumes:
  tikplayer-data:
  tikplayer-image:
```

## Configuration

Copy `.env.example` to `.env`, change the admin password hash, and add your own OpenList/AList or WebDAV source in the UI. Use `ALLOWED_ALIST_HOSTS` in production if you want to restrict which upstream hosts the server can contact.

## Upgrade

Pull the new image, recreate the container, and keep the `/app/data` volume mounted. PWA users may need to refresh once so the updated service worker, manifest, and icon cache take effect.

## Project Structure

- `main.py`: FastAPI backend, source management, stream proxy, HLS fallback, token persistence.
- `index.html`: PWA shell and custom player UI.
- `sw.js`: service worker cache strategy.
- `static/playback-policy.js`: playback route policy helpers.
- `tests/` and `test_*`: frontend and backend contract tests.

## GitHub Topics

Suggested topics: `nas`, `homelab`, `selfhosted`, `webdav`, `alist`, `openlist`, `pwa`, `media-server`.

## Support And Disclaimer

Tikplayer is intended for personal media you are allowed to access and play. Do not publish private server URLs, tokens, cookies, or real NAS paths. See [DISCLAIMER.md](DISCLAIMER.md) for the full disclaimer.
