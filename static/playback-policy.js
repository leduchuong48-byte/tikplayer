(function attachPlaybackPolicy(globalScope, factory) {
  const api = factory();

  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }

  if (globalScope && typeof globalScope === 'object') {
    globalScope.PlaybackPolicy = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function buildPlaybackPolicy() {
  const DIRECT_FAIL_CACHE_KEY = 'direct_play_fail_cache_v2';
  const DIRECT_FAIL_TTL_MS = 30 * 60 * 1000;

  function normalizeCache(cache) {
    return cache && typeof cache === 'object' ? cache : {};
  }

  function mediaFailKey(media) {
    return `${String(media?.source || '')}::${String(media?.raw_path || '')}`;
  }

  function basename(rawPath) {
    const normalized = String(rawPath || '').trim();
    if (!normalized) return '';
    const parts = normalized.split('/').filter(Boolean);
    return parts.length ? parts[parts.length - 1] : '';
  }

  function getDisplayMediaName(media) {
    const explicitName = typeof media?.name === 'string' ? media.name.trim() : '';
    if (explicitName) return explicitName;
    return basename(media?.raw_path);
  }

  function shouldShowMediaName(media) {
    if (!media || media.type === 'image') return false;
    return getDisplayMediaName(media) !== '';
  }

  function isPlayableVideoItem(item) {
    if (!item || item.is_dir) return false;
    if (item.type === 'video') return true;
    if (item.type === 'image') return false;
    const name = String(item.name || item.path || '').toLowerCase();
    return /\.(mp4|mkv|mov|avi|flv|webm|m3u8|ts|wmv|m2ts)(\?|$)/i.test(name);
  }

  function getPlaybackProbeRequest(route) {
    if (String(route || 'direct') === 'direct') {
      return { method: 'GET', headers: { Range: 'bytes=0-0' } };
    }
    return { method: 'HEAD', headers: {} };
  }

  function isTerminalPlaybackError(errorType) {
    return new Set([
      'link_generation_failed',
      'auth_failed',
      'upstream_unavailable',
      'not_found',
      'source_not_found',
    ]).has(String(errorType || ''));
  }

  function uniqueAvailableRoutes(routes, availability) {
    const seen = new Set();
    return routes.filter((route) => {
      if (seen.has(route) || availability[route] !== true) return false;
      seen.add(route);
      return true;
    });
  }

  function buildPlaybackRoutePlan(input = {}) {
    const availability = {
      direct: input.hasDirectUrl !== false,
      hls: input.hasHlsUrl === true,
      transcode: input.hasTranscodeUrl === true,
    };
    const manualTranscodeEnabled = input.manualTranscodeEnabled === true;
    const hasDirectFailCache = input.hasDirectFailCache === true;
    const directSafe = input.directSafe !== false;
    // Device class must not override a compatible MP4. Native <video> keeps
    // correct duration, byte-range seeking and hardware decode on phones.
    const preferHls = !directSafe || input.recommendTranscode === true;

    if (manualTranscodeEnabled) {
      return uniqueAvailableRoutes(directSafe ? ['transcode', 'hls', 'direct'] : ['transcode', 'hls'], availability);
    }
    if (hasDirectFailCache) {
      return uniqueAvailableRoutes(['hls', 'transcode'], availability);
    }
    if (!directSafe) {
      return uniqueAvailableRoutes(['hls', 'transcode'], availability);
    }
    if (preferHls) {
      return uniqueAvailableRoutes(['hls', 'transcode', 'direct'], availability);
    }
    return uniqueAvailableRoutes(['direct', 'hls', 'transcode'], availability);
  }

  function nextUnattemptedPlaybackRoute(plan, attemptedRoutes) {
    const attempted = attemptedRoutes instanceof Set
      ? attemptedRoutes
      : new Set(Array.isArray(attemptedRoutes) ? attemptedRoutes : []);
    return (Array.isArray(plan) ? plan : []).find((route) => !attempted.has(route)) || '';
  }

  function classifyHlsFatalError(input = {}) {
    const type = String(input.type || '');
    const mediaRecoveries = Number(input.mediaRecoveries || 0);
    if (type === 'mediaError' && mediaRecoveries < 1) {
      return { action: 'recover_media', reason: 'hls_fatal_media' };
    }
    if (type === 'mediaError') {
      return { action: 'next_route', reason: 'hls_media_recovery_exhausted' };
    }
    if (type === 'networkError') {
      return { action: 'next_route', reason: 'hls_fatal_network' };
    }
    return { action: 'next_route', reason: 'hls_fatal_other' };
  }

  function shouldTriggerPlaybackWatchdog(input = {}) {
    if (input.paused === true || input.ended === true || input.seeking === true) return false;
    if (Number(input.readyState || 0) >= 3) return false;
    const now = Number(input.now || 0);
    const stalledAt = Number(input.stalledAt || 0);
    const lastProgressAt = Number(input.lastProgressAt || 0);
    const timeoutMs = Math.max(1000, Number(input.timeoutMs || 8000));
    if (!stalledAt || now - stalledAt < timeoutMs) return false;
    return !lastProgressAt || now - lastProgressAt >= timeoutMs;
  }

  function shouldTriggerNoFrameWatchdog(input = {}) {
    if (String(input.route || '') !== 'direct') return false;
    if (input.paused === true || input.ended === true || input.seeking === true) return false;
    const now = Number(input.now || 0);
    const playbackStartedAt = Number(input.playbackStartedAt || 0);
    const lastFrameAt = Number(input.lastFrameAt || 0);
    const timeoutMs = Math.max(1000, Number(input.timeoutMs || 8000));
    if (!playbackStartedAt || now - playbackStartedAt < timeoutMs) return false;
    if (Number(input.currentTime || 0) <= 0) return false;
    // A decoder can expose dimensions before it has produced a displayable frame.
    // When rVFC exists it is the authoritative signal; dimensions are only a legacy fallback.
    if (input.frameCallbackSupported !== true
      && Number(input.videoWidth || 0) > 0
      && Number(input.videoHeight || 0) > 0) return false;
    return !lastFrameAt || now - lastFrameAt >= timeoutMs;
  }

  function shouldUseDirectFailCache(cache, media, now = Date.now()) {
    if (!media) return false;
    const normalized = normalizeCache(cache);
    const rec = normalized[mediaFailKey(media)];
    if (!rec || !rec.until) return false;
    return now < Number(rec.until);
  }

  function markDirectFailRecord(cache, media, now = Date.now(), ttlMs = DIRECT_FAIL_TTL_MS) {
    const normalized = Object.fromEntries(Object.entries(normalizeCache(cache))
      .filter(([,record]) => record && Number(record.until) > now)
      .sort(([,a],[,b]) => Number(b.ts || 0) - Number(a.ts || 0)).slice(0,255));
    const key = mediaFailKey(media);
    return {
      ...normalized,
      [key]: {
        until: now + ttlMs,
        ts: now,
      },
    };
  }

  function readDirectFailCache(storage) {
    if (!storage || typeof storage.getItem !== 'function') return {};
    try {
      const raw = storage.getItem(DIRECT_FAIL_CACHE_KEY) || '{}';
      return normalizeCache(JSON.parse(raw));
    } catch (_) {
      return {};
    }
  }

  function writeDirectFailCache(storage, cache) {
    if (!storage || typeof storage.setItem !== 'function') return;
    try {
      storage.setItem(DIRECT_FAIL_CACHE_KEY, JSON.stringify(normalizeCache(cache)));
    } catch (_) {}
  }

  function shouldUseDirectFailCacheFromStorage(storage, media, now = Date.now()) {
    return shouldUseDirectFailCache(readDirectFailCache(storage), media, now);
  }

  function markDirectFailInStorage(storage, media, now = Date.now(), ttlMs = DIRECT_FAIL_TTL_MS) {
    const updated = markDirectFailRecord(readDirectFailCache(storage), media, now, ttlMs);
    writeDirectFailCache(storage, updated);
    return updated;
  }

  return {
    DIRECT_FAIL_CACHE_KEY,
    DIRECT_FAIL_TTL_MS,
    buildPlaybackRoutePlan,
    classifyHlsFatalError,
    getPlaybackProbeRequest,
    getDisplayMediaName,
    isTerminalPlaybackError,
    isPlayableVideoItem,
    markDirectFailInStorage,
    markDirectFailRecord,
    mediaFailKey,
    readDirectFailCache,
    nextUnattemptedPlaybackRoute,
    shouldTriggerNoFrameWatchdog,
    shouldTriggerPlaybackWatchdog,
    shouldShowMediaName,
    shouldUseDirectFailCache,
    shouldUseDirectFailCacheFromStorage,
    writeDirectFailCache,
  };
});
