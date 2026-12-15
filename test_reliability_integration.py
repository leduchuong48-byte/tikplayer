"""Exercise real refresh/catalog/routes together with protocol I/O mocked out.

Run in the application's dependency environment. These tests use an isolated
SQLite database and never contact a storage server or start the app lifespan.
"""
import asyncio
from collections import deque
from copy import deepcopy
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

import main
from catalog import CatalogStore
from scanner import ScanResult


def source(name="NAS", roots=None):
    roots = roots or ["/media"]
    return {"name": name, "url": "http://storage.test:5244", "driver": "openlist",
            "username": "test-user", "password": "private-source-password",
            "root_path": roots[0], "selected_paths": roots, "random_enabled": True}


def media(root="/media", name="existing.mp4", source_name="NAS"):
    return {"source": source_name, "path": root + "/" + name, "type": "video", "thumb": ""}


class _StreamContext:
    async def __aenter__(self):
        return httpx.Response(206, headers={"Content-Range": "bytes 0-0/10", "Content-Length": "1"},
                              content=b"x", request=httpx.Request("GET", "http://files.test/file.mp4"))

    async def __aexit__(self, *args):
        return False


class ReliabilityIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = CatalogStore(os.path.join(self.temp.name, "catalog.sqlite3"))
        self.store.initialize()
        self.config = [source()]
        self.patchers = []
        globals_to_isolate = {
            "CATALOG_STORE": self.store, "source_health": {},
            "DATA_DIR": self.temp.name, "CATALOG_READ_ENABLED": True,
            "video_pool": [], "alist_instances": {},
            "scan_lock": asyncio.Lock(), "reload_state_lock": asyncio.Lock(),
            "initial_reload_complete_event": asyncio.Event(),
            "reload_state": deepcopy(main.reload_state), "stream_events": deque(maxlen=5000),
            "stream_counters": deepcopy(main.stream_counters),
            "shared_http_client": MagicMock(),
        }
        for name, value in globals_to_isolate.items():
            self._patch(name, value)
        self.load_config = self._patch("load_config", lambda: deepcopy(self.config))
        self.login = self._patch("get_source_token", AsyncMock(return_value=("private-source-token", None)))
        self.scan = self._patch("deep_scan_alist", AsyncMock(return_value=ScanResult([media()], True)))
        self._patch("_verify_root_sample", AsyncMock(return_value=True))
        self._patch("_reload_set_progress", AsyncMock())
        # Resolution has no startup wait once a baseline scan is available.
        main.initial_reload_complete_event.set()

    def _patch(self, name, value):
        patcher = patch.object(main, name, value, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        return value

    @staticmethod
    def pool_paths():
        return {(row["source"], row["path"]) for row in main.video_pool}

    async def baseline(self):
        result = await main._run_reload_once()
        self.assertEqual("success", result["status"])
        self.assertTrue(main.video_pool)

    async def test_scan_timeout_keeps_published_directory_and_reports_failure(self):
        await self.baseline()
        before = self.pool_paths()
        self.scan.side_effect = TimeoutError("simulated storage timeout")
        result = await main._run_reload_once()
        self.assertIn(result["status"], {"failed", "degraded"})
        self.assertEqual(before, self.pool_paths())
        self.assertEqual(before, {(x["source"], x["path"]) for x in self.store.load_pool()})
        self.assertNotEqual("success", self.store.get_status()[0]["status"])

    async def test_partial_root_failure_keeps_that_snapshot_and_publishes_other_root(self):
        self.config = [source(roots=["/media", "/other"])]

        async def first_scan(_client, _url, _token, root, _name):
            return ScanResult([media(root)], True)

        self.scan.side_effect = first_scan
        await self.baseline()

        async def partial_scan(_client, _url, _token, root, _name):
            if root == "/media":
                return ScanResult([media(root, "partial-must-not-publish.mp4")], False,
                                  "listing_failed", [root + "/unreachable"])
            return ScanResult([media(root), media(root, "new.mp4")], True)

        self.scan.side_effect = partial_scan
        result = await main._run_reload_once()
        self.assertEqual("degraded", result["status"])
        self.assertEqual({("NAS", "/media/existing.mp4"), ("NAS", "/other/existing.mp4"),
                          ("NAS", "/other/new.mp4")}, self.pool_paths())

    async def test_configuration_change_during_scan_rejects_the_old_publication(self):
        await self.baseline()
        before = self.pool_paths()

        async def changed_while_scanning(*args, **kwargs):
            self.config = [source(name="Replacement", roots=["/replacement"])]
            return ScanResult([media(name="obsolete-result.mp4")], True)

        self.scan.side_effect = changed_while_scanning
        result = await main._run_reload_once()
        self.assertEqual("superseded", result["status"])
        self.assertFalse(self.pool_paths() & before)
        self.assertEqual([], self.store.load_pool())
        self.assertNotIn(("NAS", "/media/obsolete-result.mp4"),
                         {(x["source"], x["path"]) for x in self.store.load_pool()})
        with sqlite3.connect(self.store.database_path) as conn:
            stored_paths = {row[0] for row in conn.execute("SELECT path FROM catalog_entries")}
        self.assertIn("/media/existing.mp4", stored_paths)
        self.assertNotIn("/media/obsolete-result.mp4", stored_paths)

    async def test_restart_restores_catalog_without_waiting_for_remote_scan(self):
        await self.baseline()
        before = self.pool_paths()
        self._patch("CATALOG_STORE", CatalogStore(self.store.database_path))
        main.video_pool = []
        main.alist_instances = {}
        main.source_health = {}
        main._restore_catalog_snapshot(deepcopy(self.config))
        self.assertEqual(before, self.pool_paths())
        self.assertIn("NAS", main.alist_instances)
        self.assertEqual(1, self.scan.await_count)

    async def test_all_sources_offline_have_no_random_candidates_but_keep_catalog(self):
        await self.baseline()
        before = self.pool_paths()
        self.login.return_value = (None, "source unavailable")
        result = await main._run_reload_once()
        self.assertIn(result["status"], {"failed", "degraded"})
        self.assertEqual(before, self.pool_paths())
        self.assertEqual([], main._random_video_candidates())
        self.assertTrue(self.store.load_pool())

    async def test_probe_success_and_failure_do_not_change_playback_statistics(self):
        await self.baseline()
        fake_client = MagicMock()
        fake_client.stream.return_value = _StreamContext()
        self._patch("shared_http_client", fake_client)
        before_counters = deepcopy(main.stream_counters)
        with patch.object(main.AlistHelper, "get_file_details_with_error",
                          AsyncMock(return_value=({"raw_url": "http://files.test/file.mp4"}, None))):
            result = await main.playback_canary()
        self.assertTrue(result["ok"])
        self.assertEqual([], list(main.stream_events))
        self.assertEqual(before_counters, main.stream_counters)
        with patch.object(main.AlistHelper, "get_file_details_with_error",
                          AsyncMock(return_value=(None, "upstream unavailable"))):
            result = await main.playback_canary()
        self.assertFalse(result["ok"])
        self.assertEqual([], list(main.stream_events))
        self.assertEqual(before_counters, main.stream_counters)

    async def test_sources_http_dto_never_exposes_password_or_upstream_token(self):
        await self.baseline()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url="http://test") as client:
            response = await client.get("/v1/sources")
        self.assertEqual(200, response.status_code)
        payload = response.json()
        serialized = json.dumps(payload)
        self.assertNotIn("private-source-password", serialized)
        self.assertNotIn("private-source-token", serialized)
        for item in payload:
            self.assertNotIn("password", item)
            self.assertNotIn("token", item)

    async def test_management_routes_do_not_require_any_key(self):
        from starlette.requests import Request
        from starlette.responses import Response
        with patch.dict(os.environ, {'TIKPLAYER_READ_ONLY': '0'}):
            for method, path in [('POST', '/v1/reload'), ('POST', '/v1/sources'),
                                 ('DELETE', '/v1/sources/NAS'), ('POST', '/v1/delete_video'),
                                 ('POST', '/v1/fs/rename')]:
                request = Request({'type': 'http', 'method': method, 'path': path,
                                   'headers': [], 'scheme': 'http', 'server': ('test', 80)})
                next_handler = AsyncMock(return_value=Response(status_code=200))
                response = await main.management_auth(request, next_handler)
                self.assertEqual(200, response.status_code)
                next_handler.assert_awaited_once()

    async def test_gray_instance_still_blocks_management_writes(self):
        with patch.dict(os.environ, {'TIKPLAYER_READ_ONLY': '1'}), patch.object(main, 'save_config') as save:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url='http://test') as client:
                response = await client.post('/v1/sources', json=source())
                self.assertEqual(403, response.status_code)
        save.assert_not_called()

    async def test_reload_http_works_without_management_credentials(self):
        with patch.object(main, "request_reload", AsyncMock(return_value={})) as reload:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                         base_url="http://test") as client:
                response = await client.post("/v1/reload")
        self.assertEqual(200, response.status_code)
        reload.assert_awaited_once()

    async def test_gray_source_picker_remains_readable(self):
        listing = AsyncMock(return_value=([{'name': 'folder', 'is_dir': True}], None))
        with patch.dict(os.environ, {'TIKPLAYER_READ_ONLY': '1'}), patch.object(main.AlistHelper, 'list_files_with_error', listing):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url='http://test') as client:
                response = await client.post('/v1/source/dirs', json={
                    'name': 'NAS', 'use_saved_credentials': True, 'url': self.config[0]['url'],
                    'driver': 'openlist', 'path': '/media'})
        self.assertEqual(200, response.status_code)
        self.assertEqual('/media/folder', response.json()[0]['path'])

    async def test_shadow_mode_scan_failure_keeps_directory_and_checkpoint(self):
        self._patch("CATALOG_READ_ENABLED", False)
        await self.baseline()
        before = self.pool_paths()
        self.scan.return_value = ScanResult([media(name="partial-must-not-publish.mp4")],
                                            False, "listing_failed", ["/media/unreachable"])
        result = await main._run_reload_once()
        self.assertIn(result["status"], {"failed", "degraded"})
        self.assertEqual(before, self.pool_paths())
        self.scan.side_effect = TimeoutError("simulated timeout")
        result = await main._run_reload_once()
        self.assertIn(result["status"], {"failed", "degraded"})
        self.assertEqual(before, self.pool_paths())
        with open(os.path.join(self.temp.name, "directory_checkpoint.json"), encoding="utf-8") as stream:
            saved = json.load(stream)
        self.assertEqual(before, {(row["source"], row["path"]) for row in saved})
        self.assertTrue(self.store.load_pool())

    async def test_shadow_mode_restart_restores_checkpoint_without_reading_sqlite_pool(self):
        self._patch("CATALOG_READ_ENABLED", False)
        await self.baseline()
        before = self.pool_paths()
        # Use an empty shadow database so accidentally loading SQLite cannot pass.
        empty_store = CatalogStore(os.path.join(self.temp.name, "empty-shadow.sqlite3"))
        self._patch("CATALOG_STORE", empty_store)
        main.video_pool = []
        main.alist_instances = {}
        main.source_health = {}
        main._restore_catalog_snapshot(deepcopy(self.config))
        self.assertEqual([], empty_store.load_pool())
        self.assertEqual(before, self.pool_paths())
        self.assertIn("NAS", main.alist_instances)
        self.assertEqual(1, self.scan.await_count)

    async def test_shadow_mode_successful_empty_scan_cannot_clear_directory(self):
        self._patch("CATALOG_READ_ENABLED", False)
        await self.baseline()
        before = self.pool_paths()
        self.scan.return_value = ScanResult([], True)
        for _ in range(2):
            result = await main._run_reload_once()
            self.assertEqual("degraded", result["status"])
            self.assertEqual(before, self.pool_paths())
        with open(os.path.join(self.temp.name, "directory_checkpoint.json"), encoding="utf-8") as stream:
            saved = json.load(stream)
        self.assertEqual(before, {(row["source"], row["path"]) for row in saved})

    async def test_shadow_mode_confirmed_delete_updates_checkpoint_and_does_not_resurrect(self):
        self._patch("CATALOG_READ_ENABLED", False)
        await self.baseline()
        removed = main._evict_media_by_backend_path("http://storage.test:5244", "/media/existing.mp4")
        self.assertEqual(1, removed)
        self.assertEqual(set(), self.pool_paths())
        with open(os.path.join(self.temp.name, "directory_checkpoint.json"), encoding="utf-8") as stream:
            self.assertEqual([], json.load(stream))
        # A stale successful backend list must not undo a confirmed user deletion.
        await main._run_reload_once()
        self.assertEqual(set(), self.pool_paths())
        main._restore_catalog_snapshot(deepcopy(self.config))
        self.assertEqual(set(), self.pool_paths())

    async def test_shadow_mode_does_not_apply_shadow_deletions_even_when_scan_is_superseded(self):
        self._patch("CATALOG_READ_ENABLED", False)
        original = [media(name=f"{i}.mp4") for i in range(10)]
        self.scan.return_value = ScanResult(original, True)
        with patch.object(main.time, "time", return_value=1000) as clock:
            await self.baseline()
            self.scan.return_value = ScanResult(original[:8], True)
            clock.return_value = 1100
            await main._run_reload_once()
            clock.return_value = 1100 + 86400
            await main._run_reload_once()
            self.assertEqual(8, len(self.store.load_pool()))
            self.assertEqual(10, len(main.video_pool))

            async def change_credentials_during_scan(*args, **kwargs):
                self.config[0]["password"] = "changed-password"
                return ScanResult(original[:8], True)

            self.scan.side_effect = change_credentials_during_scan
            clock.return_value += 600
            result = await main._run_reload_once()
        self.assertEqual("superseded", result["status"])
        self.assertEqual(10, len(main.video_pool))
        with open(os.path.join(self.temp.name, "directory_checkpoint.json"), encoding="utf-8") as stream:
            self.assertEqual(10, len(json.load(stream)))


if __name__ == "__main__":
    unittest.main()
