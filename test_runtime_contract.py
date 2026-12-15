import asyncio
import pathlib
import unittest

import main


ROOT = pathlib.Path(__file__).resolve().parent


class RuntimeContractTest(unittest.TestCase):
    def test_video_fit_preserves_source_aspect_ratio(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertRegex(
            html,
            r"#player\.landscape-mode \.art-video\s*\{\s*object-fit:\s*contain\s*!important;",
        )
        self.assertRegex(
            html,
            r"(?m)^\s*\.art-video\s*\{\s*object-fit:\s*contain;",
        )
        self.assertNotRegex(
            html,
            r"#player\.landscape-mode \.art-video\s*\{[^}]*object-fit:\s*(?:cover|fill)",
        )
        self.assertIn("classList.remove('landscape-mode')", html)

    def test_startup_scan_runs_in_background(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertNotIn("await startup_reload_task", source)

    def test_readiness_is_exposed_separately_from_process_health(self):
        self.assertFalse(main._app_ready_from_reload_snapshot({
            "total_completed": 0,
            "total_failed": 0,
        }))
        self.assertTrue(main._app_ready_from_reload_snapshot({
            "total_completed": 1,
            "total_failed": 0,
        }))
        self.assertTrue(main._app_ready_from_reload_snapshot({
            "total_completed": 0,
            "total_failed": 1,
        }))

    def test_compose_allows_env_to_override_hls_defaults(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn(
            "TRANSCODE_BACKENDS=${TRANSCODE_BACKENDS:-qsv,vaapi,cpu}",
            compose,
        )
        for name, default in (
            ("TIKPLAYER_HLS_MAX_ACTIVE_SESSIONS", "2"),
            ("TIKPLAYER_HLS_ACTIVE_IDLE_TTL_SECONDS", "30"),
            ("TIKPLAYER_HLS_UNCONSUMED_TTL_SECONDS", "10"),
            ("TIKPLAYER_HLS_COMPLETED_TTL_SECONDS", "300"),
            ("TIKPLAYER_HLS_PRUNE_INTERVAL_SECONDS", "10"),
        ):
            self.assertIn(f"{name}=${{{name}:-{default}}}", compose)

    def test_docker_build_context_excludes_runtime_credentials(self):
        dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
        for entry in (".env", "data/", "sources.json", "backups/"):
            self.assertIn(entry, dockerignore)


class InitialReloadGateTest(unittest.IsolatedAsyncioTestCase):
    async def test_media_resolution_waits_for_initial_reload(self):
        original_event = main.initial_reload_complete_event
        original_instances = main.alist_instances
        self.addCleanup(setattr, main, "initial_reload_complete_event", original_event)
        self.addCleanup(setattr, main, "alist_instances", original_instances)

        main.initial_reload_complete_event = asyncio.Event()
        main.alist_instances = {}
        waiter = asyncio.create_task(
            main._wait_for_initial_reload_if_needed("Disk", timeout_seconds=1)
        )

        await asyncio.sleep(0.05)
        self.assertFalse(waiter.done())

        main.alist_instances = {"Disk": {}}
        main.initial_reload_complete_event.set()
        self.assertTrue(await asyncio.wait_for(waiter, timeout=0.5))


if __name__ == "__main__":
    unittest.main()
