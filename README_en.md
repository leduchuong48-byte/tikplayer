<div align="center">

<img src="./tikplayer_light_icon.svg" width="88" alt="Tikplayer Logo" />

# Tikplayer Personal Media Console

**Mobile-First Self-Hosted Video Player & Guarded Archiving PWA**

[![Version](https://img.shields.io/badge/Version-3.0-72afc4?style=flat-square)](./index.html)
[![Mobile-First](https://img.shields.io/badge/UI-Mobile--First%20PWA-fe2c55?style=flat-square)](#screenshots)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776ab?style=flat-square&logo=python&logoColor=white)](./Dockerfile)
[![FastAPI](https://img.shields.io/badge/FastAPI-Uvicorn-009688?style=flat-square&logo=fastapi&logoColor=white)](./requirements.txt)
[![HLS.js](https://img.shields.io/badge/HLS.js-1.7.5-f59e0b?style=flat-square)](./static/hls-1.7.5.LICENSE)
[![Transcode](https://img.shields.io/badge/FFmpeg-QSV%20%7C%20VAAPI%20%7C%20CPU-1e293b?style=flat-square)](#features--limitations)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ed?style=flat-square&logo=docker&logoColor=white)](./compose.yaml)
[![Self-Hosted](https://img.shields.io/badge/Deploy-Self--Hosted-10b981?style=flat-square)](#deployment)

[Screenshots](#screenshots) · [Introduction](#introduction) · [Features](#features--limitations) · [Deployment](#deployment) · [Configuration](#configuration) · [Security](#security) · **[简体中文 README](./README.md)**

</div>

---

## Introduction

**Tikplayer** is a mobile-first, self-hosted Web/PWA media player and guarded archiving service powered by **FastAPI**, **Uvicorn**, **FFmpeg**, **ArtPlayer**, and **hls.js 1.7.5**. It connects directly to your **OpenList / AList** and **WebDAV** storage sources for smooth vertical playback, on-demand hardware HLS transcoding (`qsv -> vaapi -> cpu`), and overwrite-safe quick archiving while watching.

> [!TIP]
> Designed primarily for mobile browsers. Add the app to your iOS or Android home screen as a PWA for a full-screen vertical playback experience.

## Screenshots

Rendered from sanitized mobile demo pages (`390x844 @2x`) using placeholder endpoints and sample filenames:

<div align="center">
<table>
  <tr>
    <td align="center" width="33%">
      <img src="./docs/screenshots/mobile-player.png" width="240" alt="Mobile Vertical Player" /><br />
      <sub><b>1. Mobile Vertical Player</b><br />HLS QSV Transcode & Quick Rail</sub>
    </td>
    <td align="center" width="33%">
      <img src="./docs/screenshots/mobile-archive.png" width="240" alt="Mobile Quick Archive Sheet" /><br />
      <sub><b>2. Watch-and-Archive Sheet</b><br />Overwrite Guard & SQLite Audit</sub>
    </td>
    <td align="center" width="33%">
      <img src="./docs/screenshots/mobile-library.png" width="240" alt="Mobile Media Library" /><br />
      <sub><b>3. Mobile Media Library</b><br />OpenList / WebDAV Switching</sub>
    </td>
  </tr>
</table>
</div>

## Features & Limitations

- **Mobile-First PWA Interface**: Full-screen vertical player, bottom navigation (`Play / Library / Archive`), playback speed controls, and folder queue playback.
- **Multi-Source Access**: OpenList / AList and WebDAV source configuration, directory caching, and CAS revision protection.
- **Adaptive Streaming & Governance**: Direct playback plus on-demand HLS transcoding (`qsv -> vaapi -> cpu`) with concurrent encoder and active HLS session limits.
- **Guarded Quick Archive**: Same-instance OpenList native `/api/fs/move` with pre-check path locking, overwrite prevention, post-move size/sample verification, and SQLite persistence.
- **Read-Only Isolation**: Set `TIKPLAYER_READ_ONLY=1` to block admin and move write operations.

**Limitations**:
- Direct WebDAV cross-directory moves and cross-instance OpenList migrations are intentionally unsupported.
- Hardware transcoding requires host `/dev/dri` device mapping and drivers; otherwise it falls back to CPU transcoding.

## Deployment

### Docker Compose (Recommended)

```bash
cp .env.example .env
mkdir -p data image
docker compose pull
docker compose up -d
```

Prebuilt image: `leduchuong/tikplayer:3.0` / `leduchuong/tikplayer:latest` (or run `docker compose up -d --build` to build locally).

The service listens on host port `1015` (mapped to container port `8000`).

### Run from Source

Requires Python 3.12+ and `ffmpeg` / `ffprobe`:

```bash
pip install -r requirements.txt
cp .env.example .env
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

## Configuration

See `.env.example` for sanitized environment variables (`ALIST_TOKEN_ENC_KEY`, `TIKPLAYER_READ_ONLY`, `TRANSCODE_BACKENDS`, `TIKPLAYER_MAX_ENCODERS`, `TIKPLAYER_HLS_MAX_ACTIVE_SESSIONS`).

## Usage

1. Open `http://<server-host>:1015/` on your phone and optionally add it to your home screen as a PWA.
2. Open **Source Settings** to configure your OpenList (`https://alist.example.com`) or WebDAV (`https://webdav.example.com`) source.
3. Browse and play videos in **Play** / **Library**, and open the **Archive** sheet to move videos safely.

## Security

> [!IMPORTANT]
> - Always change `ALIST_TOKEN_ENC_KEY` in `.env` before first deployment.
> - Never commit `.env`, `data/`, or TLS private keys/certificates under `https/`.
> - Enable `TIKPLAYER_READ_ONLY=1` when exposing a read-only view.
