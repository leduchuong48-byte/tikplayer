import os
import sqlite3
import tempfile
import unittest

from catalog import CatalogStore, MISSING_GRACE_SECONDS, TOMBSTONE_SECONDS


def entries(count=10, root="/media"):
    return [{"path": f"{root}/{i}.mp4", "type": "video", "thumb": ""} for i in range(count)]


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.temp.name, "catalog.sqlite3")
        self.store = CatalogStore(self.path)
        self.store.initialize()
        self.store.configure_roots([("nas", "/media")], "v1")

    def tearDown(self):
        self.temp.cleanup()

    def scan(self, data, now=0, **kwargs):
        return self.store.apply_scan("nas", "/media", data, revision="v1", now=now,
                                     complete=kwargs.pop("complete", True), **kwargs)

    def test_restart_and_partial_failure_keep_complete_snapshot(self):
        self.scan(entries())
        result = self.scan(entries(1), now=100, complete=False, error="child timeout")
        self.assertFalse(result["applied"])
        self.assertEqual("failed", result["status"])
        self.assertEqual(0, result["last_success"])
        self.assertEqual(10, len(CatalogStore(self.path).load_pool()))

    def test_error_even_with_complete_flag_cannot_publish(self):
        self.scan(entries())
        self.scan([], now=100, error="upstream unavailable")
        self.assertEqual(10, len(self.store.load_pool()))

    def test_empty_error_for_incomplete_scan_is_explicit(self):
        result = self.scan([], complete=False)
        self.assertEqual("scan_incomplete", result["error"])

    def test_successful_empty_or_large_shrink_freezes_deletion(self):
        self.scan(entries())
        result = self.scan([], now=100)
        self.assertTrue(result["deletion_frozen"])
        self.assertEqual(10, result["pending_missing"])
        self.scan([], now=100 + MISSING_GRACE_SECONDS)
        self.assertEqual(10, len(self.store.load_pool()))
        result = self.scan(entries(6), now=200 + MISSING_GRACE_SECONDS)
        self.assertEqual("deletion_frozen", result["status"])
        self.assertEqual(10, len(self.store.load_pool()))

    def test_initial_empty_catalog_is_valid(self):
        result = self.scan([])
        self.assertEqual("success", result["status"])
        self.assertFalse(result["deletion_frozen"])

    def test_missing_requires_grace_and_independent_complete_scans(self):
        self.scan(entries())
        result = self.scan(entries(8), now=100)
        self.assertEqual(2, result["pending_missing"])
        self.scan(entries(8), now=699)  # Below the 600-second confirmation spacing.
        with sqlite3.connect(self.path) as conn:
            count = conn.execute("SELECT missing_count FROM catalog_entries WHERE path='/media/9.mp4'").fetchone()[0]
        self.assertEqual(1, count)
        self.scan(entries(8), now=700)
        self.assertEqual(10, len(self.store.load_pool()))
        result = self.scan(entries(8), now=100 + MISSING_GRACE_SECONDS)
        self.assertEqual(2, result["soft_deleted"])
        self.assertEqual(8, len(self.store.load_pool()))

    def test_reappearing_file_resets_pending_evidence(self):
        self.scan(entries())
        self.scan(entries(8), now=100)
        self.scan(entries(), now=800)
        self.scan(entries(8), now=100 + MISSING_GRACE_SECONDS)
        self.assertEqual(10, len(self.store.load_pool()))
        self.assertEqual(2, self.store.get_status()[0]["pending_missing"])

    def test_configuration_fence_rejects_old_and_removed_roots(self):
        self.scan(entries())
        self.store.configure_roots([("nas", "/media")], "v2")
        result = self.scan([], now=100)
        self.assertEqual("stale_configuration", result["status"])
        self.assertEqual(10, len(self.store.load_pool()))
        self.store.configure_roots([], "v3")
        self.assertEqual([], self.store.load_pool())
        result = self.store.apply_scan("nas", "/media", entries(), True, revision="v2", now=200)
        self.assertFalse(result["applied"])
        self.assertEqual([], self.store.get_status())

    def test_overlap_retains_media_until_all_memberships_are_deleted(self):
        self.store.configure_roots([("nas", "/media"), ("nas", "/media/sub")], "v1")
        data = entries(10)
        data.append({"path": "/videos/sub/clip.mp4", "type": "video"})
        self.scan(data)
        self.store.apply_scan("nas", "/media/sub", [data[-1]], True, revision="v1", now=0)
        self.assertEqual(11, len(self.store.load_pool()))
        self.scan(data[:-1], now=100)
        self.scan(data[:-1], now=100 + MISSING_GRACE_SECONDS)
        self.assertEqual(11, len(self.store.load_pool()))
        self.assertEqual(10, len(self.store.load_pool([("nas", "/media")])))
        self.assertEqual(1, len(self.store.load_pool([("nas", "/media/sub")])))

    def test_explicit_delete_suppresses_cached_reappearance_for_seven_days(self):
        self.scan(entries())
        self.assertEqual(1, self.store.mark_explicit_delete("nas", "/media/9.mp4", now=100))
        self.scan(entries(), now=101)
        self.assertEqual(9, len(self.store.load_pool()))
        self.assertEqual(1, self.store.purge_tombstones(now=100 + TOMBSTONE_SECONDS))
        self.scan(entries(), now=101 + TOMBSTONE_SECONDS)
        self.assertEqual(10, len(self.store.load_pool()))

    def test_invalid_payload_is_atomic_and_does_not_store_credentials(self):
        self.scan(entries())
        with self.assertRaises(ValueError):
            self.scan([{"path": "/media/new.mp4"}, {"path": "/outside/invalid.mp4"}], now=100)
        self.assertEqual(10, len(self.store.load_pool()))
        self.assertEqual(0, self.store.get_status()[0]["last_attempt"])
        self.scan([{"path": "/media/new.mp4", "password": "do-not-store-this",
                    "thumb": "http://user:password@example.test/a.jpg?token=secret"}], now=200)
        row = next(row for row in self.store.load_pool() if row["path"] == "/media/new.mp4")
        self.assertEqual("", row["thumb"])
        self.assertEqual({"source", "path", "thumb", "type"}, set(row))
        with sqlite3.connect(self.path) as conn:
            self.assertNotIn("do-not-store-this", " ".join(conn.iterdump()))

    def test_older_scan_timestamp_is_rejected(self):
        self.scan(entries(), now=100)
        result = self.scan([], now=99)
        self.assertEqual("stale_scan", result["status"])
        self.assertEqual(10, len(self.store.load_pool()))

    def test_database_write_failure_rolls_back_the_entire_publish(self):
        self.scan(entries())
        with sqlite3.connect(self.path) as conn:
            conn.executescript("""CREATE TRIGGER reject_publish BEFORE INSERT ON catalog_entries
                WHEN NEW.path='/media/fail.mp4' BEGIN SELECT RAISE(ABORT,'simulated disk error'); END;""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.scan([{"path": "/media/new.mp4"}, {"path": "/media/fail.mp4"}], now=100)
        self.assertEqual(10, len(CatalogStore(self.path).load_pool()))
        self.assertEqual(1, self.store.get_status()[0]["generation"])
        self.assertEqual(0, self.store.get_status()[0]["last_attempt"])

    def test_failure_diagnostics_do_not_persist_url_credentials(self):
        result = self.scan([], complete=False,
                           error="failed https://alice:private@example.test/dav?token=hidden token=secret")
        self.assertNotIn("private", result["error"])
        self.assertNotIn("hidden", result["error"])
        self.assertNotIn("secret", result["error"])
        self.assertIn("example.test/dav", result["error"])

    def test_changed_revision_cannot_reuse_old_missing_confirmations(self):
        self.scan(entries())
        self.scan(entries(8), now=100)
        self.scan(entries(8), now=700)
        self.store.configure_roots([("nas", "/media")], "v2")
        result = self.store.apply_scan("nas", "/media", entries(8), True,
                                       revision="v2", now=100 + MISSING_GRACE_SECONDS)
        self.assertEqual(0, result["soft_deleted"])
        self.assertEqual(10, len(self.store.load_pool()))
        with sqlite3.connect(self.path) as conn:
            count = conn.execute("SELECT missing_count FROM catalog_entries WHERE path='/media/9.mp4'").fetchone()[0]
        self.assertEqual(1, count)

    def test_one_root_failure_cannot_replace_or_hide_another_root(self):
        self.store.configure_roots([("nas", "/media"), ("nas", "/other")], "v1")
        self.scan(entries())
        self.store.apply_scan("nas", "/other", entries(3, "/other"), True, revision="v1", now=0)
        self.scan([], now=100, complete=False)
        self.assertEqual(13, len(self.store.load_pool()))
        self.assertEqual(3, len(self.store.load_pool([("nas", "/other")])))

    def test_failed_root_verification_freezes_missing_but_publishes_additions(self):
        self.scan(entries())
        data = entries(8) + [{"path": "/media/new.mp4"}]
        self.scan(data, now=100, allow_deletions=False)
        result = self.scan(data, now=100 + MISSING_GRACE_SECONDS, allow_deletions=False)
        self.assertEqual("deletion_frozen", result["status"])
        self.assertEqual(0, result["soft_deleted"])
        self.assertEqual(11, len(self.store.load_pool()))
        self.assertIn("/media/new.mp4", {row["path"] for row in self.store.load_pool()})
        result = self.scan(data, now=700 + MISSING_GRACE_SECONDS, allow_deletions=True)
        self.assertEqual("success", result["status"])
        self.assertEqual(2, result["soft_deleted"])
        self.assertEqual(9, len(self.store.load_pool()))

    def test_unverified_root_without_missing_entries_does_not_report_freeze(self):
        self.scan(entries())
        result = self.scan(entries(), now=100, allow_deletions=False)
        self.assertEqual("success", result["status"])
        self.assertFalse(result["deletion_frozen"])


if __name__ == "__main__":
    unittest.main()
