const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const chrome = await chromium.launch({ channel: "chrome" });
  try {
    const page = await chrome.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto("http://127.0.0.1:39874/");
    await page.waitForFunction(
      () =>
        navigator.serviceWorker.controller &&
        TikplayerApp.state.dp?.video?.currentTime > 0.1,
    );
    const results = await page.evaluate(async () => {
      const state = TikplayerApp.state,
        retry = document.getElementById("playbackRetry");
      const media = state.videoStack[state.currentIndex],
        start = async (mode, idx) => {
          state.useTranscode = mode === "transcode";
          const name = "clip" + idx + (mode === "hls" ? ".mkv" : ".mp4");
          media.raw_path = "/" + name;
          for (const key of ["url", "hls_url", "transcode_url"]) {
            let url = new URL(media[key], location.href);
            url.searchParams.set("path", media.raw_path);
            media[key] = url.pathname + url.search;
          }
          const begin = performance.now();
          retry.click();
          return new Promise((resolve, reject) => {
            const timeout = setTimeout(
              () => reject(Error("timeout " + mode + " " + idx)),
              13000,
            );
            const check = () => {
              let video = state.dp?.video;
              if (!video || !video.src) return requestAnimationFrame(check);
              video.requestVideoFrameCallback(() => {
                clearTimeout(timeout);
                const actual = video.src.startsWith("blob:")
                  ? "hls"
                  : video.src.includes("transcode")
                    ? "transcode"
                    : "direct";
                if (actual !== mode || !video.videoWidth)
                  return reject(Error(actual + " instead of " + mode));
                resolve(Math.round(performance.now() - begin));
              });
            };
            check();
          });
        };
      let rows = { direct: [], hls: [], transcode: [] };
      for (let i = 0; i < 30; i++) {
        for (const route of i % 2
          ? ["transcode", "direct", "hls"]
          : ["hls", "direct", "transcode"])
          rows[route].push(await start(route, i));
      }
      for (let i = 0; i < 100; i++) {
        media.raw_path = "/rapid" + i + ".mp4";
        state.useTranscode = false;
        retry.click();
        await new Promise((done) => setTimeout(done, 12));
      }
      await start("direct", "final");
      await new Promise((done) => setTimeout(done, 500));
      return {
        rows,
        count: document.querySelectorAll("#player video").length,
        final: state.dp.video.currentSrc,
      };
    });
    assert.equal(results.count, 1);
    assert.ok(results.final.includes("clipfinal.mp4"));
    assert.deepEqual(errors, []);
    for (let [route, values] of Object.entries(results.rows)) {
      values.sort((a, b) => a - b);
      console.log(
        route,
        "n",
        values.length,
        "median",
        values[14],
        "p95",
        values[28],
        "max",
        values[29],
      );
    }
    console.log(JSON.stringify(results));
  } finally {
    await chrome.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
