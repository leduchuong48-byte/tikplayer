import asyncio
import time
import unittest
from unittest.mock import AsyncMock, patch

import main


class HlsResourceGovernanceTest(unittest.TestCase):
    def test_safe_default_limits_are_enabled(self):
        self.assertEqual(main.HLS_MAX_ACTIVE_SESSIONS, 2)
        self.assertEqual(main.HLS_ACTIVE_IDLE_TTL_SECONDS, 30)
        self.assertEqual(main.HLS_COMPLETED_TTL_SECONDS, 300)
        self.assertEqual(main.HLS_PRUNE_INTERVAL_SECONDS, 10)

    def test_active_session_expires_after_idle_timeout(self):
        now = time.time()
        info = {"last_access": now - 31, "created_at": now - 120, "consumer_seen": True}
        self.assertEqual(
            main._hls_session_expiry_reason(info, now=now, process_alive=True),
            "active_idle",
        )

    def test_completed_session_uses_longer_retention(self):
        now = time.time()
        recent = {"last_access": now - 120, "created_at": now - 300}
        old = {"last_access": now - 301, "created_at": now - 400}
        self.assertEqual(main._hls_session_expiry_reason(recent, now=now, process_alive=False), "")
        self.assertEqual(
            main._hls_session_expiry_reason(old, now=now, process_alive=False),
            "completed_expired",
        )

    def test_health_snapshot_contains_resource_metrics(self):
        snapshot = main._hls_health_snapshot()
        for key in (
            "hls_active",
            "hls_waiting",
            "hls_sessions",
            "hls_started",
            "hls_failed",
            "hls_queued_total",
            "hls_capacity_rejected",
            "hls_pruned",
            "hls_disk_bytes",
        ):
            self.assertIn(key, snapshot)

    def test_playback_debug_path_is_privacy_safe(self):
        raw = "/private/example/video.mp4"
        safe = main._safe_playback_debug_path(raw)
        self.assertNotIn("private", safe)
        self.assertNotIn("video.mp4", safe)
        self.assertEqual(len(safe), 12)

    def test_session_lock_is_stable_after_session_removal(self):
        session_id = "stable-lock"
        main.hls_session_locks.pop(session_id, None)
        lock = main._get_hls_session_lock(session_id)
        main.hls_sessions[session_id] = {"process": None}

        main._remove_hls_session(session_id)

        self.assertIs(main._get_hls_session_lock(session_id), lock)
        main.hls_session_locks.pop(session_id, None)


class HlsCapacityQueueTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.original_capacity_lock = main.hls_capacity_lock
        self.original_capacity_condition = main.hls_capacity_condition
        main.hls_capacity_lock = asyncio.Lock()
        main.hls_capacity_condition = asyncio.Condition(main.hls_capacity_lock)
        self.addCleanup(setattr, main, "hls_capacity_lock", self.original_capacity_lock)
        self.addCleanup(setattr, main, "hls_capacity_condition", self.original_capacity_condition)

    async def test_waiter_queues_until_capacity_becomes_available(self):
        original_max = main.HLS_MAX_ACTIVE_SESSIONS
        original_timeout = main.HLS_CAPACITY_WAIT_TIMEOUT_SECONDS
        original_sessions = main.hls_sessions
        original_waiting = main.hls_capacity_waiting
        original_counters = main.hls_counters
        self.addCleanup(setattr, main, "HLS_MAX_ACTIVE_SESSIONS", original_max)
        self.addCleanup(setattr, main, "HLS_CAPACITY_WAIT_TIMEOUT_SECONDS", original_timeout)
        self.addCleanup(setattr, main, "hls_sessions", original_sessions)
        self.addCleanup(setattr, main, "hls_capacity_waiting", original_waiting)
        self.addCleanup(setattr, main, "hls_counters", original_counters)

        class Process:
            def __init__(self):
                self.returncode = None

            def poll(self):
                return self.returncode

        process = Process()
        main.HLS_MAX_ACTIVE_SESSIONS = 1
        main.HLS_CAPACITY_WAIT_TIMEOUT_SECONDS = 2
        main.hls_sessions = {
            "active": {
                "state": "ready",
                "process": process,
                "created_at": time.time(),
                "last_access": time.time(),
            }
        }
        main.hls_capacity_waiting = 0
        main.hls_counters = {
            "started": 0,
            "failed": 0,
            "queued_total": 0,
            "capacity_rejected": 0,
            "pruned": 0,
        }

        waiter = asyncio.create_task(
            main._reserve_hls_capacity("queued", "Disk", "/queued.mp4", "default")
        )
        await asyncio.sleep(0.05)
        self.assertEqual(main._hls_health_snapshot()["hls_waiting"], 1)

        process.returncode = 0
        await main._notify_hls_capacity_waiters()
        await asyncio.wait_for(waiter, timeout=1)

        self.assertEqual(main.hls_capacity_waiting, 0)
        self.assertEqual(main.hls_sessions["queued"]["state"], "starting")
        self.assertEqual(main.hls_counters["queued_total"], 1)

    async def test_concurrent_session_creation_respects_capacity_queue(self):
        original_max = main.HLS_MAX_ACTIVE_SESSIONS
        original_timeout = main.HLS_CAPACITY_WAIT_TIMEOUT_SECONDS
        original_sessions = main.hls_sessions
        original_locks = main.hls_session_locks
        original_waiting = main.hls_capacity_waiting
        original_counters = main.hls_counters
        self.addCleanup(setattr, main, "HLS_MAX_ACTIVE_SESSIONS", original_max)
        self.addCleanup(setattr, main, "HLS_CAPACITY_WAIT_TIMEOUT_SECONDS", original_timeout)
        self.addCleanup(setattr, main, "hls_sessions", original_sessions)
        self.addCleanup(setattr, main, "hls_session_locks", original_locks)
        self.addCleanup(setattr, main, "hls_capacity_waiting", original_waiting)
        self.addCleanup(setattr, main, "hls_counters", original_counters)

        class Process:
            def __init__(self):
                self.returncode = None

            def poll(self):
                return self.returncode

        processes = []

        def start_process(*_args, **_kwargs):
            process = Process()
            processes.append(process)
            return process, "cpu"

        main.HLS_MAX_ACTIVE_SESSIONS = 1
        main.HLS_CAPACITY_WAIT_TIMEOUT_SECONDS = 2
        main.hls_sessions = {}
        main.hls_session_locks = {}
        main.hls_capacity_waiting = 0
        main.hls_counters = {
            "started": 0,
            "failed": 0,
            "queued_total": 0,
            "capacity_rejected": 0,
            "pruned": 0,
        }
        resolved = main.PlaybackResolveResult(
            status="ok",
            url="http://upstream/video.mp4",
            source="Disk",
            path="/video.mp4",
        )

        with patch("main.resolve_media_playback", AsyncMock(return_value=resolved)), patch(
            "main._head_resolved_media", AsyncMock(return_value={})
        ), patch("main._hls_input_for_source", return_value=(resolved.url, None)), patch(
            "main._get_media_profile", AsyncMock(return_value={"has_video": True, "direct_safe": False})
        ), patch("main._start_hls_process", side_effect=start_process):
            first_id = await main._ensure_hls_session("Disk", "/one.mp4")
            second = asyncio.create_task(main._ensure_hls_session("Disk", "/two.mp4"))
            await asyncio.sleep(0.05)

            self.assertFalse(second.done())
            self.assertEqual(main.hls_capacity_waiting, 1)

            processes[0].returncode = 0
            await main._notify_hls_capacity_waiters()
            second_id = await asyncio.wait_for(second, timeout=1)

        self.assertNotEqual(first_id, second_id)
        self.assertEqual(len(processes), 2)
        self.assertEqual(main.hls_counters["started"], 2)
        self.assertEqual(main.hls_counters["queued_total"], 1)
        self.assertEqual(main.hls_counters["capacity_rejected"], 0)


if __name__ == "__main__":
    unittest.main()
