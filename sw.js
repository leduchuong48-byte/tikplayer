const CACHE_PREFIX = 'tikplayer-';
const SW_VERSION = 'tikplayer-v3.0-playback-20261212.1';
const SHELL_CACHE = `${SW_VERSION}-shell`;
const RUNTIME_CACHE = `${SW_VERSION}-runtime`;
const PRECACHE_URLS = [
  "/",
  "/offline.html",
  "/manifest.json?v=3.0",
  "/assets/index-CDHK8zNM.css",
  "/assets/index-feedback-aaa725c6024e.js",
  "/assets/operation-feedback-0b501b1bd2ed.mjs",
  "/assets/schedule-68fa670ffe0c.mjs",
  "/static/playback-policy.js?v=3.0",
  "/static/ui-policy.js?v=3.0",
  "/static/hls-1.7.5.min.js",
  "/static/artplayer.js?v=3.0&build=playback-20261212.1",
  "/static/icons/icon-192.png?v=3.0",
  "/static/icons/icon-512.png?v=3.0",
  "/static/icons/icon-512-maskable.png?v=3.0",
  "/static/icons/apple-touch-icon.png?v=3.0"
];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(SHELL_CACHE).then(cache => cache.addAll(PRECACHE_URLS)));
});

self.addEventListener('message', event => {
  const message = event.data || {};
  if (message.action === 'SKIP_WAITING') {
    event.waitUntil(self.skipWaiting());
  }
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys
      .filter(k => k.startsWith(CACHE_PREFIX) && k !== SHELL_CACHE && k !== RUNTIME_CACHE)
      .map(k => caches.delete(k)));
    await self.clients.claim();
  })());
});

function isRangeRequest(req) {
  return req.headers.has('range');
}

function isNetworkOnlyUrl(url) {
  const p = url.pathname;
  if (p.startsWith('/v1/stream') || p.startsWith('/v1/hls') || p.startsWith('/v1/transcode') || p.startsWith('/v1/download')) return true;
  if (p.endsWith('.m3u8') || p.endsWith('.ts') || p.endsWith('.mp4') || p.endsWith('.mkv') || p.endsWith('.mov') || p.endsWith('.webm')) return true;
  return false;
}

self.addEventListener('fetch', event => {
  const req = event.request;
  const url = new URL(req.url);

  if (req.method !== 'GET') return;
  if (url.origin !== self.location.origin) return;
  if (isRangeRequest(req) || isNetworkOnlyUrl(url)) return;

  if (req.mode === 'navigate') {
    event.respondWith((async () => {
      try {
        return await fetch(req);
      } catch {
        const cache = await caches.open(SHELL_CACHE);
        return (await cache.match('/')) || (await cache.match('/offline.html')) || Response.error();
      }
    })());
    return;
  }

  const path = url.pathname;
  if (path.startsWith('/v1/')) return;

  if (PRECACHE_URLS.includes(`${path}${url.search}`) || PRECACHE_URLS.includes(path)) {
    event.respondWith((async () => {
      const cache = await caches.open(SHELL_CACHE);
      return (await cache.match(req)) || fetch(req);
    })());
    return;
  }

  const isStatic = path.startsWith('/static/') || path === '/manifest.json';
  if (isStatic) {
    event.respondWith((async () => {
      const cache = await caches.open(RUNTIME_CACHE);
      const cached = await cache.match(req);
      const netPromise = fetch(req).then(res => {
        if (res && res.ok) cache.put(req, res.clone());
        return res;
      }).catch(() => null);
      return cached || (await netPromise) || Response.error();
    })());
  }
});
