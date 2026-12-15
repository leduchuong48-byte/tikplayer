import unittest

from fastapi import HTTPException

from main import PlaybackResolveResult, WebDavHelper, _raise_if_readonly_source, alist_instances


class WebDavHelperTest(unittest.TestCase):
    def test_parse_multistatus_skips_self_and_parses_children(self):
        xml = """<?xml version="1.0" encoding="utf-8"?>
        <D:multistatus xmlns:D="DAV:">
          <D:response>
            <D:href>/dav/media/</D:href>
            <D:propstat><D:prop><D:resourcetype><D:collection/></D:resourcetype></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat>
          </D:response>
          <D:response>
            <D:href>/dav/media/Sub%20Dir/</D:href>
            <D:propstat><D:prop><D:displayname>Sub Dir</D:displayname><D:resourcetype><D:collection/></D:resourcetype></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat>
          </D:response>
          <D:response>
            <D:href>/dav/media/%E7%AC%AC2%E9%9B%86.mp4</D:href>
            <D:propstat><D:prop><D:getcontentlength>12345</D:getcontentlength><D:getlastmodified>Mon, 06 Jul 2026 01:00:00 GMT</D:getlastmodified></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat>
          </D:response>
        </D:multistatus>"""

        items = WebDavHelper.parse_multistatus(xml, "https://example.test/dav/media/")

        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["name"], "Sub Dir")
        self.assertTrue(items[0]["is_dir"])
        self.assertEqual(items[1]["name"], "第2集.mp4")
        self.assertFalse(items[1]["is_dir"])
        self.assertEqual(items[1]["size"], 12345)

    def test_build_url_encodes_path_segments(self):
        self.assertEqual(
            WebDavHelper.build_url("https://example.test/dav", "/中文/Sub Dir/第2集.mp4"),
            "https://example.test/dav/%E4%B8%AD%E6%96%87/Sub%20Dir/%E7%AC%AC2%E9%9B%86.mp4",
        )

    def test_resolve_result_does_not_expose_authorization_header(self):
        result = PlaybackResolveResult(
            status="ok",
            url="https://example.test/dav/movie.mp4",
            headers={"User-Agent": WebDavHelper.USER_AGENT},
        )

        self.assertNotIn("Authorization", result.headers or {})

    def test_webdav_delete_operation_is_allowed(self):
        alist_instances["dav-test"] = {"url": "https://example.test/dav", "token": "webdav", "conf": {"driver": "webdav"}}
        try:
            _raise_if_readonly_source("dav-test", "delete", "/movie.mp4")
        finally:
            alist_instances.pop("dav-test", None)

    def test_other_webdav_mutations_remain_read_only(self):
        alist_instances["dav-test"] = {"url": "https://example.test/dav", "token": "webdav", "conf": {"driver": "webdav"}}
        try:
            with self.assertRaises(HTTPException) as ctx:
                _raise_if_readonly_source("dav-test", "rename", "/movie.mp4")
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.detail["failed_reason"], "unsupported_operation")
        finally:
            alist_instances.pop("dav-test", None)


if __name__ == "__main__":
    unittest.main()
