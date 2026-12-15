import os
import tempfile
import unittest

from playback_session import PlaybackStore, choose_route


class PlaybackSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = PlaybackStore(os.path.join(self.tmp.name, "playback.sqlite3"))
        self.store.initialize()

    def tearDown(self):
        self.tmp.cleanup()

    def test_compatible_mp4_with_ranges_uses_direct(self):
        result = choose_route({"direct_safe": True}, True)
        self.assertEqual((result.route, result.reason), ("direct", "compatible_mp4_with_byte_ranges"))

    def test_feed_never_resumes_but_library_resumes_watched_media(self):
        first = self.store.create_session("Disk", "/demo.mp4", "direct", resume=False)
        self.store.save_progress(first["id"], 35, 120)
        feed = self.store.create_session("Disk", "/demo.mp4", "direct", resume=False)
        library = self.store.create_session("Disk", "/demo.mp4", "direct", resume=True)
        self.assertEqual(feed["resume_position"], 0)
        self.assertEqual(library["resume_position"], 35)

    def test_unwatched_media_does_not_resume(self):
        first = self.store.create_session("Disk", "/demo.mp4", "direct", resume=False)
        self.store.save_progress(first["id"], 8, 600)
        library = self.store.create_session("Disk", "/demo.mp4", "direct", resume=True)
        self.assertEqual(library["resume_position"], 0)
