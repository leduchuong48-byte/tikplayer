"""Protocol-level failure tests. MockTransport prevents external network access."""
import json
import unittest

import httpx

import main
from scanner import scan_tree


EXTENSIONS = {".mp4", ".jpg"}


def file_item(name):
    return {"name": name, "is_dir": False}


def dav_response(href, status="200 OK", directory=False):
    resource = "<D:collection/>" if directory else ""
    return (f"<D:response><D:href>{href}</D:href><D:propstat><D:prop>"
            f"<D:resourcetype>{resource}</D:resourcetype>"
            f"</D:prop><D:status>HTTP/1.1 {status}</D:status></D:propstat></D:response>")


def dav_xml(*responses):
    return '<D:multistatus xmlns:D="DAV:">' + "".join(responses) + "</D:multistatus>"


class TreeScannerTests(unittest.IsolatedAsyncioTestCase):
    async def test_child_failure_keeps_partial_entries_but_marks_scan_incomplete(self):
        async def listing(path):
            if path == "/media":
                return [file_item("healthy.mp4"), {"name": "unavailable", "is_dir": True}], None
            return [], "timeout"

        result = await scan_tree(listing, "/media", "NAS", EXTENSIONS)
        self.assertFalse(result.complete)
        self.assertEqual("listing_failed", result.error_code)
        self.assertEqual(["/media/unavailable"], result.failed_paths)
        self.assertEqual(["/media/healthy.mp4"], [row["path"] for row in result.entries])

    async def test_temporary_subtrees_and_files_are_never_scanned_or_published(self):
        visited = []

        async def listing(path):
            visited.append(path)
            return ([{"name": name, "is_dir": True} for name in (
                ".xmonitor-work", ".lowres-copy-job1", "download.partial", "@eaDir", "#recycle")]
                + [file_item("clip.mp4.partial"), file_item("stable.mp4")]), None

        result = await scan_tree(listing, "/media", "NAS", EXTENSIONS)
        self.assertTrue(result.complete)
        self.assertEqual(["/media"], visited)
        self.assertEqual(["/media/stable.mp4"], [row["path"] for row in result.entries])

    async def test_directory_limit_makes_scan_incomplete_before_next_request(self):
        visited = []

        async def listing(path):
            visited.append(path)
            return [{"name": "child", "is_dir": True}], None

        result = await scan_tree(listing, "/media", "NAS", EXTENSIONS, max_directories=1)
        self.assertFalse(result.complete)
        self.assertEqual("scan_limit", result.error_code)
        self.assertEqual(["/media"], visited)

    async def test_invalid_entries_cannot_turn_into_a_complete_snapshot(self):
        for invalid in (None, "not an object", {}, {"name": "../escape.mp4", "is_dir": False},
                        {"name": "..", "is_dir": True}, {"name": "folder\\clip.mp4", "is_dir": False}):
            with self.subTest(entry=invalid):
                async def listing(_path):
                    return [invalid], None

                result = await scan_tree(listing, "/media", "NAS", EXTENSIONS)
                self.assertFalse(result.complete)
                self.assertEqual("invalid_entry", result.error_code)
                self.assertEqual([], result.entries)

    async def test_empty_string_error_is_still_a_failed_listing(self):
        async def listing(_path):
            return [], ""

        result = await scan_tree(listing, "/media", "NAS", EXTENSIONS)
        self.assertFalse(result.complete)
        self.assertTrue(result.error_code)
        self.assertEqual(["/media"], result.failed_paths)

    async def test_empty_exception_message_does_not_mean_success(self):
        async def listing(_path):
            raise RuntimeError()

        result = await scan_tree(listing, "/media", "NAS", EXTENSIONS)
        self.assertFalse(result.complete)
        self.assertEqual("listing_failed", result.error_code)

    async def test_missing_or_non_boolean_directory_flag_is_invalid(self):
        for invalid in ({"name": "clip.mp4"}, *(
                {"name": "clip.mp4", "is_dir": flag} for flag in ("false", "true", 0, 1, None))):
            with self.subTest(entry=invalid):
                async def listing(_path):
                    return [invalid], None

                result = await scan_tree(listing, "/media", "NAS", EXTENSIONS, max_directories=2)
                self.assertFalse(result.complete)
                self.assertEqual("invalid_entry", result.error_code)
                self.assertEqual([], result.entries)


class OpenListProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def call_list(self, handler, refresh=False):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await main.AlistHelper.list_files_with_error(client, "http://storage.test", "token",
                                                               "/media", refresh=refresh)

    async def test_all_pages_are_fetched_before_marking_listing_complete(self):
        requests = []

        def handler(request):
            body = json.loads(request.content)
            requests.append(body)
            page = body["page"]
            content = [file_item(f"{i}.mp4") for i in range(1000)] if page == 1 else [file_item("1000.mp4")]
            return httpx.Response(200, json={"code": 200, "data": {"content": content, "total": 1001}})

        files, error = await self.call_list(handler, refresh=True)
        self.assertIsNone(error)
        self.assertEqual(1001, len(files))
        self.assertEqual([1, 2], [request["page"] for request in requests])
        self.assertEqual([True, False], [request["refresh"] for request in requests])

    async def test_http_200_business_error_cannot_be_a_successful_empty_directory(self):
        files, error = await self.call_list(lambda request: httpx.Response(200, json={"code": 500, "message": "failed"}))
        self.assertEqual([], files)
        self.assertTrue(error)

    async def test_empty_exception_message_returns_an_explicit_error(self):
        def handler(request):
            raise RuntimeError()

        files, error = await self.call_list(handler)
        self.assertEqual([], files)
        self.assertEqual("RuntimeError", error)

    async def test_missing_or_invalid_listing_fields_fail_closed(self):
        payloads = (
            {}, {"code": 200}, {"code": 200, "data": {}},
            {"code": 200, "data": {"content": None}},
            {"code": 200, "data": {"content": [{"name": "clip.mp4"}], "total": 1}},
            {"code": 200, "data": {"content": [], "total": "0"}},
        )
        for payload in payloads:
            with self.subTest(payload=payload):
                files, error = await self.call_list(lambda request: httpx.Response(200, json=payload))
                self.assertEqual([], files)
                self.assertTrue(error)

    async def test_second_page_failure_discards_partial_directory_listing(self):
        def handler(request):
            page = json.loads(request.content)["page"]
            if page == 1:
                return httpx.Response(200, json={"code": 200, "data": {
                    "content": [file_item(f"{i}.mp4") for i in range(1000)], "total": 1001}})
            return httpx.Response(503)

        files, error = await self.call_list(handler)
        self.assertEqual([], files)
        self.assertEqual("HTTP 503", error)

    async def test_empty_page_before_declared_total_is_incomplete(self):
        files, error = await self.call_list(lambda request: httpx.Response(
            200, json={"code": 200, "data": {"content": [], "total": 1}}))
        self.assertEqual([], files)
        self.assertEqual("incomplete_pagination", error)

    async def test_repeated_page_cannot_satisfy_declared_total_by_duplicate_items(self):
        def handler(request):
            return httpx.Response(200, json={"code": 200, "data": {
                "content": [file_item(f"{i}.mp4") for i in range(1000)], "total": 2000}})

        files, error = await self.call_list(handler)
        self.assertEqual([], files)
        self.assertTrue(error)

    async def test_non_boolean_directory_flag_is_not_a_valid_listing(self):
        for flag in ("false", "true", 0, 1, None):
            with self.subTest(is_dir=flag):
                payload = {"code": 200, "data": {"content": [{"name": "clip.mp4", "is_dir": flag}], "total": 1}}
                files, error = await self.call_list(lambda request: httpx.Response(200, json=payload))
                self.assertEqual([], files)
                self.assertTrue(error)


class TrackedBody(httpx.AsyncByteStream):
    def __init__(self):
        self.iterations = 0
        self.closed = False

    async def __aiter__(self):
        self.iterations += 1
        raise AssertionError("media probe must not consume the response body")
        yield b""  # Make this an async generator without allocating any media data.

    async def aclose(self):
        self.closed = True


class WebDavProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_successful_207_lists_direct_children(self):
        text = dav_xml(dav_response("/dav/media/", directory=True), dav_response("/dav/media/clip.mp4"))
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda request: httpx.Response(207, text=text))) as client:
            files, error, _ = await main.WebDavHelper.list_files_with_error(client, "http://storage.test/dav", "", "", "/media")
        self.assertIsNone(error)
        self.assertEqual(["clip.mp4"], [item["name"] for item in files])

    async def test_207_failed_child_cannot_publish_only_the_healthy_children(self):
        text = dav_xml(dav_response("/dav/media/", directory=True), dav_response("/dav/media/healthy.mp4"),
                       dav_response("/dav/videos/unavailable/", "403 Forbidden", directory=True))
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda request: httpx.Response(207, text=text))) as client:
            files, error, _ = await main.WebDavHelper.list_files_with_error(client, "http://storage.test/dav", "", "", "/media")
        self.assertEqual([], files)
        self.assertTrue(error)

    async def test_html_http_200_is_not_a_successful_webdav_listing(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, text="<html><body>Log in</body></html>"))) as client:
            files, error, _ = await main.WebDavHelper.list_files_with_error(client, "http://storage.test/dav", "", "", "/media")
        self.assertEqual([], files)
        self.assertTrue(error)

    async def resolve(self, head_status, get_status=206, content_range="bytes 0-0/100"):
        body, requests = TrackedBody(), []

        def handler(request):
            requests.append(request)
            if request.method == "HEAD":
                return httpx.Response(head_status)
            return httpx.Response(get_status, headers={"Content-Range": content_range}, stream=body)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await main.WebDavHelper.resolve_media(client, "http://storage.test/dav", "", "", "/media/clip.mp4")
        return result, requests, body

    async def test_head_405_falls_back_to_one_byte_range_get(self):
        (url, error, _), requests, body = await self.resolve(405)
        self.assertIsNone(error)
        self.assertTrue(url.endswith("/media/clip.mp4"))
        self.assertEqual(["HEAD", "GET"], [request.method for request in requests])
        self.assertEqual("bytes=0-0", requests[1].headers["range"])
        self.assertEqual(0, body.iterations)
        self.assertTrue(body.closed)

    async def test_head_401_does_not_attempt_range_fallback(self):
        (url, error, _), requests, body = await self.resolve(401)
        self.assertIsNone(url)
        self.assertEqual("WebDAV auth failed", error)
        self.assertEqual(["HEAD"], [request.method for request in requests])
        self.assertEqual(0, body.iterations)

    async def test_range_ignored_http_200_is_closed_without_reading_media(self):
        (url, error, _), requests, body = await self.resolve(405, 200, "")
        self.assertIsNone(url)
        self.assertTrue(error)
        self.assertEqual(["HEAD", "GET"], [request.method for request in requests])
        self.assertEqual(0, body.iterations)
        self.assertTrue(body.closed)

    async def test_range_206_with_invalid_content_range_is_rejected_without_read(self):
        (url, error, _), _, body = await self.resolve(405, 206, "bytes 1-99/100")
        self.assertIsNone(url)
        self.assertTrue(error)
        self.assertEqual(0, body.iterations)
        self.assertTrue(body.closed)


if __name__ == "__main__":
    unittest.main()
