# Tikplayer 2.6

[![Docker Pulls](https://img.shields.io/docker/pulls/leduchuong/tikplayer?style=flat-square)](https://hub.docker.com/r/leduchuong/tikplayer)
[![Image Version](https://img.shields.io/badge/version-2.6-2b63d9?style=flat-square)](https://hub.docker.com/r/leduchuong/tikplayer)
[![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)](DISCLAIMER.md)

[中文](README.md) | English

Tikplayer is a self-hosted NAS media browser and vertical streaming player for OpenList/AList and WebDAV sources. It is built for people who want a phone-first player without exposing private paths, credentials, or media thumbnails in public documentation.

## Why This Tool?

Plain file indexes are easy to host but awkward to use every day. Large MP4 files may start slowly, Android gestures can interfere with seeking, and temporary folder playlists often make it hard to return to random playback. Tikplayer provides a focused PWA player with direct stream, HLS fallback, source browsing, and mobile-friendly controls.

## Highlights

- Version 2.6 refreshes PWA icons and cache-busted manifest links.
- Android seek controls are moved away from system gesture hot zones.
- File playback can create a temporary playlist and return to random playback.
- Progressive stream, transcode, and HLS routes are separated for safer fallback behavior.
- Folder playback excludes image assets from video queues.

## Quick Start

```bash
docker run -d --name tikplayer -p 8080:8000 -v tikplayer-data:/app/data --restart unless-stopped leduchuong/tikplayer:2.6
```

Open `http://localhost:8080`, add an OpenList/AList or WebDAV source, and scan your media root.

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
    volumes:
      - tikplayer-data:/app/data
      - tikplayer-image:/app/image

volumes:
  tikplayer-data:
  tikplayer-image:
```

## Disclaimer

Use Tikplayer only with media and servers you are authorized to access. Never publish real credentials, internal hosts, private paths, cookies, or tokens. See [DISCLAIMER.md](DISCLAIMER.md).
