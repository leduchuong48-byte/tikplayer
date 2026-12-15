const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    const page = await browser.newPage();
    const errors = [],
      events = [];
    page.on("pageerror", (e) => {
      console.error(e.message);
      errors.push(e.message);
    });
    page.on("request", (r) => {
      if (r.url().endsWith("/playback-debug")) events.push(r.postDataJSON());
    });
    page.on("response", (r) => {
      if (r.status() >= 400) console.log(r.status(), new URL(r.url()).pathname);
    });
    await page.goto("http://127.0.0.1:39874/");
    const frame = async (mode) => {
      await page.waitForFunction(
        (m) => {
          const v = document.querySelector("#player video");
          return (
            v &&
            v.currentTime > 0.05 &&
            v.videoWidth > 0 &&
            !v.paused &&
            (m === "hls"
              ? v.src.startsWith("blob:")
              : v.src.includes(m === "direct" ? "/v1/stream" : "/v1/transcode"))
          );
        },
        mode,
        { timeout: 14500 },
      );
    };
    try {
      await frame("direct");
      console.log(
        "loaded",
        await page.evaluate(() => [Hls.version, Artplayer.version]),
      );
      await page.waitForFunction(
        () => navigator.serviceWorker.controller !== null,
        null,
        { timeout: 5000 },
      );
      for (const route of ["hls", "transcode", "direct"]) {
        await page.evaluate((mode) => {
          const s = TikplayerApp.state,
            m = s.videoStack[s.currentIndex];
          s.useTranscode = mode === "transcode";
          const name = mode === "hls" ? "demo.mkv" : "demo.mp4";
          for (const k of ["url", "hls_url", "transcode_url", "raw_path"])
            m[k] = m[k].replace(/demo\.(mp4|mkv)/, name);
          document.getElementById("playbackRetry").click();
        }, route);
        await frame(route);
        console.log("frame", route);
      }
      await page.evaluate(() => {
        for (let i = 0; i < 100; i++)
          document.getElementById("playbackRetry").click();
      });
      await frame("direct");
      assert.equal(await page.locator("#player video").count(), 1);
      assert.deepEqual(errors, []);
      console.log(
        "events",
        events
          .filter((x) => x.phase === "first_frame")
          .map((x) => [x.mode, x.elapsed_ms]),
      );
    } catch (e) {
      console.log(
        await page.evaluate(() => [
          document.getElementById("playbackErrorText").innerText,
          window.TikplayerApp?.state.currentTab,
          document.querySelector("video")?.src,
          window.Hls?.version,
        ]),
        events.slice(-5),
      );
      throw e;
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
