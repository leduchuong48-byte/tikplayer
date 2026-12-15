<div align="center">

<img src="./tikplayer_light_icon.svg" width="88" alt="Tikplayer Logo" />

# Tikplayer 个人媒资放映台

**面向移动端的自托管个人视频放映台与边看边收纳 PWA 服务**

[![Version](https://img.shields.io/badge/Version-3.0-72afc4?style=flat-square)](./index.html)
[![Mobile-First](https://img.shields.io/badge/UI-Mobile--First%20PWA-fe2c55?style=flat-square)](#界面预览)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776ab?style=flat-square&logo=python&logoColor=white)](./Dockerfile)
[![FastAPI](https://img.shields.io/badge/FastAPI-Uvicorn-009688?style=flat-square&logo=fastapi&logoColor=white)](./requirements.txt)
[![HLS.js](https://img.shields.io/badge/HLS.js-1.7.5-f59e0b?style=flat-square)](./static/hls-1.7.5.LICENSE)
[![Transcode](https://img.shields.io/badge/FFmpeg-QSV%20%7C%20VAAPI%20%7C%20CPU-1e293b?style=flat-square)](#核心能力与边界)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ed?style=flat-square&logo=docker&logoColor=white)](./compose.yaml)
[![Self-Hosted](https://img.shields.io/badge/Deploy-Self--Hosted-10b981?style=flat-square)](#部署方式)

[界面预览](#界面预览) · [项目介绍](#项目介绍) · [核心能力与边界](#核心能力与边界) · [部署方式](#部署方式) · [配置说明](#配置说明) · [安全说明](#安全说明) · **[English README](./README_en.md)**

</div>

---

## 项目介绍

**Tikplayer** 是一个专为手机浏览器与 PWA 场景设计的自托管个人媒体库播放与整理服务。后端基于 **FastAPI + Uvicorn + FFmpeg**，前端采用移动端优先的暗色沉浸式交互与 **PWA** 架构（集成 ArtPlayer 与 `hls.js 1.7.5`）。

它直接对接个人 **OpenList / AList** 与 **WebDAV** 存储源，让你在手机上像刷短视频一样流畅浏览私人视频库，同时支持按需硬件转码（`QSV → VAAPI → CPU`）以及带防覆盖校验的“边看边收纳”。

> [!TIP]
> 本服务以**移动端体验**为核心设计，推荐在 iOS Safari 或 Android Chrome 中通过 **“添加到主屏幕”** 安装为 PWA 应用，获得全屏无地址栏的沉浸式竖屏播放体验。

## 界面预览

以下界面截图由脱敏演示页面经无头浏览器按 `390×844 @2x` 移动端视口渲染生成，仅使用占位域名与示例文件名：

<div align="center">
<table>
  <tr>
    <td align="center" width="33%">
      <img src="./docs/screenshots/mobile-player.png" width="240" alt="移动端竖屏沉浸式播放页" /><br />
      <sub><b>1. 移动端竖屏沉浸播放</b><br />上下切换 · HLS 硬件转码 · 右侧快捷操作</sub>
    </td>
    <td align="center" width="33%">
      <img src="./docs/screenshots/mobile-archive.png" width="240" alt="移动端边看边收纳抽屉" /><br />
      <sub><b>2. 边看边收纳抽屉</b><br />防覆盖预检查 · 快捷目录网格 · 核验留痕</sub>
    </td>
    <td align="center" width="33%">
      <img src="./docs/screenshots/mobile-library.png" width="240" alt="移动端媒体库与多来源切换" /><br />
      <sub><b>3. 移动端媒体库</b><br />OpenList / WebDAV 切换 · 目录搜索</sub>
    </td>
  </tr>
</table>
</div>


## 目标用户与解决的问题

适合在 NAS、家用服务器或迷你主机上维护个人视频素材库，并习惯使用手机随时观看与分类整理的用户，主要解决以下痛点：

- **移动端播放兼容性差**：网盘或局域网 WebDAV/OpenList 目录中常见 MKV、MOV 或高码率编码，手机浏览器无法直接顺畅播放。
- **边看边整理效率低、易误操作**：手机端管理大批量视频时，既想一键归档到常用目录，又担心同名覆盖或跨存储静默失败。
- **多来源维护繁琐**：需要统一的来源接入、Token 加密保存与续期、目录缓存刷新以及对外分享时的只读隔离保护。

## 核心能力与边界

| 模块 | 已实现能力 | 说明 / 约束 |
| --- | --- | --- |
| **移动端 PWA 放映台** | 竖屏沉浸式播放、底部三栏导航（播放 / 媒体库 / 收纳）、倍速调节、目录一键连播 | 适配移动端安全区与暗色主题，同时兼容桌面端整理视图 |
| **多来源接入与扫描** | 支持 OpenList / AList 与 WebDAV 来源配置、目录缓存刷新、CAS 原子修订保护 | 来源凭据使用本地密钥加密存储 |
| **自适应流式播放** | 直连播放与按需 HLS 转码，按 `qsv → vaapi → cpu` 优先级自动回退 | 内置并发转码器数、活跃 HLS 会话数与空闲清理治理 |
| **受保护的快速收纳** | 同实例 OpenList 原生 `/api/fs/move` 移动，执行路径锁定与防同名覆盖预检查 | 移动后进行文件大小与抽样内容核验，结果写入 SQLite |
| **只读安全模式** | 设置 `TIKPLAYER_READ_ONLY=1` 后拦截管理配置与移动类写请求 | 适用于多人共享播放或公网只读展示 |

```mermaid
flowchart LR
    A["OpenList / WebDAV 存储源"] --> B["FastAPI 扫描与目录缓存"]
    B --> C{"移动端浏览器兼容?"}
    C -- "直接支持" --> D["直连流式播放"]
    C -- "需要转码" --> E["FFmpeg 按需 HLS<br/>QSV → VAAPI → CPU"]
    D --> F["移动端 PWA 放映台"]
    E --> F
    F -- "边看边收纳" --> G["防覆盖预检查 + 原生移动<br/>大小与抽样核验 (SQLite)"]
```

> [!NOTE]
> **已知边界与非目标**
> - 默认不支持直接 WebDAV 跨目录移动以及不同 OpenList 实例之间的跨实例迁移，避免静默拷贝导致数据不一致。
> - 硬件转码依赖宿主机映射 `/dev/dri` 及对应驱动（如 Intel QSV / VAAPI）；未映射时自动回退至 CPU 转码。
> - 本仓库为公开脱敏版本，不包含任何生产环境凭据、真实媒体目录、数据库或 TLS 证书。

## 部署方式

### 使用 Docker Compose（推荐）

1. 复制环境变量模板并准备持久化目录：

```bash
cp .env.example .env
mkdir -p data image
```

2. 直接拉取 Docker Hub 预构建镜像启动（推荐）：

```bash
docker compose pull
docker compose up -d
```

也可直接拉取镜像 `leduchuong/tikplayer:3.0`（或 `leduchuong/tikplayer:latest`），或本地自行构建：

```bash
docker compose up -d --build
```

服务默认监听宿主机 `1015` 端口（映射到容器内 `8000` 端口）。如需启用 Intel 核显硬件加速，可在 `compose.yaml` 中添加 `/dev/dri:/dev/dri` 设备映射及对应设备组权限；如需 HTTPS 反向代理（iOS/Android 安装完整 PWA 推荐启用 HTTPS），可参考 `compose.yaml` 注释段及 `https/nginx.conf`。

### 本地源码运行

需提前安装 Python 3.12+ 与 `ffmpeg` / `ffprobe`：

```bash
pip install -r requirements.txt
cp .env.example .env
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

## 配置说明

主要环境变量见 `.env.example`：

| 变量名 | 说明 | 示例值 |
| --- | --- | --- |
| `ALIST_TOKEN_ENC_KEY` | 本地加密存储来源 Token 的密钥 | `change-me` |
| `TIKPLAYER_READ_ONLY` | 设为 `1` 时拦截管理与移动类写请求 | `0` |
| `TIKPLAYER_CATALOG_READ_ENABLED` | 是否启用目录库读取模式 | `0` |
| `TIKPLAYER_REFRESH_INTERVAL_SECONDS` | 来源目录定时刷新间隔（秒） | `300` |
| `TRANSCODE_BACKENDS` | 转码后端优先级列表 | `qsv,vaapi,cpu` |
| `TIKPLAYER_MAX_ENCODERS` | 最大并发转码器数量 | `3` |
| `TIKPLAYER_HLS_MAX_ACTIVE_SESSIONS` | 最大活跃 HLS 会话数 | `2` |

在界面中添加来源时，请填写你自己的 OpenList 或 WebDAV 地址（例如 `https://alist.example.com` 或 `https://webdav.example.com`）与账号凭据（如 `your-username` / `your-password`）。

## 使用方式

1. 启动服务后，在手机浏览器打开 `http://<server-host>:1015/`（或反代后的 HTTPS 地址），可选择 **添加到主屏幕** 作为 PWA 使用。
2. 点击右上角 **来源设置**，新增 OpenList 或 WebDAV 媒体源并测试连通性，选择要扫描的视频目录（如 `/media/videos`）。
3. 切换底部 **播放** 或 **媒体库** 浏览视频；观看过程中点击右侧 **收纳** 唤起半屏收纳抽屉，选择预设目录即可完成防覆盖移动与核验。

## 安全说明

> [!IMPORTANT]
> - 首次部署前务必修改 `.env` 中的 `ALIST_TOKEN_ENC_KEY`，切勿使用默认占位值。
> - 请勿将 `.env`、`data/` 下的运行数据库与配置文件、以及 `https/` 中的私钥和证书提交到任何公共或共享代码仓库。
> - 如需对外演示或多人只读观看，请务必开启 `TIKPLAYER_READ_ONLY=1`。
> - 文档与截图中的所有域名、路径与文件名均为脱敏占位符，不对应任何真实服务。
