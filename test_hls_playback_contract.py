import unittest
from unittest.mock import AsyncMock, patch

from starlette.datastructures import URL, Headers
from starlette.requests import Request

import main


class DummyRequest:
    url = URL("http://testserver/")


class HlsPlaybackContractTest(unittest.TestCase):
    def test_media_response_exposes_hls_url(self):
        payload = main.build_media_response(
            DummyRequest(),
            {"source": "Nas_web", "path": "/飞牛影音/短剧/一半的我.mp4"},
        )

        encoded_path = "/%E9%A3%9E%E7%89%9B%E5%BD%B1%E9%9F%B3/%E7%9F%AD%E5%89%A7/%E4%B8%80%E5%8D%8A%E7%9A%84%E6%88%91.mp4"
        self.assertEqual(payload["url"], f"/v1/stream?source=Nas_web&path={encoded_path}")
        self.assertEqual(payload["hls_url"], f"/v1/hls/playlist?source=Nas_web&path={encoded_path}")
        self.assertEqual(payload["transcode_url"], f"/v1/transcode?source=Nas_web&path={encoded_path}")

    def test_media_without_thumbnail_does_not_reference_missing_poster(self):
        payload = main.build_media_response(
            DummyRequest(),
            {"source": "Disk", "path": "/disk/video.mp4"},
        )

        self.assertEqual(payload["img_url"], "")

    def test_transcode_accepts_head_without_starting_stream(self):
        routes = {route.path: route for route in main.app.routes if getattr(route, "path", "") == "/v1/transcode"}

        self.assertIn("/v1/transcode", routes)
        self.assertIn("GET", routes["/v1/transcode"].methods)
        self.assertIn("HEAD", routes["/v1/transcode"].methods)

    def test_hls_routes_are_registered(self):
        routes = {getattr(route, "path", ""): route for route in main.app.routes}

        self.assertIn("/v1/hls/playlist", routes)
        self.assertIn("GET", routes["/v1/hls/playlist"].methods)
        self.assertIn("HEAD", routes["/v1/hls/playlist"].methods)
        self.assertIn("/v1/hls/segment/{session}/{name}", routes)

    def test_hls_segment_names_are_strictly_validated(self):
        self.assertTrue(main._is_safe_hls_session_id("abcDEF0123_-"))
        self.assertTrue(main._is_safe_hls_segment_name("seg_00001.ts"))

        self.assertFalse(main._is_safe_hls_session_id("../bad"))
        self.assertFalse(main._is_safe_hls_session_id("bad/name"))
        self.assertFalse(main._is_safe_hls_segment_name("../seg_00001.ts"))
        self.assertFalse(main._is_safe_hls_segment_name("seg_1.ts"))
        self.assertFalse(main._is_safe_hls_segment_name("index.m3u8"))


class StreamRangeContractTest(unittest.IsolatedAsyncioTestCase):
    async def test_range_request_preserves_partial_content_contract(self):
        class Upstream:
            status_code = 206
            headers = Headers({
                "content-type": "video/mp4",
                "content-range": "bytes 0-0/1234",
                "content-length": "1",
                "accept-ranges": "bytes",
            })

            async def aiter_raw(self):
                yield b"x"

        class StreamContext:
            async def __aenter__(self):
                return Upstream()

            async def __aexit__(self, *_args):
                return None

        class Client:
            def stream(self, *_args, **_kwargs):
                return StreamContext()

        request = Request({
            "type": "http",
            "method": "GET",
            "path": "/v1/stream",
            "headers": [(b"range", b"bytes=0-0")],
            "query_string": b"",
            "server": ("testserver", 80),
            "client": ("127.0.0.1", 12345),
            "scheme": "http",
        })
        resolved = main.PlaybackResolveResult(
            status="ok",
            url="http://upstream/video.mp4",
            source="Disk",
            path="/video.mp4",
        )
        original_client = main.shared_http_client
        main.shared_http_client = Client()
        self.addCleanup(setattr, main, "shared_http_client", original_client)

        with patch("main.resolve_media_playback", AsyncMock(return_value=resolved)):
            response = await main.stream_video(request, "Disk", "/video.mp4")
            body = b"".join([chunk async for chunk in response.body_iterator])

        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.headers["content-range"], "bytes 0-0/1234")
        self.assertEqual(response.headers["accept-ranges"], "bytes")
        self.assertEqual(body, b"x")


if __name__ == "__main__":
    unittest.main()
