"""Regressions for release review findings; all storage I/O is simulated."""
import asyncio
import hashlib
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

import main


class ReleaseSafetyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.patch("DATA_DIR", self.temp.name)

    def patch(self, name, value):
        patcher = patch.object(main, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def prepare_move(self, verified):
        self.patch("alist_instances", {"NAS": {
            "url": "http://storage.test:5244", "token": "private-token",
            "conf": {"driver": "openlist", "username": "user", "password": "private-password"}}})
        client = MagicMock()
        client.post = AsyncMock(return_value=httpx.Response(200, json={"code": 200}))
        self.patch("shared_http_client", client)
        self.patch("_probe_media_exists", AsyncMock(return_value=(True, None)))
        self.patch("_verify_move_committed", AsyncMock(return_value=(verified, "verification pending", {
            "src_exists": not verified, "dst_exists": verified})))
        self.patch("_is_path_in_any_random_scope", lambda path: False)
        eviction = self.patch("_evict_media_by_backend_path", MagicMock(return_value=1))
        self.patch("request_reload", AsyncMock(return_value={}))
        return client, eviction

    async def test_pending_move_does_not_evict_source_or_destination(self):
        client, eviction = self.prepare_move(verified=False)
        result = await main.move_video({"source": "NAS", "src_path": "/media/clip.mp4", "dst_dir": "/archive"})
        self.assertEqual("pending", result["status"])
        self.assertEqual(0, result["evicted_old"])
        self.assertEqual(0, result["evicted_dst"])
        client.post.assert_awaited_once()
        eviction.assert_not_called()

    async def test_verified_move_still_updates_index_and_requests_refresh(self):
        _, eviction = self.prepare_move(verified=True)
        result = await main.move_video({"source": "NAS", "src_path": "/media/clip.mp4", "dst_dir": "/archive"})
        self.assertEqual("confirmed", result["status"])
        self.assertEqual(2, eviction.call_count)
        self.assertEqual(["/media/clip.mp4", "/archive/clip.mp4"],
                         [call.args[1] for call in eviction.call_args_list])
        main.request_reload.assert_awaited_once()

    def test_public_url_removes_embedded_credentials_query_and_fragment(self):
        url = main._public_source_url("http://alice:p%40ssword@storage.test:5244/dav?token=private#secret")
        self.assertEqual("http://storage.test:5244/dav", url)
        self.assertEqual("https://storage.test/dav", main._public_source_url("https://storage.test/dav"))

    async def test_public_sources_dto_omits_unknown_secret_fields_and_redacts_url(self):
        source = {"name": "NAS", "url": "http://alice:embedded-private@storage.test:5244/dav?token=url-private#private-fragment",
                  "driver": "webdav", "username": "hidden-user", "password": "hidden-password",
                  "root_path": "/media", "selected_paths": ["/media"], "random_enabled": True,
                  "access_token": "unknown-private-token", "private_settings": {"secret": "nested-private"}}
        self.patch("load_config", lambda: [source])
        self.patch("source_health", {})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url="http://test") as client:
            response = await client.get("/v1/sources")
        self.assertEqual(200, response.status_code)
        payload = response.json()
        self.assertEqual("http://storage.test:5244/dav", payload[0]["url"])
        serialized = json.dumps(payload)
        for value in ("alice", "embedded-private", "url-private", "private-fragment", "hidden-user",
                      "hidden-password", "unknown-private-token", "nested-private"):
            self.assertNotIn(value, serialized)
        for key in ("username", "password", "access_token", "private_settings"):
            self.assertNotIn(key, payload[0])

    async def test_new_source_urls_with_embedded_secrets_are_rejected_before_save(self):
        self.patch("load_config", lambda: [])
        save = self.patch("save_config", MagicMock())
        reload = self.patch("request_reload", AsyncMock(return_value={}))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url="http://test") as client:
            for url in ("http://user:password@storage.test/dav", "http://storage.test/dav?token=secret",
                        "http://storage.test/dav#secret"):
                with self.subTest(url=url):
                    response = await client.post("/v1/sources", json={"name": "NAS", "url": url})
                    self.assertIn(response.status_code, {400, 422})
        save.assert_not_called()
        reload.assert_not_awaited()

    async def test_parallel_root_verification_keeps_both_persisted_samples(self):
        both_probes_started = asyncio.Event()
        arrived = 0

        async def fingerprint(_client, url, **kwargs):
            nonlocal arrived
            arrived += 1
            if arrived == 2:
                both_probes_started.set()
            # Both tasks have read the original empty JSON before either writes.
            await asyncio.wait_for(both_probes_started.wait(), timeout=1)
            return {"size": 10000, "sha256": hashlib.sha256(url.encode()).hexdigest()}

        async def details(_client, _base, _token, path):
            return {"raw_url": "http://files.test" + path}, None

        self.patch("range_fingerprint", fingerprint)
        with patch.object(main.AlistHelper, "get_file_details_with_error", details):
            tasks = []
            expected = {}
            for name, root in (("NAS-A", "/root-a"), ("NAS-B", "/root-b")):
                src = {"name": name, "url": "http://storage.test:5244", "driver": "openlist"}
                entry = {"path": root + "/sample.mp4"}
                instance = {"token": "private-token", "conf": {}}
                tasks.append(main._verify_root_sample(object(), src, instance, root, [entry]))
                expected[hashlib.sha256((name + "|" + root).encode()).hexdigest()] = entry["path"]
            results = await asyncio.gather(*tasks)
        self.assertEqual([True, True], results)
        with open(os.path.join(self.temp.name, "root_canaries.json"), encoding="utf-8") as stream:
            saved = json.load(stream)
        self.assertEqual(set(expected), set(saved))
        for key, path in expected.items():
            self.assertEqual(path, saved[key]["path"])
            self.assertEqual(10000, saved[key]["fingerprint"]["size"])


if __name__ == "__main__":
    unittest.main()
