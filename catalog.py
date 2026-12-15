"""Durable media directory snapshots; this module never changes media files.

Call ``configure_roots`` with the current configuration revision before starting
network scans. A scan publishes only if that root and revision remain active.
Failed scans change health metadata, never the last complete media directory.
"""
from __future__ import annotations

import math
import os
import posixpath
import re
import sqlite3
import time
from typing import Iterable, Mapping
from urllib.parse import urlsplit


MISSING_SCAN_INTERVAL = 600
MISSING_GRACE_SECONDS = 86400
TOMBSTONE_SECONDS = 7 * 86400
MAX_SHRINK_RATIO = 0.30


def _path(value: str) -> str:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError("a nonempty media path is required")
    if any(part == ".." for part in value.split("/")):
        raise ValueError("parent traversal is not a media path")
    return "/" + posixpath.normpath("/" + value.lstrip("/")).lstrip("/")


def _timestamp(now: float | None) -> float:
    result = time.time() if now is None else float(now)
    if not math.isfinite(result):
        raise ValueError("now must be finite")
    return result


def _safe_error(error: str) -> str:
    def clean_url(match):
        try:
            parsed = urlsplit(match.group(0))
            return f"{parsed.scheme}://{parsed.hostname or 'upstream'}{parsed.path}"
        except ValueError:
            return "<upstream-url>"
    text = re.sub(r"https?://[^\s<>\"']+", clean_url, str(error))
    text = re.sub(r"(?i)\b(password|passwd|token|secret|authorization)\s*[:=]\s*\S+",
                  r"\1=<redacted>", text)
    text = re.sub(r"(?i)\bBearer\s+\S+", "Bearer <redacted>", text)
    return text[:2000]


class CatalogStore:
    def __init__(self, database_path: str):
        self.database_path = database_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database_path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def initialize(self) -> None:
        os.makedirs(os.path.dirname(self.database_path) or ".", exist_ok=True)
        with self._connect() as conn:
            conn.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS catalog_roots (
                    source TEXT NOT NULL, root TEXT NOT NULL,
                    revision TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'unscanned', error TEXT NOT NULL DEFAULT '',
                    last_attempt REAL, last_success REAL,
                    generation INTEGER NOT NULL DEFAULT 0,
                    deletion_frozen INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY(source,root)
                );
                CREATE TABLE IF NOT EXISTS catalog_entries (
                    source TEXT NOT NULL, root TEXT NOT NULL, path TEXT NOT NULL,
                    thumb TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'video',
                    last_seen REAL NOT NULL,
                    missing_since REAL, missing_last REAL,
                    missing_count INTEGER NOT NULL DEFAULT 0,
                    deleted_at REAL, delete_reason TEXT,
                    PRIMARY KEY(source,root,path),
                    FOREIGN KEY(source,root) REFERENCES catalog_roots(source,root)
                );
                CREATE TABLE IF NOT EXISTS catalog_explicit_deletions (
                    source TEXT NOT NULL, path TEXT NOT NULL, deleted_at REAL NOT NULL,
                    PRIMARY KEY(source,path)
                );
            """)

    def configure_roots(self, roots: Iterable[tuple[str, str]], revision: str) -> None:
        """Fence old scans and hide removed roots without discarding snapshots."""
        revision = str(revision)
        configured = {(str(source), _path(root)) for source, root in roots}
        if any(not source for source, _ in configured):
            raise ValueError("source is required")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE catalog_roots SET active=0")
            for source, root in sorted(configured):
                # Confirmation evidence belongs to the configuration that was
                # actually scanned. A changed backend/root must start its own
                # missing grace period even when the displayed name is reused.
                conn.execute("""UPDATE catalog_entries SET missing_since=NULL,
                    missing_last=NULL,missing_count=0 WHERE source=? AND root=?
                    AND deleted_at IS NULL AND EXISTS(SELECT 1 FROM catalog_roots
                        WHERE source=? AND root=? AND revision<>?)""",
                             (source, root, source, root, revision))
                conn.execute("""
                    INSERT INTO catalog_roots(source,root,revision) VALUES(?,?,?)
                    ON CONFLICT(source,root) DO UPDATE SET active=1,
                    status=CASE WHEN revision<>excluded.revision THEN 'configuration_changed' ELSE status END,
                    deletion_frozen=CASE WHEN revision<>excluded.revision THEN 0 ELSE deletion_frozen END,
                    revision=excluded.revision
                """, (source, root, revision))

    @staticmethod
    def _entries(entries: Iterable[Mapping], root: str) -> dict[str, dict]:
        result = {}
        for entry in entries:
            path = _path(entry["path"])
            if root != "/" and path != root and not path.startswith(root + "/"):
                raise ValueError("entry is outside its scan root")
            kind = str(entry.get("type") or "video")
            if kind not in {"video", "image"}:
                raise ValueError("unsupported media type")
            thumb = str(entry.get("thumb") or "")
            parsed = urlsplit(thumb)
            # Signed thumbnail URLs and URL credentials are transient secrets.
            if parsed.username or parsed.password or parsed.query or parsed.fragment:
                thumb = ""
            result[path] = {"thumb": thumb, "type": kind}
        return result

    def apply_scan(self, source: str, root: str, entries: Iterable[Mapping],
                   complete: bool, error: str = "", revision: str = "",
                   now: float | None = None, allow_deletions: bool = True) -> dict:
        """Publish one complete root; callers can freeze removal after a failed probe.

        ``allow_deletions=False`` still permits additions and records missing
        evidence, but no missing entry can become a tombstone on that scan.
        """
        root = _path(root)
        now = _timestamp(now)
        successful = bool(complete) and not error
        # Validate before the transaction; invalid payloads cannot partly publish.
        incoming = self._entries(entries, root) if successful else {}
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            state = conn.execute("SELECT * FROM catalog_roots WHERE source=? AND root=?",
                                 (source, root)).fetchone()
            if not state or not state["active"] or state["revision"] != str(revision):
                return {"applied": False, "status": "stale_configuration", "error": "stale_configuration"}
            if state["last_attempt"] is not None and now < state["last_attempt"]:
                return {"applied": False, "status": "stale_scan", "error": "stale_scan"}
            if not successful:
                error = _safe_error(error or "scan_incomplete")
                conn.execute("""UPDATE catalog_roots SET status='failed',error=?,last_attempt=?
                                WHERE source=? AND root=?""", (error, now, source, root))
                return self._result(conn, source, root, applied=False)

            self._purge(conn, now)
            previous = {row["path"]: row for row in conn.execute(
                "SELECT * FROM catalog_entries WHERE source=? AND root=? AND deleted_at IS NULL",
                (source, root))}
            blocked = {row["path"] for row in conn.execute(
                "SELECT path FROM catalog_explicit_deletions WHERE source=? AND deleted_at>?",
                (source, now - TOMBSTONE_SECONDS))}
            incoming = {path: item for path, item in incoming.items() if path not in blocked}
            missing = previous.keys() - incoming.keys()
            frozen = bool(missing) and (not allow_deletions or not incoming
                                       or len(missing) / len(previous) > MAX_SHRINK_RATIO)
            for path, item in incoming.items():
                conn.execute("""
                    INSERT INTO catalog_entries(source,root,path,thumb,kind,last_seen)
                    VALUES(?,?,?,?,?,?) ON CONFLICT(source,root,path) DO UPDATE SET
                    thumb=excluded.thumb,kind=excluded.kind,last_seen=excluded.last_seen,
                    missing_since=NULL,missing_last=NULL,missing_count=0,deleted_at=NULL,delete_reason=NULL
                """, (source, root, path, item["thumb"], item["type"], now))
            for path in missing:
                old = previous[path]
                since = old["missing_since"] if old["missing_since"] is not None else now
                last = old["missing_last"]
                count = old["missing_count"]
                if last is None or now - last >= MISSING_SCAN_INTERVAL:
                    count += 1
                    last = now
                deleted = now if not frozen and count >= 2 and now - since >= MISSING_GRACE_SECONDS else None
                conn.execute("""UPDATE catalog_entries SET missing_since=?,missing_last=?,missing_count=?,
                                deleted_at=?,delete_reason=? WHERE source=? AND root=? AND path=?""",
                             (since, last, count, deleted, "missing" if deleted is not None else None,
                              source, root, path))
            status = "deletion_frozen" if frozen else "success"
            conn.execute("""UPDATE catalog_roots SET status=?,error='',last_attempt=?,last_success=?,
                            generation=generation+1,deletion_frozen=? WHERE source=? AND root=?""",
                         (status, now, now, int(frozen), source, root))
            return self._result(conn, source, root, applied=True)

    @staticmethod
    def _result(conn: sqlite3.Connection, source: str, root: str, applied: bool) -> dict:
        result = dict(conn.execute("SELECT * FROM catalog_roots WHERE source=? AND root=?",
                                   (source, root)).fetchone())
        counts = conn.execute("""SELECT
            SUM(CASE WHEN deleted_at IS NULL THEN 1 ELSE 0 END) AS entry_count,
            SUM(CASE WHEN deleted_at IS NULL AND missing_since IS NOT NULL THEN 1 ELSE 0 END) AS pending_missing,
            SUM(CASE WHEN deleted_at IS NOT NULL THEN 1 ELSE 0 END) AS soft_deleted
            FROM catalog_entries WHERE source=? AND root=?""", (source, root)).fetchone()
        result.update({key: counts[key] or 0 for key in counts.keys()})
        result.update(applied=applied, deletion_frozen=bool(result["deletion_frozen"]))
        return result

    def get_status(self, source: str | None = None, root: str | None = None) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT source,root FROM catalog_roots WHERE active=1 ORDER BY source,root").fetchall()
            return [self._result(conn, row["source"], row["root"], applied=False) for row in rows
                    if (source is None or row["source"] == source)
                    and (root is None or row["root"] == _path(root))]

    def load_pool(self, active_roots: Iterable[tuple[str, str]] | None = None) -> list[dict]:
        selected = None if active_roots is None else {(source, _path(root)) for source, root in active_roots}
        with self._connect() as conn:
            rows = conn.execute("""SELECT e.* FROM catalog_entries e JOIN catalog_roots r
                ON r.source=e.source AND r.root=e.root
                WHERE r.active=1 AND e.deleted_at IS NULL ORDER BY e.last_seen DESC,e.root,e.path""").fetchall()
        pool = {}
        for row in rows:
            if selected is not None and (row["source"], row["root"]) not in selected:
                continue
            pool.setdefault((row["source"], row["path"]), {
                "source": row["source"], "path": row["path"], "thumb": row["thumb"], "type": row["kind"]})
        return list(pool.values())

    def mark_explicit_delete(self, source: str, path: str, now: float | None = None) -> int:
        """Call only after an authorized physical deletion has been confirmed."""
        path, now = _path(path), _timestamp(now)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""INSERT INTO catalog_explicit_deletions(source,path,deleted_at) VALUES(?,?,?)
                ON CONFLICT(source,path) DO UPDATE SET deleted_at=excluded.deleted_at""", (source, path, now))
            return conn.execute("""UPDATE catalog_entries SET deleted_at=?,delete_reason='explicit'
                WHERE source=? AND path=? AND deleted_at IS NULL""", (now, source, path)).rowcount

    @staticmethod
    def _purge(conn: sqlite3.Connection, now: float) -> int:
        conn.execute("DELETE FROM catalog_explicit_deletions WHERE deleted_at<=?", (now - TOMBSTONE_SECONDS,))
        return conn.execute("DELETE FROM catalog_entries WHERE deleted_at<=?", (now - TOMBSTONE_SECONDS,)).rowcount

    def purge_tombstones(self, now: float | None = None) -> int:
        with self._connect() as conn:
            return self._purge(conn, _timestamp(now))
