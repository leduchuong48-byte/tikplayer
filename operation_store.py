"""Durable mutation intent and claims. Storage adapters own execution/verification.

An uncertain operation is never made eligible to execute again. SQLite's write
transaction serializes duplicate IDs and concurrent intents for the same media.
"""
import hashlib
import json
import os
import re
import sqlite3
import time


ACTIVE = ("prepared", "submitting", "pending", "unknown")
STATUSES = ACTIVE + ("confirmed", "failed")


class OperationConflict(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class OperationStore:
    def __init__(self, database_path):
        self.database_path = database_path

    def _connect(self):
        conn = sqlite3.connect(self.database_path, timeout=5)
        conn.row_factory = sqlite3.Row
        return conn

    def initialize(self):
        os.makedirs(os.path.dirname(self.database_path) or ".", exist_ok=True)
        with self._connect() as conn:
            conn.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS media_operations (
                    operation_id TEXT PRIMARY KEY, digest TEXT NOT NULL,
                    kind TEXT NOT NULL, source_key TEXT NOT NULL, media_path TEXT NOT NULL,
                    request_json TEXT NOT NULL, status TEXT NOT NULL,
                    error_code TEXT NOT NULL DEFAULT '', message TEXT NOT NULL DEFAULT '',
                    verification_json TEXT NOT NULL DEFAULT '{}', upstream_ref TEXT,
                    created_at REAL NOT NULL, updated_at REAL NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS media_operations_active_origin
                ON media_operations(source_key,media_path)
                WHERE status IN ('prepared','submitting','pending','unknown');
            """)

    @staticmethod
    def _dto(row):
        if row is None:
            return None
        request = json.loads(row["request_json"])
        verification = json.loads(row["verification_json"])
        return {"operationId": row["operation_id"], "kind": row["kind"],
                "origin": request["origin"], "destination": request.get("destination"),
                "configRevision": request["configRevision"], "requestDigest": row["digest"],
                "status": row["status"], "errorCode": row["error_code"], "message": row["message"],
                "verification": verification, "cacheRefreshPending": bool(verification.get('cacheRefreshPending', False)),
                "upstreamRef": row["upstream_ref"],
                "createdAt": row["created_at"], "updatedAt": row["updated_at"]}

    def create(self, request):
        operation_id = request["operationId"]
        if not isinstance(operation_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", operation_id):
            raise ValueError("operationId must contain 8–128 ASCII letters, digits, underscores or hyphens")
        # Deliberately do not serialize arbitrary caller fields or credentials.
        origin = {key: request["origin"][key] for key in ("sourceKey", "path")}
        destination = request.get("destination")
        if destination is not None:
            destination = {key: destination[key] for key in ("sourceKey", "directory")}
        safe = {"kind": request["kind"], "origin": origin, "destination": destination,
                "configRevision": request["configRevision"]}
        serialized = json.dumps(safe, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        digest = hashlib.sha256(serialized.encode()).hexdigest()
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM media_operations WHERE operation_id=?", (operation_id,)).fetchone()
            if row:
                if row["digest"] != digest:
                    raise OperationConflict("operation_id_conflict", "同一操作标识不能用于不同请求")
                return self._dto(row), False
            try:
                conn.execute("""INSERT INTO media_operations(operation_id,digest,kind,source_key,media_path,
                    request_json,status,created_at,updated_at) VALUES(?,?,?,?,?,?,'prepared',?,?)""",
                    (operation_id, digest, safe["kind"], origin["sourceKey"], origin["path"], serialized, now, now))
            except sqlite3.IntegrityError as exc:
                raise OperationConflict("media_busy", "该媒体已有待完成或待核实的操作，请先查询其结果") from exc
            return self._dto(conn.execute("SELECT * FROM media_operations WHERE operation_id=?", (operation_id,)).fetchone()), True

    def get(self, operation_id):
        with self._connect() as conn:
            return self._dto(conn.execute("SELECT * FROM media_operations WHERE operation_id=?", (operation_id,)).fetchone())

    def list(self, limit=50):
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM media_operations ORDER BY created_at DESC LIMIT ?",
                                (max(1, min(int(limit), 200)),)).fetchall()
            return [self._dto(row) for row in rows]

    def claim(self, operation_id):
        with self._connect() as conn:
            return conn.execute("""UPDATE media_operations SET status='submitting',updated_at=?
                WHERE operation_id=? AND status='prepared'""", (time.time(), operation_id)).rowcount == 1

    def update(self, operation_id, status, *, error_code="", message="", verification=None, upstream_ref=None):
        if status not in STATUSES:
            raise ValueError("invalid operation status")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM media_operations WHERE operation_id=?", (operation_id,)).fetchone()
            if row is None:
                raise KeyError(operation_id)
            if row["status"] not in {"confirmed", "failed"}:
                conn.execute("""UPDATE media_operations SET status=?,error_code=?,message=?,verification_json=?,
                    upstream_ref=?,updated_at=? WHERE operation_id=?""", (status, error_code, message,
                    json.dumps(verification or {}, sort_keys=True), upstream_ref, time.time(), operation_id))
            return self._dto(conn.execute("SELECT * FROM media_operations WHERE operation_id=?", (operation_id,)).fetchone())

    def recover_interrupted(self):
        """A persisted claim is evidence of possible dispatch, never permission to retry."""
        with self._connect() as conn:
            conn.execute("""UPDATE media_operations SET status='unknown',error_code='process_interrupted',
                message='服务重启，需先核验结果；不会自动重发请求',updated_at=?
                WHERE status IN ('prepared','submitting')""", (time.time(),))
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM media_operations WHERE status IN ('prepared','submitting','pending','unknown') ORDER BY created_at").fetchall()
            return [self._dto(row) for row in rows]
