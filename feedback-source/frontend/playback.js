let activePlay = null;
let lastSelection = -Infinity;
window.addEventListener("pagehide", (event) => {
  if (!event.persisted) G();
});
function closePlayback(id) {
  if (id)
    void E("/v1/playback/sessions/" + encodeURIComponent(id), {
      method: "DELETE",
      keepalive: true,
    }).catch(() => {});
}
function retryPlayback() {
  xn();
  const media = A.videoStack[A.currentIndex];
  if (!media) return W(true);
  delete media.playback_profile;
  G();
  return K(media);
}
function operationResult(op) {
  const item = finish(op);
  if (
    item?.interrupted &&
    item.interrupted === activePlay &&
    op.status !== "confirmed"
  ) {
    const media = activePlay.media;
    const position = item.position;
    G();
    delete media.playback_profile;
    K(media, { resume: position });
  }
}
async function ct(e, run) {
  let t = st(e);
  if (!t) return;
  let n = await E(`/v1/playback/sessions`, {
    method: `POST`,
    // A submitted POST may already have created a session. Close late results below.
    keepalive: true,
    headers: { "content-type": `application/json` },
    body: JSON.stringify({
      source: e.source,
      path: e.raw_path,
      mode: A.playMode === `file` ? `library` : `feed`,
    }),
  });
  if (!n.ok) {
    if ([400, 401, 403, 404, 422].includes(n.status))
      throw Error(n.status === 404 ? "资源已不存在" : "无法读取此媒体");
    return null;
  }
  let r = await n.json();
  if (run !== activePlay) {
    closePlayback(r.session_id);
    return;
  }
  return (
    (e.playback_session = { ...r, key: t }),
    (A.mediaState.playbackSessionId = r.session_id || ``),
    (A.mediaState.playbackSessionMediaKey = t),
    e.playback_session
  );
}
function lt(e, t, n = !1) {
  return (
    e &&
    t &&
    Number.isFinite(t.currentTime) &&
    E(`/v1/playback/sessions/${encodeURIComponent(e)}/progress`, {
      method: `PUT`,
      keepalive: !0,
      headers: { "content-type": `application/json` },
      body: JSON.stringify({
        position_seconds: t.currentTime,
        duration_seconds: Number.isFinite(t.duration) ? t.duration : 0,
        completed: n,
      }),
    }).catch(() => {})
  );
}
function ut(e) {
  let t = Qe(e);
  return {
    directFailCached: t,
    routePlan: H.buildPlaybackRoutePlan
      ? H.buildPlaybackRoutePlan({
          manualTranscodeEnabled: A.useTranscode,
          hasDirectFailCache: t,
          directSafe: e?.playback_profile?.direct_safe === !0,
          mobileRisky: !!e?.mobile_risky || at(),
          recommendTranscode: !!e?.recommend_transcode,
          hasDirectUrl: !!e?.url,
          hasHlsUrl: !!e?.hls_url,
          hasTranscodeUrl: !!e?.transcode_url,
        })
      : [A.useTranscode && e?.transcode_url ? `transcode` : `direct`],
  };
}
function dt(e) {
  let t = ut(e),
    n = e?.playback_session?.route;
  return {
    routePlan: prioritize(t.routePlan, n, A.useTranscode, t.directFailCached),
    attemptedRoutes: new Set(),
    hlsMediaRecoveries: 0,
    hlsCompatAttempted: rt(e),
    hlsVariant: rt(e) ? `compat` : ``,
    resumeTime: Number(e?.playback_session?.resume_position || 0),
    directFailCached: t.directFailCached,
  };
}
function ft(e, t, n = ``) {
  if (t === `hls`) {
    let t = e.hls_url || ``;
    return !t || n !== `compat`
      ? t
      : `${t}${t.includes(`?`) ? `&` : `?`}variant=compat`;
  }
  return t === `transcode` ? e.transcode_url || `` : e.url || ``;
}
async function pt(e, t = `direct`, signal) {
  let n = H.getPlaybackProbeRequest
    ? H.getPlaybackProbeRequest(t)
    : t === `direct`
      ? { method: `GET`, headers: { Range: `bytes=0-0` } }
      : { method: `HEAD`, headers: {} };
  try {
    let r = await E(e, {
        method: n.method,
        signal,
        cache: `no-store`,
        headers: n.headers,
      }),
      i = r.headers.get(`content-range`) || ``;
    if (t === `direct` && r.status === 206 && i) {
      try {
        await r.body?.cancel();
      } catch {}
      return { ok: !0, rangeSupported: !0, status: r.status };
    }
    if (r.ok) {
      try {
        await r.body?.cancel();
      } catch {}
      return { ok: !0, rangeSupported: t !== `direct`, status: r.status };
    }
    let a = r.headers.get(`x-tikplayer-error-type`) || ``,
      o = ``;
    try {
      let e = await r.clone().json(),
        t = e && e.detail ? e.detail : e;
      ((a = String(t?.error_type || ``)), (o = String(t?.message || ``)));
    } catch {}
    return { ok: !1, status: r.status, errorType: a, message: o };
  } catch (e) {
    return {
      ok: !1,
      errorType: `upstream_unavailable`,
      message: String((e && e.message) || e || ``),
    };
  }
}
function mt(e) {
  let t = document.getElementById(`mediaNameOverlay`);
  if (!t) return;
  let n =
    H.shouldShowMediaName && H.shouldShowMediaName(e) && H.getDisplayMediaName
      ? H.getDisplayMediaName(e)
      : ``;
  ((t.textContent = n), (t.style.display = n ? `block` : `none`));
}
function U(e) {
  if ([`play`, `files`, `archive`, `settings`].includes(e)) {
    if (k && A.currentTab !== e) {
      if (!confirm(`有未保存的修改，是否离开？`)) return;
      k = !1;
    }
    (document
      .querySelectorAll(`.page`)
      .forEach((t) => t.classList.toggle(`active`, t.id === `page-` + e)),
      document
        .querySelectorAll(`.nav-item`)
        .forEach((t) =>
          t.classList.toggle(
            `active`,
            t.dataset.tab === e || (e === `play` && t.id === `nav-play`),
          ),
        ),
      A.currentTab === `archive` &&
        e !== `archive` &&
        ((A.uiState.quickFolderSearchQuery = ``),
        (document.getElementById(`quickFolderSearchInput`).value = ``),
        X()),
      (A.currentTab = e),
      (document.body.dataset.view = e),
      e === `files` || vn() ? q(!0) : gt(),
      e === `play` && A.currentIndex < 0 && se && W(!0),
      yn(),
      Je(),
      Te());
  }
}
async function W(e = !0) {
  let t = fe(`loadNextVideo`),
    n = ++A.mediaState.requestToken,
    r = e ? A.currentIndex + 1 : A.currentIndex - 1;
  if (r < 0) return Q(`已经是第一个了`);
  (G(), M(!0));
  let i;
  if (r < A.videoStack.length) ((i = A.videoStack[r]), (A.currentIndex = r));
  else {
    if (A.playMode === `folder` || A.playMode === `file`)
      return (M(!1), Q(`列表播放完毕`));
    try {
      let e = await E(`/v1/get_video`, { signal: t });
      if (!e.ok) throw Error();
      if (n !== A.mediaState.requestToken) return;
      ((i = await e.json()),
        A.videoStack.push(i),
        A.videoStack.length > 160 && (A.videoStack.shift(), r--),
        (A.currentIndex = r),
        N());
    } catch (e) {
      if (e.name === `AbortError`) return;
      (bn(`来源暂时无法读取，请重试`), M(!1));
      return;
    }
  }
  if (
    A.playMode === `random` &&
    A.videoStack.length > 160 &&
    A.currentIndex > 80
  ) {
    let e = Math.min(A.currentIndex - 80, A.videoStack.length - 160);
    (A.videoStack.splice(0, e), (A.currentIndex -= e));
  }
  (N(), K(i), setTimeout(() => en(n, A.currentIndex), 1500));
}
function G(keepSelection = false) {
  if (!keepSelection && activePlay) {
    const old = activePlay;
    V(
      A.mediaState.playAttemptSeq,
      "selection_closed",
      old.media,
      old.reason || "leave",
      "",
    );
    activePlay = null;
    clearTimeout(old.timer);
    old.controller.abort();
    const id = old.media.playback_session?.session_id;
    const video = A.dp?.video;
    delete old.media.playback_session;
    A.mediaState.playbackSessionId = "";
    if (id)
      Promise.resolve(
        video?.currentTime > 0 && old.save !== false ? lt(id, video) : null,
      ).finally(() => closePlayback(id));
  }
  A.mediaState.rendererSequence = (A.mediaState.rendererSequence || 0) + 1;
  if (
    (Z(`reset-player`),
    A.mediaState.disposeRoute?.(),
    (A.mediaState.disposeRoute = null),
    (A.isSeeking = !1),
    clearTimeout(j),
    (A.isImagePaused = !1),
    (A.mediaState.playRequestToken += 1),
    (A.mediaState.seekInFlight = !1),
    (A.mediaState.lastSeekAt = 0),
    (A.mediaState.stalledRecoveryAt = 0),
    A.mediaState.hlsInstance)
  ) {
    try {
      (A.mediaState.hlsInstance.stopLoad(),
        A.mediaState.hlsInstance.detachMedia(),
        A.mediaState.hlsInstance.destroy());
    } catch {}
    A.mediaState.hlsInstance = null;
  }
  if (A.dp && A.dp.video)
    try {
      (A.dp.video.pause(),
        (A.dp.video.muted = !0),
        (A.dp.video.src = ``),
        A.dp.video.load(),
        A.dp.video.remove());
    } catch {}
  if (A.dp) {
    try {
      A.dp.destroy();
    } catch {}
    A.dp = null;
  }
  N();
  let e = document.getElementById(`player`);
  (e.classList.remove(`landscape-mode`),
    (e.innerHTML = ``),
    (e.style.display = `none`),
    (document.getElementById(`image-viewer`).style.display = `none`),
    (document.getElementById(`progressCurrent`).style.width = `0%`),
    document.getElementById(`playIcon`).classList.remove(`show`),
    mt(null));
}
async function K(e, t = {}) {
  if (t.context && t.context.run !== activePlay) return;
  if (!t.context && activePlay) G();
  const run = t.context?.run || {
    media: e,
    id: crypto.randomUUID?.() || String(Date.now()),
    controller: new AbortController(),
    start: performance.now(),
    save: true,
  };
  activePlay = run;
  const signal = run.controller.signal;
  const valid = () => run === activePlay && !signal.aborted;
  const fail = (message) => {
    if (valid()) {
      run.reason ||= "failure";
      G();
      M(false);
      bn(message);
    }
  };
  const arm = () => {
    clearTimeout(run.timer);
    run.deadline = performance.now() + 12000;
    run.timer = setTimeout(() => {
      if (!document.hidden && !run.paused) {
        run.reason = "timeout";
        fail("加载超时，请重试或检查来源");
      }
    }, 12000);
  };
  if (e.type !== "image" && !t.context) arm();
  let n = (A.mediaState.rendererSequence =
      (A.mediaState.rendererSequence || 0) + 1),
    r = A.mediaState.requestToken;
  xn();
  let i = document.getElementById(`player`),
    a = document.getElementById(`image-viewer`);
  if ((mt(e), Ee(e), e.type === `image`)) {
    ((A.mediaState.disableSeekReason = `当前为图片`),
      (a.style.backgroundImage = `url('${e.url}')`),
      (a.style.display = `block`),
      M(!1),
      $t());
    return;
  }
  if (!t.context) {
    const rapid = run.start - lastSelection < 160;
    lastSelection = run.start;
    if (rapid) {
      await new Promise((done) => setTimeout(done, 85));
      if (!valid()) return;
    }
  }
  try {
    await ae();
  } catch (e) {
    fail(e.message);
    return;
  }
  if (n !== A.mediaState.rendererSequence || r !== A.mediaState.requestToken)
    return;
  if (
    ((Artplayer.RECONNECT_TIME_MAX = 1),
    (Artplayer.RECONNECT_SLEEP_TIME = 1e3),
    !t.context)
  ) {
    M(!0);
    let t = await ot(e, signal);
    if (!valid()) return;
    V(0, "profile_ready", e, "", "");
    if (n !== A.mediaState.rendererSequence || r !== A.mediaState.requestToken)
      return;
    if (!t.ok) {
      clearTimeout(run.timer);
      (M(!1),
        Q(`当前文件没有可播放的视频轨道`),
        A.playMode !== `file` && W(!0));
      return;
    }
    try {
      await ct(e, run);
    } catch (err) {
      if (valid()) fail(err.message);
      return;
    }
    if (
      !valid() ||
      n !== A.mediaState.rendererSequence ||
      r !== A.mediaState.requestToken
    )
      return;
    V(0, "session_ready", e, e.playback_session?.route || "", "");
  }
  let o = t.context || dt(e),
    s =
      t.route ||
      (H.nextUnattemptedPlaybackRoute
        ? H.nextUnattemptedPlaybackRoute(o.routePlan, o.attemptedRoutes)
        : o.routePlan.find((e) => !o.attemptedRoutes.has(e)));
  o.run = run;
  if (t.resume > 0) o.resumeTime = t.resume;
  if (!s) {
    (M(!1), Q(`当前资源所有播放链路均失败，自动下一条`), W(!0));
    return;
  }
  let c = (s === `hls` && (t.hlsVariant || o.hlsVariant)) || ``,
    l = ft(e, s, c);
  if (!l) {
    (o.attemptedRoutes.add(s), K(e, { context: o }));
    return;
  }
  (o.attemptedRoutes.add(s), (o.hlsMediaRecoveries = 0));
  let u = s === `transcode`;
  if (u && o.resumeTime > 0 && A.playMode === "file") {
    fail("流式转码无法恢复原位置，请重试或关闭手动转码");
    return;
  }
  if (u && o.resumeTime > 0) {
    Q("当前转码不支持定位，已从头播放");
    o.resumeTime = 0;
  }
  run.save = true;
  if (s !== "direct")
    l +=
      (l.includes("?") ? "&" : "?") +
      "budget_ms=" +
      Math.max(
        100,
        Math.floor(run.deadline - performance.now() - (s === "hls" ? 3000 : 0)),
      );
  ((A.mediaState.disableSeekReason = u
    ? `转码流暂不支持拖动定位，请关闭转码后重试`
    : ``),
    (i.style.display = `block`),
    M(!0));
  let d = ++A.mediaState.playRequestToken,
    f = ++A.mediaState.playAttemptSeq,
    p = !1,
    m = !1,
    h = null,
    g = null,
    _ = null,
    v = null,
    y = null,
    b = 0,
    ee = Date.now(),
    te = 0,
    ne = 0,
    re = 0,
    x = () => {
      (h && clearTimeout(h),
        g && clearTimeout(g),
        _ && clearTimeout(_),
        (h = null),
        (g = null),
        (_ = null));
    };
  const events = new AbortController();
  A.mediaState.disposeRoute = () => {
    events.abort();
    ((m = !0),
      x(),
      y && v !== null && (y.cancelVideoFrameCallback?.(v), (v = null)));
  };
  let ie = (t) => {
      m || s !== `hls` || c === `compat` || o.hlsCompatAttempted
        ? S(t)
        : ((m = !0),
          x(),
          (o.hlsCompatAttempted = !0),
          (o.hlsVariant = `compat`),
          it(e),
          V(f, `hls_compat_retry`, e, t, s),
          G(true),
          setTimeout(
            () => K(e, { context: o, route: `hls`, hlsVariant: `compat` }),
            0,
          ));
    },
    S = (t, n = {}) => {
      if (m || d !== A.mediaState.playRequestToken) return;
      const pending = pendingFor(e);
      if (pending) {
        pending.interrupted = run;
        pending.position = A.dp?.video?.currentTime || o.resumeTime;
        clearTimeout(run.timer);
        V(f, "operation_wait", e, "", s);
        G(true);
        M(false);
        Q("文件操作中，正在核实结果…");
        return;
      }
      if (p && ne) {
        arm();
        p = false;
      }
      ((m = !0), x());
      let r = A.dp && A.dp.video;
      if (
        (r &&
          Number.isFinite(r.currentTime) &&
          (o.resumeTime = Math.max(o.resumeTime || 0, r.currentTime || 0)),
        s === `direct` && canCache(t) && $e(e),
        V(f, n.terminal ? `terminal` : `route_fail`, e, String(t || ``), s),
        G(true),
        n.terminal)
      ) {
        fail(t === "not_found" ? "资源已不存在" : "来源暂时无法访问，请重试");
        return;
      }
      let i = H.nextUnattemptedPlaybackRoute
        ? H.nextUnattemptedPlaybackRoute(o.routePlan, o.attemptedRoutes)
        : o.routePlan.find((e) => !o.attemptedRoutes.has(e));
      i
        ? (Q(
            `播放异常，切换${i === `hls` ? `HLS` : i === `transcode` ? `转码` : `原始流`}`,
          ),
          setTimeout(() => K(e, { context: o, route: i }), 0))
        : (M(!1), Q(`当前资源加载失败，自动下一条`), W(!0));
    };
  (console.info(`[play:${f}] start`, {
    activeRoute: s,
    routePlan: o.routePlan,
    attemptedRoutes: Array.from(o.attemptedRoutes),
  }),
    V(f, `start`, e, c || `default`, s));
  let C = await pt(l, s, signal);
  if (d !== A.mediaState.playRequestToken) return;
  V(f, "probe", e, String(C.status || 0), s);
  if (!C.ok) {
    let e = H.isTerminalPlaybackError
      ? H.isTerminalPlaybackError(C.errorType)
      : !1;
    S(C.errorType || `http_${C.status || 0}`, {
      terminal: e || [401, 403, 404].includes(C.status),
    });
    return;
  }
  (s === `direct` &&
    !C.rangeSupported &&
    V(f, `direct_range_degraded`, e, `http_${C.status || 0}`, s),
    (h = setTimeout(
      () => {
        p || document.hidden || run.paused || S(`startup_timeout`);
      },
      Math.max(
        100,
        Math.min(
          s === "direct" ? 4000 : s === "hls" ? 8000 : 12000,
          run.deadline - performance.now() - (s === "hls" ? 3000 : 0),
        ),
      ),
    )));
  let w = s === `hls` || /\.m3u8(\?|$)/i.test(l);
  try {
    A.dp = new Artplayer({
      container: i,
      url: l,
      autoplay: !0,
      loop: !1,
      muted: A.isMuted,
      poster: e.img_url || ``,
      setting: !0,
      volume: 0.7,
      fullscreenWeb: !0,
      airplay: !0,
      pip: !0,
      playsInline: !0,
      type: w ? `m3u8` : `mp4`,
      customType: {
        m3u8: function (t, n) {
          if (Hls.isSupported()) {
            let r = new Hls({
              enableWorker: !0,
              lowLatencyMode: !1,
              startPosition: 0,
              backBufferLength: 30,
              maxBufferLength: 24,
              maxBufferHole: 0.1,
            });
            r.once(Hls.Events.MANIFEST_PARSED, () => {
              if (!m) V(f, "manifest", e, "", s);
            });
            r.once(Hls.Events.FRAG_BUFFERED, () => {
              if (!m) V(f, "first_segment", e, "", s);
            });
            (r.loadSource(n),
              r.attachMedia(t),
              (t._hls = r),
              (A.mediaState.hlsInstance = r),
              r.on(Hls.Events.ERROR, function (t, n) {
                if (!n.fatal || m) return;
                if ([401, 403, 404, 503, 507].includes(n.response?.code)) {
                  S(n.response.code === 404 ? "not_found" : "upstream_busy", {
                    terminal: true,
                  });
                  return;
                }
                V(
                  f,
                  `hls_error`,
                  e,
                  `${n.type || `unknown`}:${n.details || ``}`,
                  s,
                );
                let i = H.classifyHlsFatalError
                  ? H.classifyHlsFatalError({
                      type: n.type,
                      mediaRecoveries: o.hlsMediaRecoveries,
                    })
                  : { action: `next_route`, reason: `hls_fatal_${n.type}` };
                if (i.action === `recover_media`) {
                  ((o.hlsMediaRecoveries += 1),
                    V(f, `hls_recover_media`, e, i.reason, s));
                  try {
                    r.recoverMediaError();
                  } catch {
                    S(`hls_recover_media_failed`);
                  }
                } else S(i.reason);
              }));
          } else
            t.canPlayType(`application/vnd.apple.mpegurl`)
              ? ((t.src = n), (A.mediaState.hlsInstance = null))
              : S(`hls_not_supported`);
        },
      },
    });
  } catch (e) {
    S(`player_init:${String((e && e.message) || e || ``)}`);
    return;
  }
  N();
  let T = A.dp.video;
  if (((y = T), !T)) {
    S(`video_element_missing`);
    return;
  }
  let E = typeof T.requestVideoFrameCallback == `function`;
  ((T.muted = A.isMuted),
    (T.playsInline = !0),
    T.setAttribute(`playsinline`, `true`),
    T.setAttribute(`webkit-playsinline`, `true`),
    T.setAttribute(`x5-playsinline`, `true`),
    (T.preload = `metadata`));
  let D = () => {
      ((ee = Date.now()),
        (b = 0),
        g && clearTimeout(g),
        (g = null),
        p && !A.mediaState.seekInFlight && M(!1));
    },
    oe = (e) => {
      document.hidden ||
        T.paused ||
        T.ended ||
        A.mediaState.seekInFlight ||
        ((b ||= Date.now()),
        g && clearTimeout(g),
        (g = setTimeout(() => {
          !document.hidden &&
            (H.shouldTriggerPlaybackWatchdog
              ? H.shouldTriggerPlaybackWatchdog({
                  now: Date.now(),
                  stalledAt: b,
                  lastProgressAt: ee,
                  timeoutMs: 8e3,
                  readyState: T.readyState,
                  paused: T.paused,
                  ended: T.ended,
                  seeking: A.mediaState.seekInFlight,
                })
              : T.readyState < 3) &&
            S(`watchdog_${e}`);
        }, 8100)));
    },
    O = () => {
      if (
        m ||
        d !== A.mediaState.playRequestToken ||
        (s !== `direct` && s !== `hls`)
      )
        return;
      _ && clearTimeout(_);
      let e = s === `hls` ? 6e3 : 8100;
      _ = setTimeout(() => {
        if (m || d !== A.mediaState.playRequestToken) return;
        if (document.hidden || T.paused || T.seeking) {
          O();
          return;
        }
        let t =
            typeof T.getVideoPlaybackQuality == `function`
              ? T.getVideoPlaybackQuality()
              : null,
          n =
            ne > 0 ||
            Number(t?.totalVideoFrames || 0) > 0 ||
            Number(T.webkitDecodedFrameCount || 0) > 0;
        s === `hls` && !n && Number(T.currentTime || 0) > 0.5
          ? ie(`hls_no_video_frames`)
          : H.shouldTriggerNoFrameWatchdog &&
              H.shouldTriggerNoFrameWatchdog({
                route: s,
                now: Date.now(),
                playbackStartedAt: te,
                lastFrameAt: ne,
                currentTime: T.currentTime,
                videoWidth: T.videoWidth,
                videoHeight: T.videoHeight,
                frameCallbackSupported: E,
                timeoutMs: e,
                paused: T.paused,
                ended: T.ended,
                seeking: A.mediaState.seekInFlight,
              })
            ? S(`no_video_frames`)
            : m || O();
      }, e);
    },
    k = () => {
      !m &&
        E &&
        v === null &&
        (v = T.requestVideoFrameCallback(() => {
          if (!m && !ne) {
            clearTimeout(run.timer);
            V(f, "first_frame", e, "", s);
          }
          ((v = null), (ne = Date.now()), k());
        }));
    };
  const listen = (name, fn, options = {}) =>
    T.addEventListener(name, fn, { ...options, signal: events.signal });
  document.addEventListener(
    "visibilitychange",
    () => {
      if (document.hidden) {
        clearTimeout(run.timer);
        clearTimeout(h);
      } else if (!p && !run.paused) arm();
    },
    { signal: events.signal },
  );
  (listen(
    `loadedmetadata`,
    () => {
      if (o.resumeTime > 0 && Number.isFinite(T.duration))
        try {
          T.currentTime = Math.min(
            o.resumeTime,
            Math.max(0, T.duration - 0.05),
          );
        } catch {}
    },
    { once: !0 },
  ),
    listen(
      `canplay`,
      () => {
        (D(),
          V(f, `canplay`, e, ``, s),
          Promise.resolve(T.play()).catch(() => {
            if (m) return;
            T.muted = true;
            T.play().catch((err) => {
              if (!m && err.name === "NotAllowedError") {
                run.paused = true;
                clearTimeout(h);
                clearTimeout(run.timer);
                M(false);
                Q("请点击播放");
              }
            });
          }));
      },
      { once: !0 },
    ),
    listen(`playing`, () => {
      run.paused = false;
      if (!E || ne) clearTimeout(run.timer);
      ((p = !0),
        (te = Date.now()),
        k(),
        O(),
        D(),
        h && clearTimeout(h),
        (h = null),
        V(f, `playing`, e, ``, s),
        M(!1));
    }),
    listen(`timeupdate`, () => {
      if (!E && !ne && T.currentTime > 0 && T.videoWidth > 0) {
        ne = Date.now();
        V(f, "frame_proxy", e, "", s);
      }
      let t = document.getElementById(`progressBar`);
      (t.setAttribute(
        `aria-valuenow`,
        String(Math.round((T.currentTime / (T.duration || 1)) * 100)),
      ),
        t.setAttribute(`aria-valuetext`, Math.floor(T.currentTime) + `秒`),
        D(),
        T.duration &&
          (document.getElementById(`progressCurrent`).style.width =
            (T.currentTime / T.duration) * 100 + `%`),
        Date.now() - re >= 5e3 &&
          ((re = Date.now()), lt(e?.playback_session?.session_id, T)));
    }),
    listen(`progress`, D),
    listen(`seeking`, () => {
      ((A.mediaState.seekInFlight = !0), M(!0));
    }),
    listen(`seeked`, () => {
      ((A.mediaState.seekInFlight = !1), D(), M(!1));
    }),
    listen(`waiting`, () => {
      (M(!0), V(f, `waiting`, e, ``, s), oe(`waiting`));
    }),
    listen(`stalled`, () => {
      (M(!0), V(f, `stalled`, e, ``, s), oe(`stalled`));
    }),
    listen(`pause`, () => {
      if (!T.error) {
        run.paused = true;
        clearTimeout(run.timer);
        clearTimeout(h);
      }
      (g && clearTimeout(g), (g = null));
    }),
    listen(`ended`, () => {
      (x(),
        lt(e?.playback_session?.session_id, T, !0),
        d === A.mediaState.playRequestToken &&
          ((T.currentTime = 0), Promise.resolve(A.dp.play()).catch(() => {})));
    }),
    listen(`error`, () => {
      let e = T.error;
      S(e ? `video_error_${e.code}` : `video_error`);
    }),
    A.dp.on(`error`, (e, t) => {
      t >= Artplayer.RECONNECT_TIME_MAX && S(`artplayer_reconnect_exhausted`);
    }));
}
