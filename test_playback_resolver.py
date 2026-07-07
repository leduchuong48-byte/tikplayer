import unittest
import time
from unittest.mock import AsyncMock, patch

import main


class PlaybackResolverTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.originals = {
            "alist_instances": main.alist_instances,
            "shared_http_client": main.shared_http_client,
            "stream_events": main.stream_events,
            "stream_counters": main.stream_counters,
            "video_pool": main.video_pool,
        }
        self.addCleanup(self._restore_globals)
        main.alist_instances = {
            "Disk": {
                "url": "https://alist.example.com",
                "token": "token-1",
                "conf": {"username": "example-user", "password": "example-password"},
            }
        }
        main.shared_http_client = object()
        main.stream_events.clear()
        main.stream_counters = {
            "resolve_attempts": 0,
            "resolve_success": 0,
            "resolve_fail": 0,
            "fail_reasons": {},
            "evicted_stale": 0,
            "last_prune": {},
        }

    def _restore_globals(self):
        main.alist_instances = self.originals["alist_instances"]
        main.shared_http_client = self.originals["shared_http_client"]
        main.stream_events = self.originals["stream_events"]
        main.stream_counters = self.originals["stream_counters"]
        main.video_pool = self.originals["video_pool"]

    async def test_webdav_redirect_failure_returns_proxy_fallback(self):
        err = "failed link: failed get link: redirect failed, status: 200"

        with patch.object(
            main.AlistHelper,
            "get_file_details_with_error",
            AsyncMock(return_value=(None, err)),
        ):
            result = await main.resolve_media_playback("Disk", "/media/videos/episode-001.mp4")

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.mode, "alist_proxy")
        self.assertIn("/d/media/videos/episode-001.mp4", result.url)
        self.assertEqual(result.error_type, "link_generation_failed")

        health = main._stream_health_snapshot(600)
        self.assertEqual(health["window_fail_reasons"], {})
        self.assertEqual(health["resolve_success"], 1)

    async def test_object_not_found_is_structured_and_evicts_pool(self):
        main.video_pool = [{"source": "Disk", "path": "/disk/missing.mp4"}]

        with patch.object(
            main.AlistHelper,
            "get_file_details_with_error",
            AsyncMock(return_value=(None, "object not found")),
        ):
            result = await main.resolve_media_playback("Disk", "/disk/missing.mp4")

        self.assertEqual(result.status, "not_found")
        self.assertEqual(result.error_type, "not_found")
        self.assertEqual(main.video_pool, [])

    async def test_token_error_refreshes_before_resolving_raw_url(self):
        calls = [
            (None, "token is invalidated"),
            ({"raw_url": "https://files.example.com/video.mp4"}, None),
        ]

        async def get_details(*_args):
            return calls.pop(0)

        with patch.object(main.AlistHelper, "get_file_details_with_error", get_details), patch(
            "main.get_source_token", AsyncMock(return_value=("token-2", None))
        ) as refresh:
            result = await main.resolve_media_playback("Disk", "/disk/ok.mp4")

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.mode, "raw_url")
        self.assertEqual(result.url, "https://files.example.com/video.mp4")
        self.assertEqual(main.alist_instances["Disk"]["token"], "token-2")
        refresh.assert_awaited_once()

    def test_random_candidates_exclude_source_after_consecutive_failures(self):
        main.video_pool = [
            {"source": "Disk", "path": "/disk/bad.mp4"},
            {"source": "Backup", "path": "/backup/ok.mp4"},
        ]
        main.alist_instances["Backup"] = {
            "url": "https://alist.example.com",
            "token": "token-1",
            "conf": {},
        }
        now = time.time()
        for offset in range(3):
            main.stream_events.append({
                "ts": now - offset,
                "ok": False,
                "source": "Disk",
                "reason": "upstream_unavailable",
            })

        candidates = main._random_video_candidates()

        self.assertEqual(candidates, [{"source": "Backup", "path": "/backup/ok.mp4"}])


if __name__ == "__main__":
    unittest.main()
