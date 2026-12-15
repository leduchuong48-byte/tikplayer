"""Atomic JSON configurations with content revisions and process-safe CAS writes."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
import tempfile


def revision(items):
    return hashlib.sha256(json.dumps(items, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


class ConfigConflict(Exception):
    def __init__(self, code, current_revision):
        super().__init__(code)
        self.code = code
        self.current_revision = current_revision


class JsonConfigStore:
    def __init__(self, path):
        self.path = path

    def read(self):
        try:
            with open(self.path, encoding="utf-8") as stream:
                items = json.load(stream)
        except FileNotFoundError:
            items = []
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise ValueError("configuration must be a list of objects")
        return {"revision": revision(items), "items": items}

    @contextmanager
    def locked(self):
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        with open(self.path + ".lock", "a", encoding="utf-8") as stream:
            os.chmod(self.path + ".lock", 0o600)
            fcntl.flock(stream, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)

    def replace(self, items, expected_revision):
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise ValueError("configuration must be a list of objects")
        with self.locked():
            current = self.read()
            if not expected_revision:
                raise ConfigConflict("revision_required", current["revision"])
            if expected_revision != current["revision"]:
                raise ConfigConflict("revision_conflict", current["revision"])
            self.write_atomic(items)
        return {"revision": revision(items), "items": items}

    def write_atomic(self, items):
        """Caller owns locking when this is part of a read/modify/write sequence."""
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(items, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
            descriptor = os.open(directory, os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
