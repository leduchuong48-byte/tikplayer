import unittest

from starlette.datastructures import URL

import main


class DummyRequest:
    url = URL("http://testserver/")


class HlsPlaybackContractTest(unittest.TestCase):
    def test_media_response_exposes_hls_url(self):
        payload = main.build_media_response(
            DummyRequest(),
            {"source": "demo-source", "path": "/media/shows/sample.mp4"},
        )

        encoded_path = "/media/shows/sample.mp4"
        self.assertEqual(payload["url"], f"/v1/stream?source=demo-source&path={encoded_path}")
        self.assertEqual(payload["hls_url"], f"/v1/hls/playlist?source=demo-source&path={encoded_path}")
        self.assertEqual(payload["transcode_url"], f"/v1/transcode?source=demo-source&path={encoded_path}")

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


if __name__ == "__main__":
    unittest.main()
