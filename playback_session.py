"""Persistent playback sessions and single-user watch history.

The HTTP layer owns source resolution; this module deliberately owns only
session state, route selection and durable progress.  Keeping those concerns
here prevents individual UI routes from inventing incompatible resume rules.
"""
from __future__ import annotations

import os
import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Any, Dict, Optional


WATCHED_SECONDS = 30.0
WATCHED_RATIO = 0.10


@dataclass(frozen=True)
class RouteDecision:
    route: str
    reason: str


def choose_route(profile: Dict[str, Any], range_supported: bool) -> RouteDecision:
    """Choose the least destructive playable representation.

    Direct MP4 is the only route with the source's authoritative timeline and
    byte-range seeking.  HLS is therefore a compatibility fallback, never a
    mobile-device preference.
    """
    if bool(profile.get("direct_safe")) and range_supported:
        return RouteDecision("direct", "compatible_mp4_with_byte_ranges")
    if bool(profile.get("direct_safe")):
        return RouteDecision("hls", "source_does_not_support_byte_ranges")
    return RouteDecision("hls", str(profile.get("reason") or "media_requires_transcode"))


class PlaybackStore:
    def __init__(self, database_path: str):
        self.database_path = database_path

    def initialize(self) -> None:
        os.makedirs(os.path.dirname(self.database_path) or ".", exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS playback_history (
                    source TEXT NOT NULL,
                    path TEXT NOT NULL,
                    position_seconds REAL NOT NULL DEFAULT 0,
                    duration_seconds REAL NOT NULL DEFAULT 0,
                    watched_eligible INTEGER NOT NULL DEFAULT 0,
                    completed INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (source, path)
                );
                CREATE TABLE IF NOT EXISTS playback_sessions (
                    id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    path TEXT NOT NULL,
                    route TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    closed_at REAL
                );
                """
            )

    def create_session(self, source: str, path: str, route: str, resume: bool) -> Dict[str, Any]:
        now = time.time()
        session_id = uuid.uuid4().hex
        resume_position = 0.0
        with self._connect() as conn:
            row = conn.execute(
                "SELECT position_seconds, duration_seconds, watched_eligible, completed FROM playback_history WHERE source=? AND path=?",
                (source, path),
            ).fetchone()
            if resume and row and int(row[2]) and not int(row[3]):
                resume_position = max(0.0, float(row[0]))
            conn.execute(
                "INSERT INTO playback_sessions(id, source, path, route, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, source, path, route, now, now),
            )
        return {"id": session_id, "resume_position": resume_position}

    def save_progress(self, session_id: str, position: float, duration: float, completed: bool = False) -> None:
        position = max(0.0, float(position or 0.0))
        duration = max(0.0, float(duration or 0.0))
        now = time.time()
        with self._connect() as conn:
            row = conn.execute("SELECT source, path FROM playback_sessions WHERE id=? AND closed_at IS NULL", (session_id,)).fetchone()
            if not row:
                raise KeyError(session_id)
            watched = int(position >= WATCHED_SECONDS or (duration > 0 and position / duration >= WATCHED_RATIO))
            done = int(bool(completed) or (duration > 0 and position >= max(0.0, duration - 3.0)))
            conn.execute("UPDATE playback_sessions SET updated_at=? WHERE id=?", (now, session_id))
            conn.execute(
                """INSERT INTO playback_history(source,path,position_seconds,duration_seconds,watched_eligible,completed,updated_at)
                   VALUES(?,?,?,?,?,?,?)
                   ON CONFLICT(source,path) DO UPDATE SET position_seconds=excluded.position_seconds,
                   duration_seconds=excluded.duration_seconds, watched_eligible=excluded.watched_eligible,
                   completed=excluded.completed, updated_at=excluded.updated_at""",
                (row[0], row[1], 0.0 if done else position, duration, watched, done, now),
            )

    def close_session(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE playback_sessions SET closed_at=?, updated_at=? WHERE id=?", (time.time(), time.time(), session_id))

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.database_path, timeout=5)
