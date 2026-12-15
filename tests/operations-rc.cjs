const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const p = await browser.newPage();
    const errors = [],
      events = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.on("request", (r) => {
      if (r.url().endsWith("/playback-debug"))
        events.push(r.postDataJSON().phase);
    });
    await p.goto("http://127.0.0.1:39874/");
    await p.waitForFunction(
      () =>
        navigator.serviceWorker.controller &&
        window.TikplayerApp?.state.dp?.video?.currentTime > 0.1,
    );
    const asset = require("../web/build.json").assets.find((x) =>
      x.startsWith("schedule-"),
    );
    await p.evaluate(async (asset) => {
      const schedule = await import("/assets/" + asset);
      const s = TikplayerApp.state;
      const m = s.videoStack[s.currentIndex];
      s.playMode = "folder";
      s.videoStack = [
        m,
        {
          ...m,
          raw_path: "/next.mp4",
          url: m.url.replace("demo", "next"),
          playback_session: null,
        },
      ];
      s.currentIndex = 0;
      const op = {
        operationId: "simulated-move",
        kind: "move",
        origin: { path: m.raw_path, sourceKey: m.source },
      };
      schedule.remember(op);
      s.dp.video.dispatchEvent(new Event("error"));
      if (s.dp !== null) throw Error("did not detach");
      op.status = "confirmed";
      schedule.finish(op);
      for (let i = 0; i < 2; i++)
        document.dispatchEvent(
          new CustomEvent("operationconfirmed", { detail: op }),
        );
    }, asset);
    await p.waitForFunction(
      () => TikplayerApp.state.dp?.video?.currentTime > 0.1,
    );
    assert.deepEqual(
      await p.evaluate(() => {
        const s = TikplayerApp.state;
        return [
          s.currentIndex,
          s.videoStack.length,
          s.dp.video.currentSrc.includes("/next.mp4"),
        ];
      }),
      [0, 1, true],
    );
    assert.ok(events.includes("operation_wait"));
    assert.deepEqual(errors, []);
    console.log("confirmed move interruption and duplicate notification: OK");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
