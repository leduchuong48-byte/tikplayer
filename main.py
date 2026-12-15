import os
import contextvars
import copy
from catalog import CatalogStore
from scanner import ScanResult, scan_tree, is_temporary
from admin_auth import management_request
from storage_probe import range_fingerprint
from operation_store import OperationStore, OperationConflict
from operation_policy import PolicyError, normalize_request, prepare_operation, source_capabilities, safe_path
from config_store import JsonConfigStore, ConfigConflict
import openlist_move
from guarded_move import TrustedMoveMappings, MoveUnavailable, dispatch_move, verify_move, verify_live_mapping
import json
import random
import re
import time
import base64
import hashlib
import shutil
import httpx
import asyncio
import threading
import anyio
import urllib.parse
import subprocess
import uuid
import xml.etree.ElementTree as ET
from playback_session import PlaybackStore, choose_route
from dataclasses import dataclass
from collections import deque, OrderedDict
from typing import List, Dict, Optional, Any
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, HTMLResponse, StreamingResponse, FileResponse, Response, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from dotenv import load_dotenv
from cryptography.fernet import Fernet, InvalidToken

# --- 数据模型 ---
class SourceModel(BaseModel):
    name: str
    url: str
    driver: str = "openlist"
    username: str = ""
    password: str = ""
    root_path: str = "/"
    selected_paths: List[str] = []
    random_enabled: bool = True
    playback_canary_path: Optional[str] = None
    existing_name: Optional[str] = None
    use_saved_credentials: bool = False
    revision: Optional[str] = None


class SourceAuthModel(BaseModel):
    name: str = ""
    use_saved_credentials: bool = False
    url: str
    driver: str = "openlist"
    username: str = ""
    password: str = ""


class SourceDirsModel(SourceAuthModel):
    path: str = "/"
    refresh: bool = False

class RenameModel(BaseModel):
    source: str
    path: str
    new_name: str

class MkdirModel(BaseModel):
    source: str
    path: str

class FolderConfigModel(BaseModel):
    id: Optional[str] = None
    name: str
    path: str
    type: str = "direct"
    icon: str = "folder"
    source: str = ""
    enabled: bool = True
    sort_order: int = 100
    note: str = ""
    last_used_at: Optional[str] = ""


class FolderTargetDeleteModel(BaseModel):
    source: str
    path: str

class PlaybackDebugEventModel(BaseModel):
    selection: str = ""
    elapsed_ms: int = 0
    attempt_id: int
    phase: str
    mode: str = ""
    source: str = ""
    raw_path: str = ""
    detail: str = ""


class PlaybackSessionCreateModel(BaseModel):
    source: str
    path: str
    mode: str = "feed"  # feed always begins at zero; library may resume watched media


class PlaybackCommandModel(BaseModel):
    command: str
    value: Optional[str] = None


class PlaybackProgressModel(BaseModel):
    position_seconds: float
    duration_seconds: float = 0
    completed: bool = False


@dataclass
class PlaybackResolveResult:
    status: str
    url: str = ""
    mode: str = ""
    source: str = ""
    path: str = ""
    error_type: str = ""
    message: str = ""
    headers: Optional[Dict[str, str]] = None
    auth: Optional[Any] = None


class HlsCapacityError(RuntimeError):
    pass


class HlsStorageError(RuntimeError):
    pass


# --- 全局变量 ---
DATA_DIR = "data"
CONFIG_FILE = os.path.join(DATA_DIR, "sources.json")
FOLDER_CONFIG_FILE = os.path.join(DATA_DIR, "folders.json")
TOKEN_STORE_FILE = os.path.join(DATA_DIR, "tokens.json")
TOKEN_KEY_FILE = os.path.join(DATA_DIR, "token.key")
alist_instances: Dict[str, dict] = {}
video_pool: List[Dict[str, str]] = []
scan_lock = asyncio.Lock()
MAX_ENCODERS = max(1, int(os.getenv("TIKPLAYER_MAX_ENCODERS", "3")))
mp4_active = 0
token_cache: Dict[str, Dict[str, object]] = {}
persisted_tokens: Dict[str, Dict[str, object]] = {}
token_cipher: Optional[Fernet] = None
shared_http_client: Optional[httpx.AsyncClient] = None
stale_prune_task: Optional[asyncio.Task] = None
hls_prune_task: Optional[asyncio.Task] = None
reload_state_lock = asyncio.Lock()
reload_worker_task: Optional[asyncio.Task] = None
initial_reload_complete_event = asyncio.Event()
hls_capacity_lock = asyncio.Lock()
hls_capacity_condition = asyncio.Condition(hls_capacity_lock)
hls_capacity_waiting = 0
hls_session_locks: Dict[str, asyncio.Lock] = {}
hls_sessions: Dict[str, Dict[str, Any]] = {}
hls_counters: Dict[str, int] = {
    "started": 0,
    "failed": 0,
    "queued_total": 0,
    "capacity_rejected": 0,
    "pruned": 0,
    "output_validation_failed": 0,
    "unconsumed_pruned": 0,
    "disk_pruned": 0,
    "compat_started": 0,
}
media_profile_cache: OrderedDict[str, Dict[str, object]] = OrderedDict()
media_profile_probe_semaphore = asyncio.Semaphore(2)
media_profile_counters: Dict[str, int] = {
    "probed": 0,
    "cache_hits": 0,
    "failed": 0,
    "no_video": 0,
    "hls_required": 0,
}
playback_debug_counters: Dict[str, object] = {
    "route_starts": {},
    "no_frame_fallbacks": 0,
}
reload_state: Dict[str, object] = {
    "is_refreshing": False,
    "queue_size": 0,
    "active_job_id": 0,
    "job_seq": 0,
    "progress_percent": 0.0,
    "progress_stage": "idle",
    "progress_detail": "",
    "progress_completed_units": 0,
    "progress_total_units": 0,
    "sources_total": 0,
    "sources_done": 0,
    "paths_total": 0,
    "paths_done": 0,
    "current_source": "",
    "current_path": "",
    "last_started_ts": None,
    "last_finished_ts": None,
    "last_duration_ms": 0.0,
    "last_result": "idle",
    "last_error": "",
    "last_reason": "",
    "total_requested": 0,
    "total_completed": 0,
    "total_failed": 0,
}

STREAM_EVENTS_MAX = 5000
stream_events = deque(maxlen=STREAM_EVENTS_MAX)
stream_counters: Dict[str, object] = {
    "resolve_attempts": 0,
    "resolve_success": 0,
    "resolve_fail": 0,
    "fail_reasons": {},
    "evicted_stale": 0,
    "last_prune": {
        "ts": None,
        "sample_size": 0,
        "checked": 0,
        "removed": 0,
        "skipped": 0,
    },
}

MEDIA_EXTENSIONS = {
    '.mp4', '.mkv', '.mov', '.avi', '.flv', '.webm', '.m3u8', '.ts', '.wmv',
    '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp'
}
APP_NAME = "Tikplayer"
APP_VERSION = "3.0"
BUILD_ID = os.getenv("TIKPLAYER_BUILD_ID", "frontend-upgrade-20261026.1")

load_dotenv()

HLS_ROOT_DIR = os.getenv("TIKPLAYER_HLS_DIR", "/tmp/tikplayer-hls")
HLS_READY_TIMEOUT_SECONDS = max(5, int(os.getenv("TIKPLAYER_HLS_READY_TIMEOUT_SECONDS", "20")))
HLS_MAX_ACTIVE_SESSIONS = max(1, int(os.getenv("TIKPLAYER_HLS_MAX_ACTIVE_SESSIONS", "2")))
HLS_CAPACITY_WAIT_TIMEOUT_SECONDS = max(1, int(os.getenv("TIKPLAYER_HLS_CAPACITY_WAIT_TIMEOUT_SECONDS", "15")))
HLS_ACTIVE_IDLE_TTL_SECONDS = max(10, int(os.getenv("TIKPLAYER_HLS_ACTIVE_IDLE_TTL_SECONDS", "30")))
HLS_UNCONSUMED_TTL_SECONDS = max(5, int(os.getenv("TIKPLAYER_HLS_UNCONSUMED_TTL_SECONDS", "10")))
HLS_COMPLETED_TTL_SECONDS = max(60, int(os.getenv("TIKPLAYER_HLS_COMPLETED_TTL_SECONDS", "300")))
HLS_PRUNE_INTERVAL_SECONDS = max(5, int(os.getenv("TIKPLAYER_HLS_PRUNE_INTERVAL_SECONDS", "10")))
HLS_MAX_DISK_BYTES = max(1024 * 1024 * 1024, int(os.getenv("TIKPLAYER_HLS_MAX_DISK_BYTES", str(10 * 1024 * 1024 * 1024))))
MEDIA_PROFILE_PROBE_TIMEOUT_SECONDS = max(5, int(os.getenv("TIKPLAYER_MEDIA_PROFILE_PROBE_TIMEOUT_SECONDS", "25")))
MEDIA_PROFILE_CACHE_MAX = max(32, int(os.getenv("TIKPLAYER_MEDIA_PROFILE_CACHE_MAX", "512")))
TOKEN_TTL_FALLBACK_SECONDS = max(300, int(os.getenv("ALIST_TOKEN_TTL_SECONDS", "21600")))
TOKEN_REFRESH_BUFFER_SECONDS = max(60, int(os.getenv("ALIST_TOKEN_REFRESH_BUFFER_SECONDS", "600")))
TOKEN_REFRESH_RETRY_SECONDS = max(30, int(os.getenv("ALIST_TOKEN_REFRESH_RETRY_SECONDS", "120")))
PLAYBACK_STORE = PlaybackStore(os.getenv("TIKPLAYER_PLAYBACK_DB", os.path.join(DATA_DIR, "playback.sqlite3")))
CATALOG_STORE = CatalogStore(os.getenv("TIKPLAYER_CATALOG_DB", os.path.join(DATA_DIR, "catalog.sqlite3")))
OPERATION_STORE = OperationStore(os.getenv("TIKPLAYER_OPERATIONS_DB", os.path.join(DATA_DIR, "operations.sqlite3")))
operation_recovery_task = None
operation_tasks = {}
operation_semaphore = asyncio.Semaphore(2)
PROBE_CONTEXT = contextvars.ContextVar("playback_probe", default=False)
source_health: Dict[str, dict] = {}
catalog_refresh_task: Optional[asyncio.Task] = None
probe_results: Dict[str, dict] = {}
CATALOG_READ_ENABLED = os.getenv('TIKPLAYER_CATALOG_READ_ENABLED', '1') == '1'


def _save_directory_checkpoint(pool):
    filename = os.path.join(DATA_DIR, 'directory_checkpoint.json')
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(filename + '.tmp', 'w', encoding='utf-8') as stream:
        json.dump(pool, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(filename + '.tmp', 0o600)
    os.replace(filename + '.tmp', filename)



def _build_source_env_prefix(source_name: str, index: int) -> str:
    safe_name = re.sub(r"[^A-Za-z0-9]+", "_", source_name).strip("_").upper()
    if safe_name:
        return f"ALIST_{safe_name}"
    return f"ALIST_SOURCE_{index + 1}"


def _apply_env_overrides(sources: List[dict]) -> List[dict]:
    if os.getenv("ALIST_ENV_OVERRIDE_ENABLED", "false").lower() not in {"1", "true", "yes", "on"}:
        return sources

    resolved_sources: List[dict] = []
    for idx, source in enumerate(sources):
        updated = dict(source)
        prefix = _build_source_env_prefix(str(source.get("name", "")), idx)
        indexed_prefix = f"ALIST_SOURCE_{idx + 1}"

        for field in ("url", "username", "password"):
            env_field = field.upper()
            env_value = os.getenv(f"{prefix}_{env_field}")
            if not env_value:
                env_value = os.getenv(f"{indexed_prefix}_{env_field}")
            if env_value:
                updated[field] = env_value

        resolved_sources.append(updated)

    return resolved_sources


def _source_random_enabled(source_conf: dict) -> bool:
    raw = source_conf.get("random_enabled", True)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return raw != 0
    if isinstance(raw, str):
        lowered = raw.strip().lower()
        if lowered in {"0", "false", "no", "off"}:
            return False
        if lowered in {"1", "true", "yes", "on"}:
            return True
    return True


def _selected_paths_from_conf(source_conf: dict) -> List[str]:
    raw_paths = source_conf.get("selected_paths") or [source_conf.get("root_path", "/")]
    normalized: List[str] = []
    for raw in raw_paths:
        np = _normalize_media_path(str(raw or "/")).rstrip("/") or "/"
        if np not in normalized:
            normalized.append(np)
    return normalized or ["/"]


def _path_in_scope(path: str, scope_path: str) -> bool:
    np = _normalize_media_path(path).rstrip("/") or "/"
    sp = _normalize_media_path(scope_path).rstrip("/") or "/"
    return np == sp or np.startswith(sp + "/")


def _token_cache_key(base_url: str, username: str, password: str) -> str:
    clean = base_url.rstrip('/').replace('/dav', '')
    raw = f"{clean}|{username}|{password}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _coerce_timestamp(value: object) -> Optional[float]:
    if isinstance(value, (int, float)):
        ts = float(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            ts = float(text)
        except ValueError:
            return None
    else:
        return None

    if ts > 1_000_000_000_000:
        ts /= 1000.0
    return ts if ts > 0 else None


def _decode_jwt_exp(token: str) -> Optional[float]:
    if not token or token.count(".") != 2:
        return None

    try:
        payload = token.split(".")[1]
        padding = "=" * (-len(payload) % 4)
        decoded = base64.urlsafe_b64decode((payload + padding).encode("utf-8"))
        data = json.loads(decoded.decode("utf-8"))
    except Exception:
        return None

    return _coerce_timestamp(data.get("exp"))


def _extract_token_expiry(token: str, auth_data: Optional[dict] = None, now: Optional[float] = None) -> float:
    issued_at = float(now if now is not None else time.time())
    payload = auth_data if isinstance(auth_data, dict) else {}

    direct_fields = (
        "expires_at",
        "expired_at",
        "expire_at",
        "expire",
        "exp",
        "expiration",
        "expires",
        "token_expires_at",
        "token_expire_at",
    )
    for field in direct_fields:
        ts = _coerce_timestamp(payload.get(field))
        if ts is not None:
            return ts

    relative_fields = (
        "expires_in",
        "expire_in",
        "ttl",
        "token_expires_in",
        "token_ttl",
    )
    for field in relative_fields:
        ttl = _coerce_timestamp(payload.get(field))
        if ttl is not None:
            return issued_at + ttl

    jwt_exp = _decode_jwt_exp(token)
    if jwt_exp is not None:
        return jwt_exp

    return issued_at + TOKEN_TTL_FALLBACK_SECONDS


def _compute_refresh_after(updated_at: float, expires_at: float) -> float:
    if expires_at <= updated_at:
        return updated_at
    return max(updated_at, expires_at - TOKEN_REFRESH_BUFFER_SECONDS)


def _build_token_record(
    token: str,
    *,
    updated_at: Optional[float] = None,
    expires_at: Optional[float] = None,
    refresh_after: Optional[float] = None,
    last_error: str = "",
) -> Dict[str, object]:
    issued_at = float(updated_at if updated_at is not None else time.time())
    resolved_expires = _coerce_timestamp(expires_at)
    if resolved_expires is None:
        resolved_expires = issued_at + TOKEN_TTL_FALLBACK_SECONDS

    resolved_refresh = _coerce_timestamp(refresh_after)
    if resolved_refresh is None:
        resolved_refresh = _compute_refresh_after(issued_at, resolved_expires)
    resolved_refresh = min(float(resolved_expires), max(float(issued_at), float(resolved_refresh)))

    return {
        "token": token,
        "updated_at": float(issued_at),
        "expires_at": float(resolved_expires),
        "refresh_after": float(resolved_refresh),
        "last_error": str(last_error or ""),
    }


def _encrypt_token_record(record: Dict[str, object]) -> Dict[str, object]:
    token = str(record.get("token") or "")
    if not token:
        return {}
    return {
        "token": _encrypt_token(token),
        "updated_at": float(record.get("updated_at") or time.time()),
        "expires_at": float(record.get("expires_at") or time.time() + TOKEN_TTL_FALLBACK_SECONDS),
        "refresh_after": float(record.get("refresh_after") or time.time()),
        "last_error": str(record.get("last_error") or ""),
    }


def _normalize_persisted_token_value(raw: object, *, now: Optional[float] = None) -> Optional[Dict[str, object]]:
    current_ts = float(now if now is not None else time.time())

    if isinstance(raw, str):
        token = _decrypt_token(raw)
        if not token:
            return None
        record = _build_token_record(
            token,
            updated_at=current_ts,
            expires_at=_decode_jwt_exp(token),
        )
        return _encrypt_token_record(record)

    if not isinstance(raw, dict):
        return None

    token_text = raw.get("token")
    if not isinstance(token_text, str) or not token_text:
        return None

    token = _decrypt_token(token_text)
    if not token:
        return None

    record = _build_token_record(
        token,
        updated_at=_coerce_timestamp(raw.get("updated_at")) or current_ts,
        expires_at=_coerce_timestamp(raw.get("expires_at")),
        refresh_after=_coerce_timestamp(raw.get("refresh_after")),
        last_error=str(raw.get("last_error") or ""),
    )
    return _encrypt_token_record(record)


def _decrypt_persisted_token_record(raw: object) -> Optional[Dict[str, object]]:
    normalized = _normalize_persisted_token_value(raw)
    if not normalized:
        return None

    token_text = normalized.get("token")
    token = _decrypt_token(str(token_text or ""))
    if not token:
        return None

    return _build_token_record(
        token,
        updated_at=_coerce_timestamp(normalized.get("updated_at")) or time.time(),
        expires_at=_coerce_timestamp(normalized.get("expires_at")),
        refresh_after=_coerce_timestamp(normalized.get("refresh_after")),
        last_error=str(normalized.get("last_error") or ""),
    )


def _token_record_is_expired(record: Optional[Dict[str, object]], now: Optional[float] = None) -> bool:
    if not record:
        return True
    current_ts = float(now if now is not None else time.time())
    expires_at = _coerce_timestamp(record.get("expires_at"))
    return expires_at is None or current_ts >= expires_at


def _token_record_needs_refresh(record: Optional[Dict[str, object]], now: Optional[float] = None) -> bool:
    if not record:
        return False
    current_ts = float(now if now is not None else time.time())
    refresh_after = _coerce_timestamp(record.get("refresh_after"))
    return refresh_after is None or current_ts >= refresh_after or _token_record_is_expired(record, current_ts)


def _mark_token_record_refresh_failure(record: Dict[str, object], error: str, now: Optional[float] = None) -> Dict[str, object]:
    current_ts = float(now if now is not None else time.time())
    retry_at = min(
        float(record.get("expires_at") or current_ts),
        current_ts + TOKEN_REFRESH_RETRY_SECONDS,
    )
    return _build_token_record(
        str(record.get("token") or ""),
        updated_at=_coerce_timestamp(record.get("updated_at")) or current_ts,
        expires_at=_coerce_timestamp(record.get("expires_at")),
        refresh_after=retry_at,
        last_error=error,
    )


def _get_cached_token_record(base_url: str, username: str, password: str) -> Optional[Dict[str, object]]:
    key = _token_cache_key(base_url, username, password)
    data = token_cache.get(key)
    if not isinstance(data, dict):
        return None

    token = data.get("token")
    if not isinstance(token, str) or not token:
        token_cache.pop(key, None)
        return None

    record = _build_token_record(
        token,
        updated_at=_coerce_timestamp(data.get("updated_at")) or time.time(),
        expires_at=_coerce_timestamp(data.get("expires_at")),
        refresh_after=_coerce_timestamp(data.get("refresh_after")),
        last_error=str(data.get("last_error") or ""),
    )
    token_cache[key] = record
    return dict(record)


def _get_cached_token(base_url: str, username: str, password: str) -> Optional[str]:
    record = _get_cached_token_record(base_url, username, password)
    if not record or _token_record_is_expired(record):
        return None
    token = record.get("token")
    if isinstance(token, str) and token:
        return token
    return None


def _set_cached_token_record(base_url: str, username: str, password: str, record: Dict[str, object]) -> None:
    key = _token_cache_key(base_url, username, password)
    token_cache[key] = _build_token_record(
        str(record.get("token") or ""),
        updated_at=_coerce_timestamp(record.get("updated_at")) or time.time(),
        expires_at=_coerce_timestamp(record.get("expires_at")),
        refresh_after=_coerce_timestamp(record.get("refresh_after")),
        last_error=str(record.get("last_error") or ""),
    )


def _set_cached_token(
    base_url: str,
    username: str,
    password: str,
    token: str,
    ttl_seconds: int = TOKEN_TTL_FALLBACK_SECONDS,
) -> None:
    record = _build_token_record(
        token,
        updated_at=time.time(),
        expires_at=time.time() + ttl_seconds,
    )
    _set_cached_token_record(base_url, username, password, record)


def _clear_cached_token(base_url: str, username: str, password: str) -> None:
    key = _token_cache_key(base_url, username, password)
    token_cache.pop(key, None)


def _load_persisted_tokens() -> None:
    global persisted_tokens
    if not os.path.exists(TOKEN_STORE_FILE):
        persisted_tokens = {}
        return
    try:
        with open(TOKEN_STORE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        os.chmod(TOKEN_STORE_FILE, 0o600)
        if isinstance(data, dict):
            migrated: Dict[str, Dict[str, object]] = {}
            needs_rewrite = False
            for k, v in data.items():
                normalized = _normalize_persisted_token_value(v)
                if normalized:
                    migrated[str(k)] = normalized
                    if v != normalized:
                        needs_rewrite = True
                else:
                    needs_rewrite = True
            persisted_tokens = migrated
            if needs_rewrite:
                _save_persisted_tokens()
        else:
            persisted_tokens = {}
    except Exception as e:
        print(f"Error: {e}")
        persisted_tokens = {}


def _save_persisted_tokens() -> None:
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(TOKEN_STORE_FILE, "w", encoding="utf-8") as f:
            json.dump(persisted_tokens, f, indent=2, ensure_ascii=False)
        os.chmod(TOKEN_STORE_FILE, 0o600)
    except Exception as e:
        print(f"Error: {e}")


def _get_persisted_token(base_url: str, username: str, password: str) -> Optional[str]:
    record = _get_persisted_token_record(base_url, username, password)
    if not record:
        return None
    token = record.get("token")
    return token if isinstance(token, str) and token else None


def _get_persisted_token_record(base_url: str, username: str, password: str) -> Optional[Dict[str, object]]:
    key = _token_cache_key(base_url, username, password)
    raw = persisted_tokens.get(key)
    if raw is None:
        return None
    record = _decrypt_persisted_token_record(raw)
    if not record:
        persisted_tokens.pop(key, None)
        _save_persisted_tokens()
        return None
    normalized = _encrypt_token_record(record)
    if raw != normalized:
        persisted_tokens[key] = normalized
        _save_persisted_tokens()
    return record


def _set_persisted_token_record(base_url: str, username: str, password: str, record: Dict[str, object]) -> None:
    key = _token_cache_key(base_url, username, password)
    normalized = _encrypt_token_record(record)
    if not normalized:
        return
    persisted_tokens[key] = normalized
    _save_persisted_tokens()


def _set_persisted_token(
    base_url: str,
    username: str,
    password: str,
    token: str,
    ttl_seconds: int = TOKEN_TTL_FALLBACK_SECONDS,
) -> None:
    record = _build_token_record(
        token,
        updated_at=time.time(),
        expires_at=time.time() + ttl_seconds,
    )
    _set_persisted_token_record(base_url, username, password, record)


def _clear_persisted_token(base_url: str, username: str, password: str) -> None:
    key = _token_cache_key(base_url, username, password)
    if key in persisted_tokens:
        persisted_tokens.pop(key, None)
        _save_persisted_tokens()


def _load_or_create_token_cipher() -> None:
    global token_cipher
    os.makedirs(DATA_DIR, exist_ok=True)

    env_key = (os.getenv("ALIST_TOKEN_ENC_KEY") or "").strip()
    if env_key:
        try:
            token_cipher = Fernet(env_key.encode("utf-8"))
            return
        except Exception as e:
            print(f"Error: invalid ALIST_TOKEN_ENC_KEY - {e}")

    try:
        if os.path.exists(TOKEN_KEY_FILE):
            with open(TOKEN_KEY_FILE, "rb") as f:
                key = f.read().strip()
        else:
            key = Fernet.generate_key()
            with open(TOKEN_KEY_FILE, "wb") as f:
                f.write(key)
            os.chmod(TOKEN_KEY_FILE, 0o600)

        token_cipher = Fernet(key)
        if os.path.exists(TOKEN_KEY_FILE):
            os.chmod(TOKEN_KEY_FILE, 0o600)
    except Exception as e:
        print(f"Error: token key init failed - {e}")
        token_cipher = None


def _encrypt_token(token: str) -> str:
    if not token_cipher:
        return token
    return token_cipher.encrypt(token.encode("utf-8")).decode("utf-8")


def _decrypt_token(token_text: str) -> Optional[str]:
    if not token_text:
        return None
    if not token_cipher:
        return token_text
    try:
        return token_cipher.decrypt(token_text.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        # 历史明文 JWT 兼容
        if token_text.count(".") == 2:
            return token_text
        return None


def _is_refreshable_token_error(error: str) -> bool:
    lowered = str(error or "").lower()
    return any(
        needle in lowered
        for needle in (
            "token is invalidated",
            "token is expired",
            "token expired",
            "token has expired",
        )
    )

# --- Alist 工具类 ---
class AlistHelper:
    @staticmethod
    def get_headers(token: str = ""):
        return {
            "Authorization": token,
            "Content-Type": "application/json",
            "User-Agent": f"{APP_NAME}/{APP_VERSION}"
        }

    @staticmethod
    async def login_with_error(
        client: httpx.AsyncClient, base_url: str, username: str, password: str
    ) -> tuple[Optional[str], Optional[str], Dict[str, object]]:
        base_url = base_url.rstrip('/')
        if base_url.endswith('/dav'): base_url = base_url[:-4]
        url = f"{base_url}/api/auth/login"
        payload = {"username": username, "password": password}
        try:
            resp = await client.post(url, json=payload, headers=AlistHelper.get_headers(), timeout=15.0)
            data = resp.json()
            if resp.status_code == 200 and data.get('code') == 200:
                token = data.get('data', {}).get('token')
                if token:
                    return token, None, {"auth_data": data.get("data", {})}
            message = data.get('message') or f"HTTP {resp.status_code}"
            return None, message, {"last_error": message}
        except Exception as e:
            print(f"Error: {e}")
            message = str(e)
            return None, message, {"last_error": message}

    @staticmethod
    async def login(client: httpx.AsyncClient, base_url: str, username: str, password: str) -> Optional[str]:
        token, _, _ = await AlistHelper.login_with_error(client, base_url, username, password)
        return token

    @staticmethod
    async def validate_token(client: httpx.AsyncClient, base_url: str, token: str) -> bool:
        clean = base_url.rstrip('/')
        if clean.endswith('/dav'):
            clean = clean[:-4]
        url = f"{clean}/api/me"
        try:
            resp = await client.get(url, headers=AlistHelper.get_headers(token), timeout=10.0)
            if resp.status_code != 200:
                return False
            data = resp.json()
            return data.get("code") == 200
        except Exception as e:
            print(f"Error: {e}")
            return False
    @staticmethod
    async def list_files_with_error(client: httpx.AsyncClient, base_url: str, token: str, path: str, refresh: bool = False) -> tuple[List[dict], Optional[str]]:
        base_url = base_url.rstrip('/').replace('/dav', '')
        url = f"{base_url}/api/fs/list"
        try:
            files, page, seen_names, expected_total = [], 1, set(), None
            while page <= 1000:
                payload = {"path": path, "password": "", "page": page, "per_page": 1000, "refresh": bool(refresh and page == 1)}
                resp = await client.post(url, headers=AlistHelper.get_headers(token), json=payload, timeout=30.0)
                if resp.status_code != 200:
                    return [], f"HTTP {resp.status_code}"
                data = resp.json()
                if data.get('code') != 200:
                    return [], f"fs/list code={data.get('code', 'invalid')}"
                body = data.get('data')
                if not isinstance(body, dict) or 'content' not in body:
                    return [], 'invalid_listing'
                content = body['content']
                if content is None and body.get('total') == 0:
                    content = []
                if not isinstance(content, list) or any(not isinstance(item, dict) or not isinstance(item.get('name'), str) or not isinstance(item.get('is_dir'), bool) for item in content):
                    return [], 'invalid_listing'
                page_names = [item['name'] for item in content]
                if len(set(page_names)) != len(page_names) or seen_names.intersection(page_names):
                    return [], 'repeated_page'
                seen_names.update(page_names)
                total = body.get('total')
                if total is not None and (not isinstance(total, int) or total < 0):
                    return [], 'invalid_total'
                if expected_total is not None and total != expected_total:
                    return [], 'listing_changed'
                expected_total = total
                files.extend(content)
                if total is not None and len(files) >= total:
                    if len(files) != total:
                        return [], 'inconsistent_total'
                    return files, None
                if total is None and len(content) < 1000:
                    return files, None
                if not content:
                    return [], 'incomplete_pagination'
                page += 1
            return [], 'pagination_limit'
        except Exception as e:
            return [], type(e).__name__

    @staticmethod
    async def list_files(client: httpx.AsyncClient, base_url: str, token: str, path: str) -> List[dict]:
        files, _ = await AlistHelper.list_files_with_error(client, base_url, token, path)
        return files

    @staticmethod
    async def get_file_details_with_error(client: httpx.AsyncClient, base_url: str, token: str, path: str) -> tuple[Optional[dict], Optional[str]]:
        base_url = base_url.rstrip('/').replace('/dav', '')
        url = f"{base_url}/api/fs/get"
        payload = {"path": path, "password": ""}
        try:
            resp = await client.post(url, headers=AlistHelper.get_headers(token), json=payload, timeout=15.0)
            data = resp.json()
            if data.get('code') == 200:
                return data['data'], None
            return None, data.get('message') or 'fs/get failed'
        except Exception as e:
            print(f"Error: {e}")
            return None, str(e)

    @staticmethod
    async def get_file_details(base_url: str, token: str, path: str):
        client = shared_http_client or httpx.AsyncClient()
        try:
            details, _ = await AlistHelper.get_file_details_with_error(client, base_url, token, path)
            return details
        finally:
            if client is not shared_http_client:
                await client.aclose()

    @staticmethod
    async def delete_file(base_url: str, token: str, full_path: str) -> tuple[bool, str]:
        base_url = base_url.rstrip('/').replace('/dav', '')
        url = f"{base_url}/api/fs/remove"
        dir_path, file_name = os.path.split(full_path)
        if not dir_path: dir_path = "/"
        payload = {"dir": dir_path, "names": [file_name]}
        try:
            client = shared_http_client or httpx.AsyncClient()
            resp = await client.post(url, headers=AlistHelper.get_headers(token), json=payload, timeout=15.0)
            data = resp.json()
            if data.get('code') == 200: return True, "Success"
            else: return False, data.get('message', 'Unknown Error')
        except Exception as e: return False, str(e)


def _normalize_source_driver_value(driver: object) -> str:
    raw = str(driver or "openlist").strip().lower()
    if raw in {"webdav", "dav"}:
        return "webdav"
    return "openlist"


class WebDavHelper:
    USER_AGENT = f"{APP_NAME}/{APP_VERSION}"
    DAV_NS = "{DAV:}"

    @staticmethod
    def build_url(base_url: str, path: str) -> str:
        base = str(base_url or "").rstrip("/")
        clean_path = _normalize_media_path(path)
        encoded_path = "/".join(
            urllib.parse.quote(part, safe="")
            for part in clean_path.split("/")
            if part
        )
        return f"{base}/{encoded_path}" if encoded_path else f"{base}/"

    @staticmethod
    def get_auth(username: str = "", password: str = "", mode: str = "basic") -> Optional[Any]:
        if not username and not password:
            return None
        if str(mode or "").lower() == "digest":
            return httpx.DigestAuth(username, password)
        return httpx.BasicAuth(username, password)

    @staticmethod
    def get_headers(username: str = "", password: str = "", mode: str = "basic") -> Dict[str, str]:
        headers = {"User-Agent": WebDavHelper.USER_AGENT}
        if (username or password) and str(mode or "").lower() != "digest":
            raw = f"{username}:{password}".encode("utf-8")
            headers["Authorization"] = "Basic " + base64.b64encode(raw).decode("ascii")
        return headers

    @staticmethod
    async def request(
        client: httpx.AsyncClient,
        method: str,
        url: str,
        username: str = "",
        password: str = "",
        *,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = 30.0,
        follow_redirects: bool = True,
        content: Optional[str] = None,
    ) -> tuple[httpx.Response, str]:
        base_headers = {"User-Agent": WebDavHelper.USER_AGENT}
        if headers:
            base_headers.update(headers)
        auth = WebDavHelper.get_auth(username, password, "basic")
        resp = await client.request(
            method,
            url,
            headers=base_headers,
            auth=auth,
            timeout=timeout,
            follow_redirects=follow_redirects,
            content=content,
        )
        www_auth = str(resp.headers.get("www-authenticate") or "").lower()
        if resp.status_code == 401 and "digest" in www_auth and (username or password):
            await resp.aclose()
            resp = await client.request(
                method,
                url,
                headers=base_headers,
                auth=WebDavHelper.get_auth(username, password, "digest"),
                timeout=timeout,
                follow_redirects=follow_redirects,
                content=content,
            )
            return resp, "digest"
        return resp, "basic" if (username or password) else ""

    @staticmethod
    def parse_multistatus(xml_text: str, request_url: str) -> List[dict]:
        root = ET.fromstring(xml_text)
        if root.tag != f"{WebDavHelper.DAV_NS}multistatus" or not root.findall(f"{WebDavHelper.DAV_NS}response"):
            raise ValueError('invalid_multistatus')
        request_path = urllib.parse.unquote(urllib.parse.urlparse(request_url).path).rstrip("/") or "/"
        items: List[dict] = []
        for response in root.findall(f".//{WebDavHelper.DAV_NS}response"):
            href_el = response.find(f"{WebDavHelper.DAV_NS}href")
            href_text = href_el.text if href_el is not None else ""
            href_path = urllib.parse.unquote(urllib.parse.urlparse(href_text or "").path).rstrip("/") or "/"
            prop = None
            for propstat in response.findall(f"{WebDavHelper.DAV_NS}propstat"):
                status_text = propstat.findtext(f"{WebDavHelper.DAV_NS}status") or ""
                if " 200 " in status_text or status_text.startswith("HTTP/1.1 200"):
                    prop = propstat.find(f"{WebDavHelper.DAV_NS}prop")
                    break
            if prop is None:
                raise ValueError('incomplete_multistatus')
            if href_path == request_path:
                continue

            display_name = prop.findtext(f"{WebDavHelper.DAV_NS}displayname") or ""
            name = urllib.parse.unquote(display_name).strip()
            if not name:
                name = os.path.basename(href_path.rstrip("/"))
            if not name:
                continue

            resourcetype = prop.find(f"{WebDavHelper.DAV_NS}resourcetype")
            is_dir = bool(
                (resourcetype is not None and resourcetype.find(f"{WebDavHelper.DAV_NS}collection") is not None)
                or str(href_text or "").endswith("/")
            )
            size_text = prop.findtext(f"{WebDavHelper.DAV_NS}getcontentlength") or "0"
            try:
                size = int(size_text)
            except Exception:
                size = 0
            items.append({
                "name": name,
                "is_dir": is_dir,
                "size": size,
                "modified": prop.findtext(f"{WebDavHelper.DAV_NS}getlastmodified") or "",
            })
        return items

    @staticmethod
    async def list_files_with_error(
        client: httpx.AsyncClient,
        base_url: str,
        username: str,
        password: str,
        path: str,
    ) -> tuple[List[dict], Optional[str], str]:
        url = WebDavHelper.build_url(base_url, path)
        body = """<?xml version="1.0" encoding="utf-8" ?><D:propfind xmlns:D="DAV:"><D:allprop/></D:propfind>"""
        try:
            resp, auth_mode = await WebDavHelper.request(
                client,
                "PROPFIND",
                url,
                username,
                password,
                headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
                content=body,
            )
            if resp.status_code in {207, 200}:
                return WebDavHelper.parse_multistatus(resp.text, url), None, auth_mode
            if resp.status_code in {401, 403}:
                return [], "WebDAV auth failed", auth_mode
            if resp.status_code == 404:
                return [], "object not found", auth_mode
            return [], f"HTTP {resp.status_code}", auth_mode
        except Exception as e:
            return [], type(e).__name__, ""

    @staticmethod
    async def test_auth(client: httpx.AsyncClient, base_url: str, username: str, password: str, path: str = "/") -> tuple[bool, Optional[str], str]:
        files, err, auth_mode = await WebDavHelper.list_files_with_error(client, base_url, username, password, path or "/")
        if err:
            return False, err, auth_mode
        return True, None, auth_mode

    @staticmethod
    async def resolve_media(
        client: httpx.AsyncClient,
        base_url: str,
        username: str,
        password: str,
        path: str,
    ) -> tuple[Optional[str], Optional[str], str]:
        url = WebDavHelper.build_url(base_url, path)
        try:
            resp, auth_mode = await WebDavHelper.request(client, "HEAD", url, username, password, timeout=15.0)
            if resp.status_code in {405, 501}:
                await resp.aclose()
                headers = {"User-Agent": WebDavHelper.USER_AGENT, "Range": "bytes=0-0"}
                async with client.stream('GET', url, auth=WebDavHelper.get_auth(username, password, auth_mode),
                                         headers=headers, follow_redirects=True, timeout=15.0) as fallback:
                    if fallback.status_code == 206 and re.fullmatch(r'bytes 0-0/\d+', fallback.headers.get('content-range', '')):
                        return url, None, auth_mode
                    return None, f"Range fallback HTTP {fallback.status_code}", auth_mode
            if resp.status_code in {200, 204, 206}:
                return url, None, auth_mode
            if resp.status_code == 404:
                return None, "object not found", auth_mode
            if resp.status_code in {401, 403}:
                return None, "WebDAV auth failed", auth_mode
            return None, f"HTTP {resp.status_code}", auth_mode
        except Exception as e:
            return None, str(e), ""

    @staticmethod
    async def delete_file(
        client: httpx.AsyncClient,
        base_url: str,
        username: str,
        password: str,
        path: str,
    ) -> tuple[bool, str]:
        """Delete one WebDAV resource and return a user-facing error on failure."""
        url = WebDavHelper.build_url(base_url, path)
        try:
            resp, _ = await WebDavHelper.request(
                client,
                "DELETE",
                url,
                username,
                password,
                timeout=30.0,
            )
            status = resp.status_code
            await resp.aclose()
            # DELETE is idempotent for the player: a concurrent delete is success.
            if status in {200, 202, 204, 404}:
                return True, "Success" if status != 404 else "Already deleted"
            if status in {401, 403}:
                return False, "WebDAV 没有删除权限（请检查账号 ACL）"
            if status == 423:
                return False, "WebDAV 文件正在使用（423 Locked）"
            return False, f"WebDAV DELETE 失败（HTTP {status}）"
        except Exception as e:
            return False, str(e)


async def get_source_token(
    client: httpx.AsyncClient,
    base_url: str,
    username: str,
    password: str,
    force_refresh: bool = False,
    verify_cached: bool = False,
) -> tuple[Optional[str], Optional[str]]:
    async def login_and_store() -> tuple[Optional[str], Optional[Dict[str, object]], Optional[str]]:
        login_result = await AlistHelper.login_with_error(client, base_url, username, password)
        if len(login_result) == 3:
            token, err, meta = login_result
        else:
            token, err = login_result  # type: ignore[misc]
            meta = {}

        if token:
            auth_data = meta.get("auth_data") if isinstance(meta, dict) else {}
            expires_at = meta.get("expires_at") if isinstance(meta, dict) else None
            record = _build_token_record(
                token,
                updated_at=time.time(),
                expires_at=expires_at or _extract_token_expiry(token, auth_data, time.time()),
            )
            _set_cached_token_record(base_url, username, password, record)
            _set_persisted_token_record(base_url, username, password, record)
            return token, record, None

        error = err or (meta.get("last_error") if isinstance(meta, dict) else None) or "Login failed"
        return None, None, str(error)

    record: Optional[Dict[str, object]] = None
    if not force_refresh:
        record = _get_cached_token_record(base_url, username, password)
        if record is None:
            record = _get_persisted_token_record(base_url, username, password)
            if record:
                _set_cached_token_record(base_url, username, password, record)

    if record and not force_refresh:
        if _token_record_needs_refresh(record):
            token, refreshed_record, refresh_err = await login_and_store()
            if token and refreshed_record:
                return token, None

            if _token_record_is_expired(record):
                _clear_cached_token(base_url, username, password)
                _clear_persisted_token(base_url, username, password)
                return None, refresh_err

            fallback_record = _mark_token_record_refresh_failure(record, refresh_err or "refresh failed")
            _set_cached_token_record(base_url, username, password, fallback_record)
            _set_persisted_token_record(base_url, username, password, fallback_record)
            token_text = str(fallback_record.get("token") or "")
            if verify_cached and token_text:
                if await AlistHelper.validate_token(client, base_url, token_text):
                    return token_text, None
                _clear_cached_token(base_url, username, password)
                _clear_persisted_token(base_url, username, password)
                return None, refresh_err
            return token_text or None, None if token_text else refresh_err

        token_text = str(record.get("token") or "")
        if token_text:
            if not verify_cached or await AlistHelper.validate_token(client, base_url, token_text):
                return token_text, None
            _clear_cached_token(base_url, username, password)
            _clear_persisted_token(base_url, username, password)

    token, _, err = await login_and_store()
    if token:
        return token, None
    return None, err

# --- FFmpeg ---
TRANSCODE_CAPABILITIES = {
    "qsv": {"ok": None, "reason": "not_probed"},
    "vaapi": {"ok": None, "reason": "not_probed"},
    "cpu": {"ok": True, "reason": "always_available"},
}

def _parse_transcode_backends() -> List[str]:
    raw = (os.getenv("TRANSCODE_BACKENDS") or "qsv,vaapi,cpu").strip().lower()
    allowed = {"qsv", "vaapi", "cpu"}
    result: List[str] = []
    for item in [x.strip() for x in raw.split(",") if x.strip()]:
        if item in allowed and item not in result:
            result.append(item)
    return result or ["qsv", "vaapi", "cpu"]


def _ffmpeg_header_args(headers: Optional[Dict[str, str]]) -> List[str]:
    if not headers:
        return []
    lines = []
    for key, value in headers.items():
        if not key or value is None:
            continue
        if str(key).lower() == "content-type":
            continue
        lines.append(f"{key}: {value}")
    if not lines:
        return []
    return ["-headers", "\r\n".join(lines) + "\r\n"]


def _run_ffprobe_json(
    input_url: str,
    headers: Optional[Dict[str, str]] = None,
    *,
    timeout_seconds: Optional[int] = None,
) -> Dict[str, object]:
    cmd = [
        "ffprobe",
        "-v", "error",
        "-rw_timeout", "15000000",
    ] + _ffmpeg_header_args(headers) + [
        "-show_entries", "format=format_name,duration,bit_rate:stream=index,codec_type,codec_name,profile,level,pix_fmt,bits_per_raw_sample,width,height,avg_frame_rate,bit_rate,channels,sample_rate:stream_tags=language,title",
        "-of", "json",
        input_url,
    ]
    try:
        process = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_seconds or MEDIA_PROFILE_PROBE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("ffprobe timed out") from exc
    except OSError as exc:
        raise RuntimeError(f"ffprobe unavailable: {exc}") from exc
    if process.returncode != 0:
        detail = (process.stderr or b"").decode("utf-8", errors="ignore").strip().splitlines()
        raise RuntimeError((detail[-1] if detail else "ffprobe failed")[:240])
    try:
        payload = json.loads((process.stdout or b"{}").decode("utf-8", errors="ignore") or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError("ffprobe returned invalid json") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("ffprobe returned invalid payload")
    return payload


def _classify_media_profile(payload: Dict[str, object], path: str) -> Dict[str, object]:
    streams = payload.get("streams") if isinstance(payload, dict) else []
    streams = streams if isinstance(streams, list) else []
    video = next((stream for stream in streams if isinstance(stream, dict) and stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if isinstance(stream, dict) and stream.get("codec_type") == "audio"), None)
    video_codec = str((video or {}).get("codec_name") or "").lower()
    video_pix_fmt = str((video or {}).get("pix_fmt") or "").lower()
    audio_codec = str((audio or {}).get("codec_name") or "").lower()
    container = os.path.splitext(_normalize_media_path(path))[1].lower()
    profile: Dict[str, object] = {
        "has_video": bool(video),
        "video_codec": video_codec,
        "video_pix_fmt": video_pix_fmt,
        "audio_codec": audio_codec,
        "container": container,
        "direct_safe": False,
        "preferred_route": "hls",
        "reason": "",
        "duration_seconds": float(((payload.get("format") or {}).get("duration") or 0) or 0),
        "width": int((video or {}).get("width") or 0),
        "height": int((video or {}).get("height") or 0),
        "video_profile": str((video or {}).get("profile") or ""),
        "video_level": int((video or {}).get("level") or 0),
        "audio_tracks": [
            {"index": stream.get("index"), "codec": stream.get("codec_name"), "language": (stream.get("tags") or {}).get("language", "")}
            for stream in streams if isinstance(stream, dict) and stream.get("codec_type") == "audio"
        ],
        "subtitle_tracks": [
            {"index": stream.get("index"), "codec": stream.get("codec_name"), "language": (stream.get("tags") or {}).get("language", "")}
            for stream in streams if isinstance(stream, dict) and stream.get("codec_type") == "subtitle"
        ],
    }
    if not video:
        profile["reason"] = "no_video_stream"
    elif container not in {".mp4", ".mov"}:
        profile["reason"] = f"container_{container.lstrip('.') or 'unknown'}"
    elif video_codec != "h264":
        profile["reason"] = f"video_codec_{video_codec or 'unknown'}"
    elif video_pix_fmt not in {"yuv420p", "yuvj420p"}:
        profile["reason"] = f"pixel_format_{video_pix_fmt or 'unknown'}"
    elif audio and audio_codec != "aac":
        profile["reason"] = f"audio_codec_{audio_codec or 'unknown'}"
    else:
        profile.update({"direct_safe": True, "preferred_route": "direct", "reason": "direct_safe"})
    return profile


def _media_profile_cache_key(source: str, path: str, meta: Optional[Dict[str, str]] = None) -> str:
    payload = {
        "source": str(source or ""),
        "path": _normalize_media_path(path),
        "etag": str((meta or {}).get("etag") or ""),
        "last_modified": str((meta or {}).get("last-modified") or ""),
        "size": str((meta or {}).get("content-length") or ""),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _read_cached_media_profile(key: str) -> Optional[Dict[str, object]]:
    cached = media_profile_cache.get(key)
    if cached is None:
        return None
    media_profile_cache.move_to_end(key)
    media_profile_counters["cache_hits"] = int(media_profile_counters.get("cache_hits", 0)) + 1
    return dict(cached)


def _cache_media_profile(key: str, profile: Dict[str, object]) -> Dict[str, object]:
    media_profile_cache[key] = dict(profile)
    media_profile_cache.move_to_end(key)
    while len(media_profile_cache) > MEDIA_PROFILE_CACHE_MAX:
        media_profile_cache.popitem(last=False)
    return dict(profile)


async def _get_media_profile(
    source: str,
    path: str,
    resolved: Optional[PlaybackResolveResult] = None,
    meta: Optional[Dict[str, str]] = None,
) -> Dict[str, object]:
    resolved = resolved or await resolve_media_playback(source, path, evict_on_not_found=False)
    _raise_for_resolve_result(resolved)
    meta = meta if meta is not None else await _head_resolved_media(resolved)
    cache_key = _media_profile_cache_key(source, path, meta)
    cached = _read_cached_media_profile(cache_key)
    if cached is not None:
        return cached

    input_url, input_headers = _hls_input_for_source(source, path, resolved)
    try:
        async with media_profile_probe_semaphore:
            payload = await asyncio.to_thread(_run_ffprobe_json, input_url, input_headers)
        profile = _classify_media_profile(payload, path)
    except Exception:
        media_profile_counters["failed"] = int(media_profile_counters.get("failed", 0)) + 1
        raise

    media_profile_counters["probed"] = int(media_profile_counters.get("probed", 0)) + 1
    if not profile.get("has_video"):
        media_profile_counters["no_video"] = int(media_profile_counters.get("no_video", 0)) + 1
    elif not profile.get("direct_safe"):
        media_profile_counters["hls_required"] = int(media_profile_counters.get("hls_required", 0)) + 1
    return _cache_media_profile(cache_key, profile)


def _is_hls_output_compatible(payload: Dict[str, object]) -> bool:
    streams = payload.get("streams") if isinstance(payload, dict) else []
    streams = streams if isinstance(streams, list) else []
    video = next((stream for stream in streams if isinstance(stream, dict) and stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if isinstance(stream, dict) and stream.get("codec_type") == "audio"), None)
    if not video or str(video.get("codec_name") or "").lower() != "h264":
        return False
    if str(video.get("pix_fmt") or "").lower() not in {"yuv420p", "yuvj420p"}:
        return False
    return not audio or str(audio.get("codec_name") or "").lower() == "aac"


def _probe_hls_output_compatible(playlist_path: str, timeout=10) -> bool:
    try:
        with open(playlist_path, "r", encoding="utf-8") as playlist:
            segment_uri = next(
                (
                    line.strip()
                    for line in playlist
                    if line.strip() and not line.lstrip().startswith("#")
                ),
                "",
            )
        segment_name = os.path.basename(urllib.parse.urlparse(segment_uri).path)
        if not _is_safe_hls_segment_name(segment_name):
            return False
        segment_path = os.path.join(os.path.dirname(playlist_path), segment_name)
        if not os.path.isfile(segment_path):
            return False
        return _is_hls_output_compatible(_run_ffprobe_json(segment_path, timeout_seconds=timeout))
    except Exception:
        return False


def _build_ffmpeg_cmd(input_url: str, backend: str, headers: Optional[Dict[str, str]] = None) -> List[str]:
    header_args = _ffmpeg_header_args(headers)
    common_input = [
        "ffmpeg",
        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_on_network_error", "1",
        "-reconnect_on_http_error", "4xx,5xx",
        "-reconnect_delay_max", "5",
        "-rw_timeout", "15000000",
    ] + header_args + ["-i", input_url]
    common_audio = ["-c:a", "aac", "-b:a", "128k", "-ac", "2"]
    common_output = ["-f", "mp4", "-movflags", "frag_keyframe+empty_moov+default_base_moof", "-frag_duration", "1000000", "pipe:1"]

    if backend == "qsv":
        return [
            "ffmpeg",
            "-init_hw_device", "vaapi=va:/dev/dri/renderD128",
            "-init_hw_device", "qsv=qs@va",
            "-filter_hw_device", "qs",
            "-reconnect", "1",
            "-reconnect_streamed", "1",
            "-reconnect_on_network_error", "1",
            "-reconnect_on_http_error", "4xx,5xx",
            "-reconnect_delay_max", "5",
            "-rw_timeout", "15000000",
        ] + header_args + [
            "-i", input_url,
            "-vf", "format=nv12,hwupload=extra_hw_frames=64",
            "-c:v", "h264_qsv",
            "-low_power", "1",
            "-bf", "0",
            "-b:v", "2500k",
            "-maxrate", "3000k",
            "-bufsize", "6000k",
            "-look_ahead", "0",
            "-g", "60",
        ] + ["-map", "0:v:0", "-map", "0:a:0?"] + common_audio + common_output

    if backend == "vaapi":
        return ["ffmpeg", "-vaapi_device", "/dev/dri/renderD128"] + header_args + ["-i", input_url] + [
            "-vf", "format=nv12,hwupload",
            "-c:v", "h264_vaapi",
            "-b:v", "2500k",
            "-maxrate", "3000k",
            "-bufsize", "6000k",
        ] + ["-map", "0:v:0", "-map", "0:a:0?"] + common_audio + common_output

    # CPU fallback
    return common_input + [
        "-map", "0:v:0", "-map", "0:a:0?",
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-tune", "zerolatency",
        "-pix_fmt", "yuv420p", "-g", "60",
        "-b:v", "2500k",
        "-maxrate", "3000k",
        "-bufsize", "6000k",
    ] + common_audio + common_output


def _cleanup_process(process):
    """安全清理 FFmpeg 子进程：kill → wait → 关闭管道"""
    try:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
    except Exception:
        pass
    log_file = getattr(process, "_tikplayer_log_file", None)
    if log_file:
        try: log_file.close()
        except Exception: pass
    for pipe in (process.stdout, process.stderr, process.stdin):
        if pipe:
            try: pipe.close()
            except Exception: pass




def _probe_backend_cmd(backend: str) -> List[str]:
    if backend == "qsv":
        return [
            "sh", "-lc",
            "rm -f /tmp/qsv-probe-src.mp4 /tmp/qsv-probe-out.mp4 && "
            "ffmpeg -hide_banner -y -f lavfi -i testsrc2=size=1280x720:rate=30 -t 1 -c:v libx264 -pix_fmt yuv420p /tmp/qsv-probe-src.mp4 >/dev/null 2>&1 && "
            "ffmpeg -hide_banner -y -init_hw_device vaapi=va:/dev/dri/renderD128 -init_hw_device qsv=qs@va -filter_hw_device qs -i /tmp/qsv-probe-src.mp4 -vf format=nv12,hwupload=extra_hw_frames=64 -c:v h264_qsv -low_power 1 -look_ahead 0 -bf 0 -g 60 -b:v 2500k -maxrate 3000k -bufsize 6000k -an /tmp/qsv-probe-out.mp4"
        ]
    if backend == "vaapi":
        return [
            "ffmpeg", "-hide_banner",
            "-init_hw_device", "vaapi=va:/dev/dri/renderD128",
            "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
            "-t", "1", "-vf", "format=nv12,hwupload", "-c:v", "h264_vaapi", "-an", "-f", "null", "-",
        ]
    return ["true"]


def probe_transcode_capabilities() -> dict:
    result = {
        "qsv": {"ok": False, "reason": "not_tested"},
        "vaapi": {"ok": False, "reason": "not_tested"},
        "cpu": {"ok": True, "reason": "always_available"},
    }

    for backend in ("qsv", "vaapi"):
        cmd = _probe_backend_cmd(backend)
        try:
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
            if p.returncode == 0:
                result[backend] = {"ok": True, "reason": "probe_ok"}
            else:
                err = (p.stderr or b"").decode(errors="ignore")
                head = err.strip().splitlines()[:2]
                result[backend] = {"ok": False, "reason": "probe_failed", "detail": " | ".join(head)}
        except Exception as e:
            result[backend] = {"ok": False, "reason": "probe_exception", "detail": str(e)}

    return result


def _capability_ok(backend: str) -> bool:
    info = TRANSCODE_CAPABILITIES.get(backend) or {}
    return bool(info.get("ok"))



def get_effective_transcode_backends() -> List[str]:
    requested = _parse_transcode_backends()
    backends = [b for b in requested if b == "cpu" or _capability_ok(b)]
    return backends or ["cpu"]

class OwnedStream(StreamingResponse):
    """Release even if ASGI disconnects before the first iteration."""
    def __init__(self, iterator, release, **kwargs):
        super().__init__(iterator, **kwargs)
        self.release = release

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                try:
                    await self.body_iterator.aclose()
                finally:
                    await self.release()


async def ffmpeg_transcode_generator(input_url, headers=None, budget=20):
    deadline = time.monotonic() + budget
    backends = get_effective_transcode_backends()
    for index, backend in enumerate(backends):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("transcode startup expired")
        cmd = _build_ffmpeg_cmd(input_url, backend, headers=headers)
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
        try:
            try:
                first = await asyncio.wait_for(proc.stdout.read(32768), remaining / (len(backends)-index))
            except TimeoutError:
                if index == len(backends)-1:
                    raise
                continue
            if not first:
                continue
            print(f"Transcode backend={backend} first_byte_ms={int((time.monotonic()+budget-deadline)*1000)}")
            yield first
            while chunk := await proc.stdout.read(32768):
                yield chunk
            if await proc.wait():
                raise RuntimeError("transcode interrupted")
            return
        finally:
            with anyio.CancelScope(shield=True):
                if proc.returncode is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                await proc.communicate()
    raise RuntimeError("no transcode backend produced data")


def _is_safe_hls_session_id(session_id: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{8,80}", str(session_id or "")))


def _is_safe_hls_segment_name(name: str) -> bool:
    return bool(re.fullmatch(r"seg_\d{5}\.ts", str(name or "")))


def _hls_session_id(
    source: str,
    path: str,
    meta: Optional[Dict[str, str]] = None,
    variant: str = "default",
) -> str:
    payload = {
        "source": source,
        "path": _normalize_media_path(path),
        "etag": str((meta or {}).get("etag") or ""),
        "last_modified": str((meta or {}).get("last-modified") or ""),
        "size": str((meta or {}).get("content-length") or ""),
        "variant": variant,
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")[:32]


def _hls_session_dir(session_id: str) -> str:
    if not _is_safe_hls_session_id(session_id):
        raise HTTPException(status_code=400, detail="invalid hls session")
    return os.path.join(HLS_ROOT_DIR, session_id)


def _hls_playlist_path(session_id: str) -> str:
    return os.path.join(_hls_session_dir(session_id), "index.m3u8")


def _hls_segment_path(session_id: str, name: str) -> str:
    if not _is_safe_hls_segment_name(name):
        raise HTTPException(status_code=400, detail="invalid hls segment")
    return os.path.join(_hls_session_dir(session_id), name)


def _playlist_ready(path: str) -> bool:
    if not os.path.exists(path) or os.path.getsize(path) <= 0:
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read(4096)
        return "#EXTM3U" in text and ("#EXTINF" in text or "#EXT-X-ENDLIST" in text)
    except Exception:
        return False


def _hls_input_for_source(source: str, path: str, resolved: PlaybackResolveResult) -> tuple[str, Optional[Dict[str, str]]]:
    if _source_driver(source) == "webdav":
        encoded_source = urllib.parse.quote(source, safe="")
        encoded_path = urllib.parse.quote(path)
        return f"http://127.0.0.1:8000/v1/stream?source={encoded_source}&path={encoded_path}", None
    return resolved.url, resolved.headers


def _common_hls_output_args(session_id: str) -> List[str]:
    session_dir = _hls_session_dir(session_id)
    return [
        "-f", "hls",
        "-hls_time", "2",
        "-hls_list_size", "0",
        "-hls_flags", "independent_segments+temp_file",
        "-hls_base_url", f"/v1/hls/segment/{session_id}/",
        "-hls_segment_filename", os.path.join(session_dir, "seg_%05d.ts"),
        os.path.join(session_dir, "index.m3u8"),
    ]


def _build_hls_ffmpeg_cmd(
    input_url: str,
    session_id: str,
    backend: str,
    headers: Optional[Dict[str, str]] = None,
) -> List[str]:
    header_args = _ffmpeg_header_args(headers)
    reconnect = [
        "-hide_banner",
        "-nostdin",
        "-y",
        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_on_network_error", "1",
        "-reconnect_on_http_error", "4xx,5xx",
        "-reconnect_delay_max", "5",
        "-rw_timeout", "15000000",
    ]
    hls_output = _common_hls_output_args(session_id)

    common_audio = ["-c:a", "aac", "-profile:a", "aac_low", "-b:a", "128k", "-ac", "2", "-ar", "48000"]
    scale_filter = "scale=w='min(1920,iw)':h='min(1080,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"
    common_video = [
        "-map", "0:v:0", "-map", "0:a:0?",
        "-profile:v", "main", "-level:v", "4.1", "-bf", "0",
        "-force_key_frames", "expr:gte(t,n_forced*2)",
    ]
    if backend == "qsv":
        return [
            "ffmpeg",
            "-init_hw_device", "vaapi=va:/dev/dri/renderD128",
            "-init_hw_device", "qsv=qs@va",
            "-filter_hw_device", "qs",
        ] + reconnect + header_args + [
            "-i", input_url,
            "-vf", f"{scale_filter},format=nv12,hwupload=extra_hw_frames=64",
            "-c:v", "h264_qsv",
            "-low_power", "1",
            "-bf", "0",
            "-b:v", "2500k",
            "-maxrate", "3000k",
            "-bufsize", "6000k",
            "-look_ahead", "0",
            "-g", "60",
        ] + common_video + common_audio + hls_output

    if backend == "vaapi":
        return ["ffmpeg", "-vaapi_device", "/dev/dri/renderD128"] + reconnect + header_args + [
            "-i", input_url,
            "-vf", f"{scale_filter},format=nv12,hwupload",
            "-c:v", "h264_vaapi",
            "-b:v", "2500k",
            "-maxrate", "3000k",
            "-bufsize", "6000k",
            "-g", "60",
        ] + common_video + common_audio + hls_output

    return ["ffmpeg"] + reconnect + header_args + [
        "-i", input_url,
        "-vf", f"{scale_filter},format=yuv420p",
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-tune", "zerolatency",
        "-b:v", "2500k",
        "-maxrate", "3000k",
        "-bufsize", "6000k",
        "-g", "60",
    ] + common_video + common_audio + hls_output


def _process_alive(process: Optional[subprocess.Popen]) -> bool:
    return bool(process and process.poll() is None)


def _hls_session_expiry_reason(info: dict, *, now: Optional[float] = None, process_alive: Optional[bool] = None) -> str:
    now = now or time.time()
    last_access = float(info.get("last_access") or info.get("created_at") or 0)
    created_at = float(info.get("created_at") or last_access)
    alive = _process_alive(info.get("process")) if process_alive is None else bool(process_alive)
    if alive and not info.get("consumer_seen") and now - created_at >= HLS_UNCONSUMED_TTL_SECONDS:
        return "unconsumed"
    if alive and now - last_access >= HLS_ACTIVE_IDLE_TTL_SECONDS:
        return "active_idle"
    if not alive and now - last_access >= HLS_COMPLETED_TTL_SECONDS:
        return "completed_expired"
    return ""


def _hls_active_session_count() -> int:
    return sum(
        1
        for info in hls_sessions.values()
        if info.get("state") == "starting" or _process_alive(info.get("process"))
    )


def _hls_disk_usage_bytes() -> int:
    total = 0
    if not os.path.isdir(HLS_ROOT_DIR):
        return total
    for root, _dirs, files in os.walk(HLS_ROOT_DIR):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def _cleanup_orphan_hls_dirs() -> None:
    if not os.path.isdir(HLS_ROOT_DIR):
        return
    for name in os.listdir(HLS_ROOT_DIR):
        target = os.path.join(HLS_ROOT_DIR, name)
        if os.path.isdir(target) and _is_safe_hls_session_id(name) and name not in hls_sessions:
            shutil.rmtree(target, ignore_errors=True)


def _hls_health_snapshot() -> dict:
    return {
        "hls_active": _hls_active_session_count(),
        "hls_waiting": int(hls_capacity_waiting),
        "hls_sessions": len(hls_sessions),
        "hls_started": int(hls_counters.get("started", 0)),
        "hls_failed": int(hls_counters.get("failed", 0)),
        "hls_queued_total": int(hls_counters.get("queued_total", 0)),
        "hls_capacity_rejected": int(hls_counters.get("capacity_rejected", 0)),
        "hls_pruned": int(hls_counters.get("pruned", 0)),
        "hls_output_validation_failed": int(hls_counters.get("output_validation_failed", 0)),
        "hls_unconsumed_pruned": int(hls_counters.get("unconsumed_pruned", 0)),
        "hls_disk_pruned": int(hls_counters.get("disk_pruned", 0)),
        "hls_compat_started": int(hls_counters.get("compat_started", 0)),
        "hls_disk_bytes": _hls_disk_usage_bytes(),
        "hls_max_disk_bytes": HLS_MAX_DISK_BYTES,
        "hls_max_active": HLS_MAX_ACTIVE_SESSIONS,
        "mp4_active": mp4_active, "max_encoders": MAX_ENCODERS,
    }


def _get_hls_session_lock(session_id: str) -> asyncio.Lock:
    # Locks stay stable for the process lifetime. Removing an unlocked lock is
    # unsafe because another coroutine may already be queued on it.
    return hls_session_locks.setdefault(session_id, asyncio.Lock())


def _remove_hls_session(session_id: str, *, count_prune: bool = False, reason: str = "") -> None:
    info = hls_sessions.pop(session_id, None) or {}
    process = info.get("process")
    if process is not None:
        _cleanup_process(process)
    shutil.rmtree(_hls_session_dir(session_id), ignore_errors=True)
    if count_prune:
        hls_counters["pruned"] = int(hls_counters.get("pruned", 0)) + 1
        if reason == "unconsumed":
            hls_counters["unconsumed_pruned"] = int(hls_counters.get("unconsumed_pruned", 0)) + 1
        if reason == "disk_budget":
            hls_counters["disk_pruned"] = int(hls_counters.get("disk_pruned", 0)) + 1


def _prune_hls_sessions(now: Optional[float] = None) -> int:
    now = now or time.time()
    removed = 0
    for session_id, info in list(hls_sessions.items()):
        if info.get("state") == "starting" or not _hls_session_expiry_reason(info, now=now):
            continue
        _remove_hls_session(session_id, count_prune=True, reason=_hls_session_expiry_reason(info, now=now))
        removed += 1
    return removed


def _prune_hls_disk_budget(required_bytes: int = 0) -> None:
    """Evict completed sessions LRU-first before allocating more HLS output."""
    while _hls_disk_usage_bytes() + required_bytes > HLS_MAX_DISK_BYTES:
        candidates = [
            (float(info.get("last_access") or info.get("created_at") or 0), session_id)
            for session_id, info in hls_sessions.items()
            if info.get("state") != "starting" and not _process_alive(info.get("process"))
        ]
        if not candidates:
            raise HlsStorageError("HLS cache is full; wait for an active transcode to finish")
        _, session_id = min(candidates)
        _remove_hls_session(session_id, count_prune=True, reason="disk_budget")


async def periodic_hls_prune_loop() -> None:
    while True:
        try:
            await asyncio.sleep(HLS_PRUNE_INTERVAL_SECONDS)
            async with hls_capacity_condition:
                _prune_hls_sessions()
                hls_capacity_condition.notify_all()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"Periodic HLS prune failed: {e}")


def _start_hls_process(
    session_id: str,
    input_url: str,
    headers: Optional[Dict[str, str]],
    variant: str,
    stopped, deadline,
) -> tuple[subprocess.Popen, str]:
    session_dir = _hls_session_dir(session_id)
    os.makedirs(session_dir, exist_ok=True)
    playlist_path = _hls_playlist_path(session_id)
    backends = ["cpu"] if variant == "compat" else get_effective_transcode_backends()
    last_error = ""

    for index, backend in enumerate(backends):
        if stopped.is_set() or time.monotonic() >= deadline:
            break
        for filename in os.listdir(session_dir):
            if filename == "hls.log" or filename.endswith(".tmp"):
                continue
            target = os.path.join(session_dir, filename)
            if os.path.isfile(target):
                os.unlink(target)
        cmd = _build_hls_ffmpeg_cmd(input_url, session_id, backend, headers=headers)
        process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ready = False
        limit = time.monotonic() + min(HLS_READY_TIMEOUT_SECONDS,
                                      (deadline - time.monotonic()) / (len(backends)-index))
        try:
            while not stopped.is_set() and time.monotonic() < limit:
                if _playlist_ready(playlist_path):
                    if _probe_hls_output_compatible(playlist_path, max(.1, min(3, limit-time.monotonic()))):
                        if stopped.is_set() or time.monotonic() >= deadline:
                            break
                        ready = True
                        print(f"HLS backend in use: {backend}")
                        return process, backend
                    hls_counters["output_validation_failed"] += 1
                    break
                if process.poll() is not None:
                    break
                stopped.wait(.1)
            last_error = f"{backend} failed to produce playlist"
        finally:
            if not ready:
                _cleanup_process(process)

    raise RuntimeError(last_error or "HLS playlist generation failed")


async def _head_resolved_media(resolved: PlaybackResolveResult) -> Dict[str, str]:
    if shared_http_client is None:
        return {}
    try:
        resp = await shared_http_client.request(
            "HEAD",
            resolved.url,
            headers=resolved.headers or {},
            auth=resolved.auth,
            follow_redirects=True,
            timeout=20.0,
        )
        return {
            key.lower(): value
            for key, value in resp.headers.items()
            if key.lower() in {"content-length", "etag", "last-modified", "accept-ranges"}
        }
    except Exception:
        return {}


async def _notify_hls_capacity_waiters() -> None:
    async with hls_capacity_condition:
        hls_capacity_condition.notify_all()


async def _reserve_hls_capacity(session_id: str, source: str, path: str, variant: str) -> None:
    global hls_capacity_waiting
    deadline = asyncio.get_running_loop().time() + HLS_CAPACITY_WAIT_TIMEOUT_SECONDS
    queued = False
    async with hls_capacity_condition:
        try:
            while (_hls_active_session_count() >= HLS_MAX_ACTIVE_SESSIONS or
                   _hls_active_session_count() + mp4_active >= MAX_ENCODERS):
                if not queued:
                    queued = True
                    hls_capacity_waiting += 1
                    hls_counters["queued_total"] = int(hls_counters.get("queued_total", 0)) + 1
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    hls_counters["capacity_rejected"] = int(hls_counters.get("capacity_rejected", 0)) + 1
                    raise HlsCapacityError("hls capacity wait timed out")
                try:
                    await asyncio.wait_for(hls_capacity_condition.wait(), timeout=min(0.5, remaining))
                except asyncio.TimeoutError:
                    pass

            now = time.time()
            hls_sessions[session_id] = {
                "source": source,
                "path": _normalize_media_path(path),
                "process": None,
                "backend": "",
                "variant": variant,
                "state": "starting",
                "created_at": now,
                "last_access": now,
                "consumer_seen": False,
            }
        finally:
            if queued:
                hls_capacity_waiting = max(0, hls_capacity_waiting - 1)


starts = {}


async def shared_start(source, path, variant, request, budget):
    """A waiter may leave without cancelling another client's start."""
    key = (source, path, variant)
    record = starts.get(key)
    if record is None:
        task = asyncio.create_task(_ensure_hls_session(source, path, variant))
        record = starts[key] = [task, 0]
    task = record[0]
    record[1] += 1
    try:
        async with asyncio.timeout(budget):
            while not task.done():
                if request and await request.is_disconnected():
                    raise ConnectionAbortedError()
                await asyncio.wait({task}, timeout=.2)
            return task.result()
    finally:
        record[1] -= 1
        if not record[1]:
            starts.pop(key, None)
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def _ensure_hls_session(source: str, path: str, variant: str = "default") -> str:
    if variant not in {"default", "compat"}:
        raise RuntimeError("invalid_hls_variant")
    deadline = time.monotonic() + HLS_READY_TIMEOUT_SECONDS
    resolved = await resolve_media_playback(source, path, evict_on_not_found=False)
    _raise_for_resolve_result(resolved)
    meta = await _head_resolved_media(resolved)
    session_id = _hls_session_id(source, path, meta, variant)
    input_url, input_headers = _hls_input_for_source(source, path, resolved)
    session_lock = _get_hls_session_lock(session_id)

    async with session_lock:
        async with hls_capacity_condition:
            _prune_hls_sessions()
            current = hls_sessions.get(session_id)
            if current:
                current["last_access"] = time.time()
                if _playlist_ready(_hls_playlist_path(session_id)):
                    return session_id
                _remove_hls_session(session_id)
                hls_capacity_condition.notify_all()

        async with hls_capacity_condition:
            _prune_hls_disk_budget()
        queued_at = time.monotonic()
        await _reserve_hls_capacity(session_id, source, path, variant)
        reserved_at = time.monotonic()

        stopped = threading.Event()
        worker = None
        try:
            profile = await _get_media_profile(source, path, resolved=resolved, meta=meta)
            if not profile.get("has_video"):
                raise RuntimeError("no_video_stream")
            worker = asyncio.create_task(asyncio.to_thread(
                _start_hls_process, session_id, input_url, input_headers, variant, stopped, deadline))
            process, backend = await asyncio.shield(worker)
            async with hls_capacity_condition:
                now = time.time()
                hls_sessions[session_id].update(process=process, backend=backend,
                    state="ready", created_at=now, last_access=now)
                hls_counters["started"] += 1
                if variant == "compat":
                    hls_counters["compat_started"] += 1
                hls_capacity_condition.notify_all()
            print(f"HLS ready backend={backend} queue_ms={int((reserved_at-queued_at)*1000)} "
                  f"prepare_ms={int((time.monotonic()-reserved_at)*1000)}")
            return session_id
        except BaseException:
            stopped.set()
            if worker:
                result, = await asyncio.gather(worker, return_exceptions=True)
                if isinstance(result, tuple):
                    _cleanup_process(result[0])
            async with hls_capacity_condition:
                hls_counters["failed"] += 1
                _remove_hls_session(session_id)
                hls_capacity_condition.notify_all()
            raise

# --- Logic ---
def _migrate_legacy_configs() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    legacy_sources = "sources.json"
    legacy_folders = "folders.json"

    if not os.path.exists(CONFIG_FILE) and os.path.exists(legacy_sources):
        try:
            with open(legacy_sources, 'r', encoding='utf-8') as src_f:
                sources = json.load(src_f)
            with open(CONFIG_FILE, 'w', encoding='utf-8') as dst_f:
                json.dump(sources, dst_f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"Error: {e}")

    if not os.path.exists(FOLDER_CONFIG_FILE) and os.path.exists(legacy_folders):
        try:
            with open(legacy_folders, 'r', encoding='utf-8') as src_f:
                folders = json.load(src_f)
            with open(FOLDER_CONFIG_FILE, 'w', encoding='utf-8') as dst_f:
                json.dump(folders, dst_f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"Error: {e}")


def load_config() -> List[dict]:
    _migrate_legacy_configs()
    if not os.path.exists(CONFIG_FILE): return []
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            sources = json.load(f)
        return _apply_env_overrides(sources)
    except Exception as e:
        raise RuntimeError("source_config_invalid") from e

def save_config(sources: List[dict]):
    store = JsonConfigStore(CONFIG_FILE)
    with store.locked():
        store.write_atomic(sources)



def _normalize_folder_item(raw: dict) -> dict:
    name = str(raw.get("name") or "").strip()
    path = _normalize_media_path(str(raw.get("path") or "/"))
    ftype = str(raw.get("type") or "direct").strip().lower()
    if ftype not in {"direct", "group"}:
        ftype = "direct"
    raw_icon = str(raw.get("icon") or "").strip()
    if raw_icon in {"📂", "folder-open"}:
        icon = "folder-open"
    elif raw_icon in {"📁", "folder"}:
        icon = "folder"
    else:
        icon = "folder-open" if ftype == "group" else "folder"
    source = str(raw.get("source") or "")
    fid = str(raw.get("id") or "").strip() or uuid.uuid4().hex
    enabled = bool(raw.get("enabled", True))
    try:
        sort_order = int(raw.get("sort_order", 100))
    except Exception:
        sort_order = 100
    note = str(raw.get("note") or "")
    last_used_at = str(raw.get("last_used_at") or "")
    return {
        "id": fid,
        "name": name,
        "path": path,
        "type": ftype,
        "icon": icon,
        "source": source,
        "enabled": enabled,
        "sort_order": sort_order,
        "note": note,
        "last_used_at": last_used_at,
    }


def _load_folders_config() -> List[dict]:
    data = JsonConfigStore(FOLDER_CONFIG_FILE).read()['items']
    # Legacy entries get deterministic IDs during read, without writing files.
    normalized = []
    for index, item in enumerate(data):
        raw = dict(item)
        if not raw.get('id'):
            raw['id'] = uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(item, sort_keys=True, ensure_ascii=False) + ':' + str(index)).hex
        normalized.append(_normalize_folder_item(raw))
    return normalized


def _save_folders_config(folders: List[dict]) -> None:
    store = JsonConfigStore(FOLDER_CONFIG_FILE)
    with store.locked():
        store.write_atomic(folders)


def _initialize_folder_config():
    """Startup-only migration; ordinary GETs never rewrite configuration."""
    _migrate_legacy_configs()
    store = JsonConfigStore(FOLDER_CONFIG_FILE)
    snapshot = store.read()
    normalized = _load_folders_config()
    if normalized != snapshot['items']:
        store.replace(normalized, snapshot['revision'])

async def deep_scan_alist(client, base_url, token, root_path, source_name) -> ScanResult:
    async def listing(path):
        return await AlistHelper.list_files_with_error(client, base_url, token, path)
    return await scan_tree(listing, root_path, source_name, MEDIA_EXTENSIONS)


async def deep_scan_webdav(client, base_url, username, password, root_path, source_name) -> ScanResult:
    async def listing(path):
        files, error, _ = await WebDavHelper.list_files_with_error(client, base_url, username, password, path)
        return files, error
    return await scan_tree(listing, root_path, source_name, MEDIA_EXTENSIONS)


def _config_revision(sources):
    return hashlib.sha256(json.dumps(sources, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _source_error_code(error):
    text = str(error or '').lower()
    if any(word in text for word in ('auth', '401', '403', 'token', 'password')):
        return 'auth_failed'
    if 'timeout' in text or 'timed out' in text:
        return 'timeout'
    if '429' in text:
        return 'rate_limited'
    return 'upstream_unavailable'


def _active_roots(sources):
    return [(src['name'], root) for src in sources if _source_random_enabled(src)
            for root in _selected_paths_from_conf(src)]


def _filter_configured_pool(sources, pool):
    roots = _active_roots(sources)
    return [media for media in pool if any(media.get('source') == name and
        _path_in_scope(media.get('path', ''), root) for name, root in roots)
        and not any(is_temporary(part) for part in media.get('path', '').split('/'))]


def _configured_instances(sources):
    instances = {}
    for src in sources:
        name = src['name']
        old = alist_instances.get(name, {})
        same = old.get('url') == src['url'] and old.get('conf', {}).get('username', '') == src.get('username', '')
        instances[name] = {'url': src['url'], 'token': old.get('token', '') if same else '', 'conf': dict(src)}
    return instances


def _restore_catalog_snapshot(sources):
    global video_pool, alist_instances
    CATALOG_STORE.initialize()
    CATALOG_STORE.configure_roots(_active_roots(sources), _config_revision(sources))
    if CATALOG_READ_ENABLED:
        video_pool = CATALOG_STORE.load_pool()
    else:
        try:
            with open(os.path.join(DATA_DIR, 'directory_checkpoint.json'), encoding='utf-8') as stream:
                video_pool = json.load(stream)
        except FileNotFoundError:
            video_pool = []
        video_pool = _filter_configured_pool(sources, video_pool)
    alist_instances = _configured_instances(sources)
    for src in sources:
        source_health[src['name']] = {'status': 'unknown', 'error': '', 'last_attempt': None}


async def _verify_root_sample(client, src, instance, root, entries):
    filename = os.path.join(DATA_DIR, 'root_canaries.json')
    try:
        with open(filename, encoding='utf-8') as stream:
            samples = json.load(stream)
    except FileNotFoundError:
        samples = {}
    except (ValueError, OSError):
        return False
    key = hashlib.sha256((src['name'] + '|' + root).encode()).hexdigest()
    sample = samples.get(key)
    if not sample:
        if not entries:
            return False
        sample = {'path': entries[0]['path']}
    paths = {item['path'] for item in entries}
    if sample['path'] not in paths:
        return False
    try:
        if _normalize_source_driver_value(src.get('driver')) == 'webdav':
            url = WebDavHelper.build_url(src['url'], sample['path'])
            auth = WebDavHelper.get_auth(src.get('username', ''), src.get('password', ''),
                                         instance['conf'].get('webdav_auth_mode', 'basic'))
            headers = {}
        else:
            details, error = await AlistHelper.get_file_details_with_error(client, src['url'], instance['token'], sample['path'])
            if error or not details:
                return False
            url = details.get('raw_url') or _build_alist_proxy_url(src['url'], sample['path'])
            headers = {} if details.get('raw_url') else AlistHelper.get_headers(instance['token'])
            auth = None
        fingerprint = await range_fingerprint(client, url, headers=headers, auth=auth)
        if not fingerprint:
            return False
        if 'fingerprint' in sample and sample['fingerprint'] != fingerprint:
            return False
        # Another source may have published its sample while HTTP was awaited.
        # Re-read and merge; the following file operations contain no await.
        try:
            with open(filename, encoding='utf-8') as stream:
                samples = json.load(stream)
        except FileNotFoundError:
            samples = {}
        samples[key] = {'path': sample['path'], 'fingerprint': fingerprint}
        os.makedirs(DATA_DIR, exist_ok=True)
        temporary = filename + '.tmp'
        with open(temporary, 'w', encoding='utf-8') as stream:
            json.dump(samples, stream, ensure_ascii=False)
        os.chmod(temporary, 0o600)
        os.replace(temporary, filename)
        return True
    except Exception:
        return False


def _reload_snapshot_unlocked() -> dict:
    return {
        "is_refreshing": bool(reload_state.get("is_refreshing", False)),
        "queue_size": int(reload_state.get("queue_size", 0)),
        "active_job_id": int(reload_state.get("active_job_id", 0)),
        "job_seq": int(reload_state.get("job_seq", 0)),
        "progress_percent": float(reload_state.get("progress_percent", 0.0)),
        "progress_stage": str(reload_state.get("progress_stage", "idle")),
        "progress_detail": str(reload_state.get("progress_detail", "")),
        "progress_completed_units": int(reload_state.get("progress_completed_units", 0)),
        "progress_total_units": int(reload_state.get("progress_total_units", 0)),
        "sources_total": int(reload_state.get("sources_total", 0)),
        "sources_done": int(reload_state.get("sources_done", 0)),
        "paths_total": int(reload_state.get("paths_total", 0)),
        "paths_done": int(reload_state.get("paths_done", 0)),
        "current_source": str(reload_state.get("current_source", "")),
        "current_path": str(reload_state.get("current_path", "")),
        "last_started_ts": reload_state.get("last_started_ts"),
        "last_finished_ts": reload_state.get("last_finished_ts"),
        "last_duration_ms": float(reload_state.get("last_duration_ms", 0.0)),
        "last_result": str(reload_state.get("last_result", "idle")),
        "last_error": str(reload_state.get("last_error", "")),
        "last_reason": str(reload_state.get("last_reason", "")),
        "total_requested": int(reload_state.get("total_requested", 0)),
        "total_completed": int(reload_state.get("total_completed", 0)),
        "total_failed": int(reload_state.get("total_failed", 0)),
    }


def _app_ready_from_reload_snapshot(snapshot: dict) -> bool:
    return (
        int(snapshot.get("total_completed", 0))
        + int(snapshot.get("total_failed", 0))
    ) > 0


async def _reload_set_progress(
    stage: str,
    detail: str = "",
    *,
    total_units: Optional[int] = None,
    completed_units: Optional[int] = None,
    sources_total: Optional[int] = None,
    sources_done: Optional[int] = None,
    paths_total: Optional[int] = None,
    paths_done: Optional[int] = None,
    current_source: Optional[str] = None,
    current_path: Optional[str] = None,
) -> None:
    async with reload_state_lock:
        if total_units is not None:
            reload_state["progress_total_units"] = max(1, int(total_units))
        if completed_units is not None:
            reload_state["progress_completed_units"] = max(0, int(completed_units))
        if sources_total is not None:
            reload_state["sources_total"] = max(0, int(sources_total))
        if sources_done is not None:
            reload_state["sources_done"] = max(0, int(sources_done))
        if paths_total is not None:
            reload_state["paths_total"] = max(0, int(paths_total))
        if paths_done is not None:
            reload_state["paths_done"] = max(0, int(paths_done))
        if current_source is not None:
            reload_state["current_source"] = str(current_source)
        if current_path is not None:
            reload_state["current_path"] = str(current_path)
        reload_state["progress_stage"] = str(stage or "running")
        reload_state["progress_detail"] = str(detail or "")

        total = max(1, int(reload_state.get("progress_total_units", 1)))
        completed = min(total, max(0, int(reload_state.get("progress_completed_units", 0))))
        reload_state["progress_percent"] = round(min(99.0, (completed / total) * 100.0), 2)


async def _run_reload_once() -> dict:
    global alist_instances, video_pool
    async with scan_lock:
        sources = copy.deepcopy(load_config())
        revision = _config_revision(sources)
        CATALOG_STORE.initialize()
        CATALOG_STORE.configure_roots(_active_roots(sources), revision)
        instances = _configured_instances(sources)
        await _reload_set_progress(stage='scanning', detail='正在逐源更新目录',
            total_units=max(1, len(sources)), completed_units=0, sources_total=len(sources))
        semaphore = asyncio.Semaphore(2)
        async with httpx.AsyncClient(limits=httpx.Limits(max_connections=8, max_keepalive_connections=4)) as client:
            async def scan_source(src):
                async with semaphore:
                    name, driver = src['name'], _normalize_source_driver_value(src.get('driver'))
                    username, password = src.get('username') or '', src.get('password') or ''
                    roots = _selected_paths_from_conf(src) if _source_random_enabled(src) else []
                    outcomes = []
                    try:
                        if driver == 'webdav':
                            ok, error, mode = await WebDavHelper.test_auth(client, src['url'], username, password,
                                (_selected_paths_from_conf(src) or ['/'])[0])
                            token = 'webdav' if ok else ''
                            if mode:
                                instances[name]['conf']['webdav_auth_mode'] = mode
                        else:
                            token, error = await get_source_token(client, src['url'], username, password, verify_cached=True)
                        if not token:
                            instances[name]['health_error'] = _source_error_code(error)
                            return name, instances[name], roots, [ScanResult(complete=False, error_code=instances[name]['health_error']) for _ in roots], 'offline'
                        instances[name]['token'] = token
                        for root in roots:
                            try:
                                if driver == 'webdav':
                                    result = await asyncio.wait_for(deep_scan_webdav(client, src['url'], username, password, root, name), 330)
                                else:
                                    result = await asyncio.wait_for(deep_scan_alist(client, src['url'], token, root, name), 330)
                            except Exception as exc:
                                result = ScanResult(complete=False, error_code=type(exc).__name__)
                            result.identity_verified = False
                            if result.complete:
                                result.identity_verified = await _verify_root_sample(client, src, instances[name], root, result.entries)
                            outcomes.append(result)
                        state = 'online' if all(r.complete for r in outcomes) else ('degraded' if any(r.entries for r in outcomes) else 'offline')
                        return name, instances[name], roots, outcomes, state
                    except Exception as exc:
                        return name, instances[name], roots, [ScanResult(complete=False, error_code=type(exc).__name__) for _ in roots], 'offline'
            scanned = await asyncio.gather(*(scan_source(src) for src in sources))

        # There are no awaits between checking config and publishing transactions.
        # A concurrent source edit cannot publish a stale scan over the new config.
        current = load_config()
        if _config_revision(current) != revision:
            CATALOG_STORE.configure_roots(_active_roots(current), _config_revision(current))
            video_pool = CATALOG_STORE.load_pool() if CATALOG_READ_ENABLED else _filter_configured_pool(current, video_pool)
            _save_directory_checkpoint(video_pool)
            alist_instances = _configured_instances(current)
            return {'status': 'superseded', 'error': 'configuration_changed'}
        failures = 0
        for name, instance, roots, results, state in scanned:
            has_any_entries = any(r.entries for r in results)
            frozen_detected = False
            for root, result in zip(roots, results):
                summary = CATALOG_STORE.apply_scan(name, root, result.entries, result.complete,
                    error=result.error_code, revision=revision,
                    allow_deletions=getattr(result, 'identity_verified', False))
                if summary.get('status') == 'deletion_frozen':
                    frozen_detected = True
                    if state != 'offline':
                        state = 'degraded' if has_any_entries else 'offline'
            source_health[name] = {'status': state, 'error': '' if state == 'online' else 'source_degraded',
                'last_attempt': int(time.time())}
            roots_status = CATALOG_STORE.get_status(source=name)
            source_health[name]['last_success'] = max((r.get('last_success') or 0 for r in roots_status), default=0) or None
            if state == 'offline':
                source_health[name]['error'] = instance.get('health_error') or next((r.error_code for r in results if r.error_code), 'deletion_frozen' if frozen_detected else 'upstream_unavailable')
            if state != 'online':
                failures += 1
        alist_instances = instances
        for removed_source in set(source_health) - set(instances):
            source_health.pop(removed_source, None)
        if CATALOG_READ_ENABLED:
            video_pool = CATALOG_STORE.load_pool()
        else:
            # Safety release: scans may add media but cannot erase old records.
            # SQLite runs in shadow until the 48-hour gate passes.
            kept = {(m['source'], m['path']): m for m in _filter_configured_pool(sources, video_pool)}
            accepted = {(m['source'], m['path']) for m in CATALOG_STORE.load_pool()}
            for name, _, roots, results, _ in scanned:
                for result in results:
                    if result.complete:
                        kept.update({(name, m['path']): m for m in result.entries if (name, m['path']) in accepted})
            video_pool = list(kept.values())
        _save_directory_checkpoint(video_pool)
        random.shuffle(video_pool)
        CATALOG_STORE.purge_tombstones()
        await _reload_set_progress(stage='finalizing', detail=f'目录 {len(video_pool)} 条，异常源 {failures}',
            completed_units=len(sources), sources_done=len(sources), current_source='', current_path='')
        return {'status': 'degraded' if failures else 'success', 'failed_sources': failures}


async def _reload_worker_loop() -> None:
    global reload_worker_task
    while True:
        async with reload_state_lock:
            if int(reload_state.get("queue_size", 0)) <= 0:
                reload_state["is_refreshing"] = False
                reload_state["progress_stage"] = "idle"
                reload_state["progress_detail"] = ""
                reload_worker_task = None
                return
            reload_state["queue_size"] = int(reload_state.get("queue_size", 0)) - 1
            reload_state["is_refreshing"] = True
            reload_state["job_seq"] = int(reload_state.get("job_seq", 0)) + 1
            reload_state["active_job_id"] = int(reload_state["job_seq"])
            reload_state["last_started_ts"] = int(time.time())
            reload_state["last_error"] = ""
            reload_state["last_result"] = "running"
            reload_state["progress_percent"] = 0.0
            reload_state["progress_stage"] = "queued"
            reload_state["progress_detail"] = "等待执行"
            reload_state["progress_completed_units"] = 0
            reload_state["progress_total_units"] = 1
            reload_state["current_source"] = ""
            reload_state["current_path"] = ""
            reload_state["sources_total"] = 0
            reload_state["sources_done"] = 0
            reload_state["paths_total"] = 0
            reload_state["paths_done"] = 0

        started = time.perf_counter()
        err = ""
        result = {}
        try:
            result = await _run_reload_once()
        except Exception as e:
            err = type(e).__name__
            print(f"Reload job failed: {err}")

        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        async with reload_state_lock:
            reload_state["last_finished_ts"] = int(time.time())
            reload_state["last_duration_ms"] = duration_ms
            reload_state["is_refreshing"] = False
            reload_state["progress_percent"] = 100.0
            total_units = max(1, int(reload_state.get("progress_total_units", 1)))
            reload_state["progress_completed_units"] = total_units
            if err:
                reload_state["last_error"] = err
                reload_state["last_result"] = "failed"
                reload_state["progress_stage"] = "failed"
                reload_state["progress_detail"] = err[:200]
                reload_state["total_failed"] = int(reload_state.get("total_failed", 0)) + 1
            else:
                reload_state["last_result"] = (result or {}).get("status", "success")
                reload_state["progress_stage"] = "completed"
                reload_state["progress_detail"] = "完成"
                reload_state["total_completed"] = int(reload_state.get("total_completed", 0)) + 1
        if not initial_reload_complete_event.is_set():
            initial_reload_complete_event.set()


async def request_reload(reason: str = "manual", dedupe: bool = True) -> dict:
    global reload_worker_task
    accepted = True
    async with reload_state_lock:
        if dedupe and (bool(reload_state.get("is_refreshing", False)) or int(reload_state.get("queue_size", 0)) > 0):
            accepted = False
        else:
            reload_state["queue_size"] = int(reload_state.get("queue_size", 0)) + 1
            reload_state["total_requested"] = int(reload_state.get("total_requested", 0)) + 1
            reload_state["last_reason"] = str(reason or "manual")

        if reload_worker_task is None or reload_worker_task.done():
            reload_worker_task = asyncio.create_task(_reload_worker_loop())

        snapshot = _reload_snapshot_unlocked()

    snapshot["accepted"] = accepted
    snapshot["reason"] = str(reason or "manual")
    return snapshot


async def get_reload_state_snapshot() -> dict:
    async with reload_state_lock:
        return _reload_snapshot_unlocked()


async def reload_system_async():
    await request_reload(reason="legacy", dedupe=True)


def _record_stream_result(
    ok: bool,
    source: str,
    reason: str = "",
    *,
    driver: str = "",
    message: str = "",
    path: str = "",
) -> None:
    if PROBE_CONTEXT.get():
        return

    now = time.time()
    path_hash = ""
    if path:
        path_hash = hashlib.sha256(_normalize_media_path(path).encode("utf-8")).hexdigest()[:12]
    stream_events.append({
        "ts": now,
        "ok": bool(ok),
        "source": str(source or ""),
        "reason": str(reason or ""),
        "driver": str(driver or ""),
        "message": str(message or "")[:240],
        "path_hash": path_hash,
    })
    stream_counters["resolve_attempts"] = int(stream_counters.get("resolve_attempts", 0)) + 1
    if ok:
        stream_counters["resolve_success"] = int(stream_counters.get("resolve_success", 0)) + 1
    else:
        stream_counters["resolve_fail"] = int(stream_counters.get("resolve_fail", 0)) + 1
        fail_reasons = stream_counters.get("fail_reasons")
        if not isinstance(fail_reasons, dict):
            fail_reasons = {}
            stream_counters["fail_reasons"] = fail_reasons
        key = str(reason or "unknown")
        fail_reasons[key] = int(fail_reasons.get(key, 0)) + 1


def _stream_health_snapshot(window_sec: int) -> dict:
    now = time.time()
    cutoff = now - max(60, int(window_sec))
    recent = [evt for evt in stream_events if float(evt.get("ts", 0.0)) >= cutoff]
    recent_total = len(recent)
    recent_fail = [evt for evt in recent if not evt.get("ok")]
    reason_counter: Dict[str, int] = {}
    source_counter: Dict[str, int] = {}
    driver_counter: Dict[str, int] = {}
    source_reason_counter: Dict[str, Dict[str, int]] = {}
    for evt in recent_fail:
        reason = str(evt.get("reason") or "unknown")
        source = str(evt.get("source") or "unknown")
        driver = str(evt.get("driver") or "unknown")
        reason_counter[reason] = int(reason_counter.get(reason, 0)) + 1
        source_counter[source] = int(source_counter.get(source, 0)) + 1
        driver_counter[driver] = int(driver_counter.get(driver, 0)) + 1
        per_source = source_reason_counter.setdefault(source, {})
        per_source[reason] = int(per_source.get(reason, 0)) + 1

    fail_rate = 0.0
    if recent_total > 0:
        fail_rate = round((len(recent_fail) / recent_total) * 100.0, 2)

    tail = []
    for evt in recent_fail[-20:]:
        tail.append({
            "ts": int(float(evt.get("ts", 0.0))),
            "source": str(evt.get("source") or ""),
            "reason": str(evt.get("reason") or ""),
            "driver": str(evt.get("driver") or ""),
            "message": str(evt.get("message") or ""),
            "path_hash": str(evt.get("path_hash") or ""),
        })

    return {
        "window_sec": int(window_sec),
        "window_total": recent_total,
        "window_fail": len(recent_fail),
        "window_fail_rate_pct": fail_rate,
        "window_fail_reasons": reason_counter,
        "window_fail_sources": source_counter,
        "window_fail_drivers": driver_counter,
        "window_fail_by_source_reason": source_reason_counter,
        "window_fail_tail": tail,
        "resolve_attempts": int(stream_counters.get("resolve_attempts", 0)),
        "resolve_success": int(stream_counters.get("resolve_success", 0)),
        "resolve_fail": int(stream_counters.get("resolve_fail", 0)),
        "fail_reasons_total": stream_counters.get("fail_reasons", {}),
        "evicted_stale": int(stream_counters.get("evicted_stale", 0)),
        "last_prune": stream_counters.get("last_prune", {}),
    }


def _playback_profile_health_snapshot() -> dict:
    return {
        "media_profile_probed": int(media_profile_counters.get("probed", 0)),
        "media_profile_cache_hits": int(media_profile_counters.get("cache_hits", 0)),
        "media_profile_failed": int(media_profile_counters.get("failed", 0)),
        "media_profile_no_video": int(media_profile_counters.get("no_video", 0)),
        "media_profile_hls_required": int(media_profile_counters.get("hls_required", 0)),
        "playback_route_starts": playback_debug_counters.get("route_starts", {}),
        "playback_no_frame_fallbacks": int(playback_debug_counters.get("no_frame_fallbacks", 0)),
    }


async def _prune_stale_media_once(sample_size=120):
    # A transient 404 is not evidence for permanent deletion. Only complete
    # scans and explicit verified user operations can remove catalog entries.
    await request_reload(reason='verification', dedupe=True)
    return {'sample_size': sample_size, 'checked': 0, 'removed': 0, 'skipped': 0,
            'note': 'verification_queued'}


async def periodic_catalog_refresh():
    interval = max(60, int(os.getenv('TIKPLAYER_REFRESH_INTERVAL_SECONDS', '300')))
    while True:
        await asyncio.sleep(interval)
        await request_reload(reason='periodic', dedupe=True)


async def periodic_stale_prune_loop() -> None:
    interval = max(120, int(os.getenv("STALE_PRUNE_INTERVAL_SEC", "900")))
    sample_size = max(10, min(int(os.getenv("STALE_PRUNE_SAMPLE_SIZE", "120")), 1000))
    while True:
        await asyncio.sleep(interval)
        try:
            result = await _prune_stale_media_once(sample_size)
            if int(result.get("checked", 0)) > 0 or int(result.get("removed", 0)) > 0:
                print(
                    "Periodic stale prune: "
                    f"sample={result.get('sample_size')} checked={result.get('checked')} "
                    f"removed={result.get('removed')} skipped={result.get('skipped')}"
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"Periodic stale prune failed: {e}")

# --- API ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    global shared_http_client, stale_prune_task, hls_prune_task, reload_worker_task, catalog_refresh_task, operation_recovery_task
    os.makedirs("image", exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(HLS_ROOT_DIR, exist_ok=True)
    PLAYBACK_STORE.initialize()
    _initialize_folder_config()
    OPERATION_STORE.initialize()
    interrupted_operations = OPERATION_STORE.recover_interrupted()
    _restore_catalog_snapshot(load_config())
    _cleanup_orphan_hls_dirs()
    _load_or_create_token_cipher()
    _load_persisted_tokens()
    try:
        subprocess.run(["ffmpeg", "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("✅ FFmpeg detected")
    except Exception as e:
        print("⚠️ FFmpeg missing")
        print(f"Error: {e}")
    shared_http_client = httpx.AsyncClient(
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=30.0),
        timeout=httpx.Timeout(connect=5.0, read=20.0, write=20.0, pool=5.0),
        follow_redirects=True,
    )
    TRANSCODE_CAPABILITIES.update(probe_transcode_capabilities())
    print(f"🎛️ Transcode capabilities: {TRANSCODE_CAPABILITIES}")
    initial_reload_complete_event.clear()
    await request_reload(reason="startup", dedupe=True)
    operation_recovery_task = asyncio.create_task(_recover_operations_after_reload(interrupted_operations))
    catalog_refresh_task = asyncio.create_task(periodic_catalog_refresh())
    hls_prune_task = asyncio.create_task(periodic_hls_prune_loop())
    yield
    active_operations = list(operation_tasks.values())
    for task in active_operations:
        task.cancel()
    if active_operations:
        await asyncio.gather(*active_operations, return_exceptions=True)
    if operation_recovery_task is not None:
        operation_recovery_task.cancel()
        with suppress(asyncio.CancelledError):
            await operation_recovery_task
        operation_recovery_task = None
    if catalog_refresh_task is not None:
        catalog_refresh_task.cancel()
        with suppress(asyncio.CancelledError):
            await catalog_refresh_task
        catalog_refresh_task = None
    if stale_prune_task is not None:
        stale_prune_task.cancel()
        with suppress(asyncio.CancelledError):
            await stale_prune_task
        stale_prune_task = None
    if hls_prune_task is not None:
        hls_prune_task.cancel()
        with suppress(asyncio.CancelledError):
            await hls_prune_task
        hls_prune_task = None
    if reload_worker_task is not None and not reload_worker_task.done():
        reload_worker_task.cancel()
        with suppress(asyncio.CancelledError):
            await reload_worker_task
        reload_worker_task = None
    for session_id in list(hls_sessions.keys()):
        _remove_hls_session(session_id)
    hls_session_locks.clear()
    if shared_http_client is not None:
        await shared_http_client.aclose()
        shared_http_client = None

app = FastAPI(lifespan=lifespan)


def _api_error(status, code, message, **details):
    raise HTTPException(status_code=status, detail={"errorCode": code, "message": message, **details})


@app.exception_handler(HTTPException)
async def api_http_error(request, exc):
    detail = exc.detail
    code = detail.get('errorCode', detail.get('error_type', 'request_failed')) if isinstance(detail, dict) else 'request_failed'
    message = detail.get('message', str(detail)) if isinstance(detail, dict) else str(detail)
    return JSONResponse({"error": {"code": code, "message": message,
                         "retryable": exc.status_code in {429, 502, 503, 504}},
                         "detail": detail}, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def api_validation_error(request, exc):
    return JSONResponse({"error": {"code": "invalid_request", "message": "请求字段不完整或格式不正确", "retryable": False},
                         "detail": [{"loc": error['loc'], "type": error['type']} for error in exc.errors()]}, status_code=422)

@app.middleware("http")
async def management_auth(request: Request, call_next):
    management = management_request(request.method, request.url.path) or (
        request.method not in {'GET', 'HEAD', 'OPTIONS'}
        and (request.url.path.startswith('/v1/config/') or request.url.path == '/v1/operations'))
    if management:
        if os.getenv('TIKPLAYER_READ_ONLY', '0') == '1' and request.url.path not in {'/v1/reload', '/v1/stream/prune_stale', '/v1/source/test-login', '/v1/source/dirs'}:
            from fastapi.responses import JSONResponse
            return JSONResponse({'detail': '灰度实例仅用于读取验证'}, status_code=403)
    return await call_next(request)


@app.get('/health/live')
async def liveness():
    return {'ok': True, 'version': APP_VERSION}


@app.get('/health/ready')
async def readiness():
    return {'ok': shared_http_client is not None, 'catalog_entries': len(video_pool),
            'degraded': any(v.get('status') == 'offline' for v in source_health.values())}


@app.get('/v1/catalog/status')
async def catalog_status():
    return {'sources': source_health, 'roots': CATALOG_STORE.get_status(),
            'entries': len(video_pool), 'playable_entries': len(_random_video_candidates()),
            'read_mode': 'catalog' if CATALOG_READ_ENABLED else 'protected_checkpoint'}

os.makedirs("image", exist_ok=True)
app.mount("/image", StaticFiles(directory="image"), name="image")
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")
if os.path.isdir('web/assets'):
    app.mount('/assets', StaticFiles(directory='web/assets'), name='assets')
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost",
        "http://localhost:8080",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
@app.get("/compat")
async def read_index():
    entry = 'web/index.html' if os.path.exists('web/index.html') else 'index.html'
    if os.path.exists(entry):
        with open(entry, "r", encoding="utf-8") as f:
            return HTMLResponse(
                content=f.read(),
                headers={
                    "Cache-Control": "no-store, max-age=0",
                    "Pragma": "no-cache",
                    "Expires": "0",
                },
            )
    return HTMLResponse("index.html missing")

@app.api_route("/manifest.json", methods=["GET", "HEAD"])
async def get_manifest():
    if os.path.exists("manifest.json"):
        return FileResponse("manifest.json", media_type="application/manifest+json")
    raise HTTPException(status_code=404)

@app.api_route("/sw.js", methods=["GET", "HEAD"])
async def get_sw():
    if os.path.exists("sw.js"):
        return FileResponse("sw.js", media_type="application/javascript")
    raise HTTPException(status_code=404)

@app.api_route("/offline.html", methods=["GET", "HEAD"])
async def get_offline():
    if os.path.exists("offline.html"):
        return FileResponse("offline.html", media_type="text/html")
    raise HTTPException(status_code=404)
# --- Source Config API ---
@app.get("/v1/sources")
async def get_sources():
    return _source_dtos(load_config())


def _source_dtos(sources):
    allowed = {'name', 'driver', 'root_path', 'selected_paths', 'random_enabled', 'playback_canary_path'}
    return [{k: v for k, v in src.items() if k in allowed} | {
        'sourceKey': src['name'],
        'url': _public_source_url(src.get('url', '')),
        'credentials_saved': bool(src.get('username') or src.get('password')),
        'health': source_health.get(src['name'], {'status': 'unknown'})
    } for src in sources]


def _public_source_url(value):
    parts = urllib.parse.urlsplit(value)
    host = parts.hostname or ''
    if ':' in host:
        host = '[' + host + ']'
    if parts.port:
        host += ':' + str(parts.port)
    return urllib.parse.urlunsplit((parts.scheme, host, parts.path, '', ''))


def _config_store(kind):
    if kind not in {'sources', 'folders'}:
        _api_error(404, 'config_not_found', '配置不存在')
    return JsonConfigStore(CONFIG_FILE if kind == 'sources' else FOLDER_CONFIG_FILE)


def _expected_revision(request=None, body_revision=None):
    value = body_revision or (request.headers.get('If-Match', '') if request else '')
    return str(value).strip().strip('"')


def _replace_config(kind, items, expected):
    try:
        return _config_store(kind).replace(items, expected)
    except ConfigConflict as exc:
        _api_error(428 if exc.code == 'revision_required' else 409, exc.code,
                   '配置已变化，请重新读取并保留当前草稿' if exc.code == 'revision_conflict' else '保存配置需要修订号',
                   currentRevision=exc.current_revision)
    except ValueError:
        _api_error(400, 'invalid_config', '配置必须是对象数组')


def _validated_source_items(items, old_items):
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        _api_error(400, 'invalid_config', '来源配置必须是对象数组')
    old_by_name = {item['name']: item for item in old_items}
    normalized, names = [], set()
    for raw in items:
        try:
            model = SourceModel(**raw)
        except Exception:
            _api_error(400, 'invalid_source', '来源名称、地址或字段格式不正确')
        if not model.name.strip() or model.name in names:
            _api_error(409, 'duplicate_source', '来源名称不能为空或重复')
        names.add(model.name)
        if raw.get('sourceKey', model.name) != model.name or model.existing_name not in {None, model.name}:
            _api_error(400, 'source_rename_unsupported', '不能修改已有来源名称，请保留其历史和目标引用')
        try:
            address = urllib.parse.urlsplit(model.url)
            valid = address.scheme in {'http', 'https'} and address.hostname and not any(
                (address.username, address.password, address.query, address.fragment))
            address.port
        except ValueError:
            valid = False
        if not valid:
            _api_error(400, 'invalid_source_url', '源地址须为不含账号、密码或查询令牌的 HTTP(S) 地址')
        body = model.model_dump(exclude={'existing_name', 'use_saved_credentials', 'revision'})
        old = old_by_name.get(model.name, {})
        for key in ('username', 'password'):
            body[key] = '' if raw.get('clearCredentials') is True else (body[key] or old.get(key, ''))
        if body.get('playback_canary_path') is None:
            body['playback_canary_path'] = old.get('playback_canary_path')
        normalized.append(body)
    return normalized


@app.get('/v1/config/{kind}')
async def get_config_snapshot(kind: str):
    snapshot = _config_store(kind).read()
    items = _source_dtos(_apply_env_overrides(copy.deepcopy(snapshot['items']))) if kind == 'sources' else _load_folders_config()
    return {'revision': snapshot['revision'], 'items': items}


@app.put('/v1/config/{kind}')
async def replace_config_snapshot(kind: str, payload: dict):
    store = _config_store(kind)
    snapshot = store.read()
    items = payload.get('items')
    if kind == 'sources':
        items = _validated_source_items(items, snapshot['items'])
    else:
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            _api_error(400, 'invalid_config', '收纳目标必须是对象数组')
        items = [_normalize_folder_item(item) for item in items]
        if len({item['id'] for item in items}) != len(items):
            _api_error(409, 'duplicate_folder_id', '收纳目标标识不能重复')
    saved = _replace_config(kind, items, payload.get('revision'))
    if kind == 'sources':
        await request_reload(reason='source_saved', dedupe=True)
    return {'revision': saved['revision'], 'items': _source_dtos(saved['items']) if kind == 'sources' else saved['items']}


@app.get('/v1/build')
async def get_build():
    return {'version': APP_VERSION, 'apiVersion': 2, 'buildId': BUILD_ID}


@app.get('/v1/capabilities')
async def get_capabilities():
    sources = load_config()
    readonly = os.getenv('TIKPLAYER_READ_ONLY', '0') == '1'
    def capabilities(item):
        result = source_capabilities(item)
        if readonly:
            result.update(move=False, rename=False, delete=False, mkdir=False)
        return result
    return {'configRevision': _config_revision(sources), 'sources': [
        {'sourceKey': item['name'], 'name': item['name'], 'capabilities': capabilities(item)} for item in sources],
        'operations': {'persistent': True, 'query': True, 'automaticUnknownRetry': False,
                       'supportedKinds': ['move', 'delete'], 'moveRequiresVerifiedNoReplace': False,
                       'identityEvidence': 'size-and-three-32KiB-content-ranges'},
        'readOnly': readonly}


def _trusted_move_mappings(sources, revision):
    return TrustedMoveMappings(os.getenv('TIKPLAYER_MOVE_MAPPINGS', os.path.join(DATA_DIR, 'move_mappings.json')), sources, revision)


def _prepare_operation(request, sources, revision):
    prepared = prepare_operation(request, sources, revision)
    if request['kind'] == 'move' and prepared['reasonCode'] not in {'configuration_changed', 'source_not_found', 'webdav_move_unsupported'}:
        try:
            openlist_move.validate_connections(request, sources)
            prepared.update(allowed=True, reasonCode='', message='支持 OpenList 原生禁止覆盖移动')
        except MoveUnavailable as exc:
            prepared.update(allowed=False, reasonCode=exc.code, message=str(exc))
    if os.getenv('TIKPLAYER_READ_ONLY', '0') == '1':
        prepared.update(allowed=False, reasonCode='read_only_instance', message='当前实例仅允许读取')
    return prepared


def _operation_request(payload, require_id=False):
    sources = load_config()
    revision = _config_revision(sources)
    try:
        request = normalize_request(payload, revision, require_id=require_id)
    except PolicyError as exc:
        _api_error(400, exc.code, str(exc))
    return request, sources, revision


@app.post('/v1/operations/prepare')
async def prepare_media_operation(payload: dict):
    request, sources, revision = _operation_request(payload)
    prepared = _prepare_operation(request, sources, revision)
    if prepared['allowed'] and request['kind'] == 'move':
        try:
            async with httpx.AsyncClient() as client:
                await openlist_move.prepare(client, request, sources, alist_instances)
        except MoveUnavailable as exc:
            prepared.update(allowed=False, reasonCode=exc.code, message=str(exc))
    if prepared['allowed'] and request['kind'] == 'delete':
        instance = alist_instances.get(request['origin']['sourceKey'])
        if not instance:
            prepared.update(allowed=False, reasonCode='source_not_ready', message='来源尚未准备好')
        else:
            details, error = await _operation_file_details(instance, request['origin']['path'])
            if error or not details or details.get('is_dir') is not False:
                prepared.update(allowed=False, reasonCode='directory_delete_not_supported' if details and details.get('is_dir') is True else 'origin_type_unverified',
                    message='此任务只支持删除文件；目录请使用空目录删除入口' if details and details.get('is_dir') is True else '无法确认源项目是文件，未允许删除')
    return prepared


async def _refresh_operation_directories(record, instances=None):
    """Invalidate OpenList directory caches after a direct upstream MOVE.

    Cache errors are metadata lag, never a reason to repeat a physical move.
    """
    instances = alist_instances if instances is None else instances
    pairs = {(record['origin']['sourceKey'], os.path.dirname(record['origin']['path']) or '/'),
             (record['destination']['sourceKey'], record['destination']['directory'])}
    errors = []
    client = shared_http_client
    owned = client is None
    if owned:
        client = httpx.AsyncClient()
    try:
        for source_key, path in sorted(pairs):
            instance = instances.get(source_key)
            if not instance:
                errors.append({'sourceKey': source_key, 'pathHash': _path_hash(path), 'errorCode': 'source_not_ready'})
                continue
            try:
                _, error = await AlistHelper.list_files_with_error(client, instance['url'], instance.get('token', ''), path, refresh=True)
                if error is not None:
                    errors.append({'sourceKey': source_key, 'pathHash': _path_hash(path), 'errorCode': 'cache_refresh_failed'})
            except Exception as exc:
                errors.append({'sourceKey': source_key, 'pathHash': _path_hash(path), 'errorCode': type(exc).__name__})
    finally:
        if owned:
            await client.aclose()
    return {'cacheRefreshPending': bool(errors), 'cacheRefreshErrors': errors}


async def _finish_confirmed_move(record, instances=None):
    try:
        metadata = await _refresh_operation_directories(record, instances=instances)
    except Exception as exc:
        metadata = {'cacheRefreshPending': True, 'cacheRefreshErrors': [{'errorCode': type(exc).__name__}]}
    instance = (alist_instances if instances is None else instances).get(record['origin']['sourceKey'])
    try:
        if instance:
            _evict_media_by_backend_path(instance['url'].rstrip('/').replace('/dav', ''), record['origin']['path'])
    except Exception:
        metadata['indexUpdatePending'] = True
    try:
        await request_reload(reason='verified_move', dedupe=True)
    except Exception:
        metadata['reloadPending'] = True
    return metadata


async def _reconcile_operation(record):
    if not record or record['status'] not in {'unknown', 'pending'}:
        return record
    sources = load_config()
    if record['configRevision'] != _config_revision(sources):
        return OPERATION_STORE.update(record['operationId'], 'unknown', error_code='configuration_changed',
            message='来源配置已变化，保留原操作待人工核验', verification=record['verification'], upstream_ref=record.get('upstreamRef'))
    if record['kind'] == 'move' and record['verification'].get('adapter') == 'openlist-native-v1':
        try:
            async with httpx.AsyncClient() as client:
                context = await openlist_move.context(client, record, sources, alist_instances)
                result = await openlist_move.verify(client, record, context)
            if result['status'] == 'confirmed':
                result.setdefault('verification', {}).update(await _finish_confirmed_move(record))
            return OPERATION_STORE.update(record['operationId'], result['status'], error_code=result.get('errorCode', ''),
                message=result['message'], verification={**record['verification'], **result.get('verification', {})},
                upstream_ref=record.get('upstreamRef'))
        except Exception:
            return OPERATION_STORE.update(record['operationId'], 'unknown', error_code='verification_unavailable',
                message='核验暂不可用；不会重发移动', verification=record['verification'], upstream_ref=record.get('upstreamRef'))
    if record['kind'] == 'move':
        try:
            mapping = _trusted_move_mappings(sources, record['configRevision']).resolve(record)
            async with httpx.AsyncClient() as client:
                await verify_live_mapping(client, record, mapping, sources, instances=alist_instances)
                result = await verify_move(client, record, mapping, record['verification'].get('originFingerprint'))
            if result['status'] == 'confirmed':
                result.setdefault('verification', {}).update(await _finish_confirmed_move(record))
            return OPERATION_STORE.update(record['operationId'], result['status'], error_code=result.get('errorCode', ''),
                message=result['message'], verification={**record['verification'], **result.get('verification', {})})
        except MoveUnavailable as exc:
            return OPERATION_STORE.update(record['operationId'], 'unknown', error_code=exc.code,
                message='实时映射核验未通过，保留原操作待核验；不会重发移动', verification=record['verification'])
        except Exception:
            return OPERATION_STORE.update(record['operationId'], 'unknown', error_code='verification_unavailable',
                message='核验暂不可用；不会自动重发移动', verification=record['verification'])
    if record['kind'] != 'delete' or not record['verification'].get('originExisted'):
        return record
    instance = alist_instances.get(record['origin']['sourceKey'])
    if not instance:
        return record
    exists, error = await _probe_media_exists(instance, record['origin']['path'])
    if not error and exists is False:
        _evict_media_by_backend_path(instance['url'].rstrip('/').replace('/dav', ''), record['origin']['path'])
        return OPERATION_STORE.update(record['operationId'], 'confirmed', message='已核验文件不存在，删除完成',
            verification={**record['verification'], 'originExists': False})
    return OPERATION_STORE.update(record['operationId'], record['status'],
        error_code='verification_unavailable' if error else 'awaiting_verification',
        message='结果尚未确认；仅核验，不会重发删除请求', verification=record['verification'])


async def _recover_operations_after_reload(records):
    try:
        await asyncio.wait_for(initial_reload_complete_event.wait(), timeout=180)
        for record in records:
            try:
                current = await _reconcile_operation(record)
                if current['status'] == 'pending' and (current['kind'] == 'delete' or current['verification'].get('adapter') == 'openlist-native-v1'):
                    _start_operation_watch(record['operationId'])
            except Exception as exc:
                print('Operation recovery deferred:', type(exc).__name__)
    except asyncio.TimeoutError:
        pass  # Records remain durable and queryable; no write is retried.


@app.post('/v1/operations')
async def submit_media_operation(payload: dict):
    request, sources, revision = _operation_request(payload, require_id=True)
    if not payload.get('configRevision'):
        _api_error(428, 'revision_required', '提交操作需要当前来源配置修订号')
    OPERATION_STORE.initialize()
    try:
        record, created = OPERATION_STORE.create(request)
    except OperationConflict as exc:
        _api_error(409, exc.code, str(exc))
    except (ValueError, TypeError):
        _api_error(400, 'invalid_operation_id', '操作标识必须为8到128位字母、数字、下划线或连字符')
    if not created:
        if record['status'] in {'pending', 'unknown'} and record['operationId'] not in operation_tasks:
            _start_operation_watch(record['operationId'])
        return await _operation_submission_feedback(record['operationId'])
    prepared = _prepare_operation(request, sources, revision)
    if not prepared['allowed']:
        return OPERATION_STORE.update(record['operationId'], 'failed', error_code=prepared['reasonCode'], message=prepared['message'])
    task = asyncio.create_task(_execute_media_operation(record))
    _track_operation_task(record['operationId'], task)
    return await _operation_submission_feedback(record['operationId'])


async def _execute_media_operation(record):
    async with operation_semaphore:
        identifier = record['operationId']
        if not OPERATION_STORE.claim(identifier):
            return
        try:
            sources = load_config()
            revision = _config_revision(sources)
            prepared = _prepare_operation(record, sources, revision)
            if not prepared['allowed']:
                OPERATION_STORE.update(identifier, 'failed', error_code=prepared['reasonCode'], message=prepared['message'])
                return
            instance = alist_instances.get(record['origin']['sourceKey'])
            if not instance:
                OPERATION_STORE.update(identifier, 'failed', error_code='source_not_ready', message='来源尚未准备好，未提交操作')
                return
            exists, error = await _probe_media_exists(instance, record['origin']['path'])
            if error or exists is not True:
                OPERATION_STORE.update(identifier, 'failed', error_code='origin_unavailable', message='无法确认源文件存在，未提交操作')
                return
            if record['kind'] == 'delete':
                details, type_error = await _operation_file_details(instance, record['origin']['path'])
                if type_error or not details or details.get('is_dir') is not False:
                    OPERATION_STORE.update(identifier, 'failed', error_code='directory_delete_not_supported' if details and details.get('is_dir') is True else 'origin_type_unverified',
                        message='此任务只允许删除已确认的文件；目录或未知类型均未提交删除')
                    return
            OPERATION_STORE.update(identifier, 'submitting', verification={'originExisted': True}, message='正在提交操作')
            if record['kind'] == 'move':
                async with httpx.AsyncClient() as client:
                    context = await openlist_move.prepare(client, record, sources, alist_instances)
                    async def persist(verification, upstream_ref=None):
                        if _config_revision(load_config()) != revision:
                            raise PolicyError('configuration_changed')
                        OPERATION_STORE.update(identifier, 'submitting', verification=verification,
                            upstream_ref=upstream_ref, message='正在提交 OpenList 移动')
                    result = await openlist_move.dispatch(client, record, context, persist)
                current = OPERATION_STORE.get(identifier)
                OPERATION_STORE.update(identifier, result['status'], error_code=result.get('errorCode', ''),
                    message=result['message'], verification={**current['verification'], **result.get('verification', {})},
                    upstream_ref=result.get('upstreamRef', current.get('upstreamRef')))
            else:
                if _config_revision(load_config()) != revision:
                    raise PolicyError('configuration_changed')
                result = await _execute_delete_video({'source': record['origin']['sourceKey'], 'path': record['origin']['path']})
                OPERATION_STORE.update(identifier, 'confirmed' if result.get('status') == 'confirmed' else 'pending',
                    message=result.get('message', '等待核验'), verification={'originExisted': True})
        except BaseException as exc:
            current = OPERATION_STORE.get(identifier)
            refused_before_dispatch = isinstance(exc, PolicyError)
            OPERATION_STORE.update(identifier, 'failed' if refused_before_dispatch else 'unknown',
                error_code=exc.code if refused_before_dispatch else 'upstream_result_unknown',
                message=str(exc) if refused_before_dispatch else '提交结果未知，请查询核验；不会自动重发请求',
                verification=current.get('verification', {}), upstream_ref=current.get('upstreamRef'))
            if isinstance(exc, (asyncio.CancelledError, KeyboardInterrupt, SystemExit)):
                raise

    current = OPERATION_STORE.get(identifier)
    if current and current['status'] == 'pending':
        _start_operation_watch(identifier)


def _track_operation_task(identifier, task):
    operation_tasks[identifier] = task
    def forget(finished):
        if operation_tasks.get(identifier) is finished:
            operation_tasks.pop(identifier, None)
    task.add_done_callback(forget)
    return task


def _start_operation_watch(identifier):
    return _track_operation_task(identifier, asyncio.create_task(_watch_operation(identifier)))


async def _operation_submission_feedback(identifier):
    # Shield durable execution from the request's timeout or disconnected client.
    deadline = time.monotonic() + 1.2
    while True:
        record = OPERATION_STORE.get(identifier)
        task = operation_tasks.get(identifier)
        remaining = deadline - time.monotonic()
        if record['status'] in {'confirmed', 'failed'} or task is None or remaining <= 0:
            return record
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=remaining)
        except asyncio.TimeoutError:
            return OPERATION_STORE.get(identifier)
        except Exception:
            return OPERATION_STORE.get(identifier)
        # Execution can hand off to a watcher while retaining the same intent.
        if operation_tasks.get(identifier) is task:
            return OPERATION_STORE.get(identifier)


async def _watch_operation(identifier):
    started = time.monotonic()
    while True:
        record = OPERATION_STORE.get(identifier)
        if not record or record['status'] not in {'pending', 'unknown'}:
            return
        current = await _reconcile_operation(record)
        # Unknown results remain available for explicit read-only reconciliation.
        if not current or current['status'] != 'pending':
            return
        await asyncio.sleep(2 if time.monotonic() - started < 60 else 10)


async def _watch_native_move(identifier):
    # Compatibility for callers recovering older native operations.
    await _watch_operation(identifier)


@app.get('/v1/operations')
async def list_media_operations(limit: int = 50):
    OPERATION_STORE.initialize()
    return {'items': OPERATION_STORE.list(limit)}


@app.get('/v1/operations/{operation_id}')
async def get_media_operation(operation_id: str):
    OPERATION_STORE.initialize()
    record = OPERATION_STORE.get(operation_id)
    if record is None:
        _api_error(404, 'operation_not_found', '操作不存在')
    return await _reconcile_operation(record)


@app.post("/v1/sources")
async def add_source(source: SourceModel, request: Request = None):
    address = urllib.parse.urlsplit(source.url)
    if address.scheme not in {'http', 'https'} or not address.hostname or address.username or address.password or address.query or address.fragment:
        raise HTTPException(status_code=400, detail='源地址须为不含账号、密码或查询令牌的 HTTP(S) 地址')
    snapshot = JsonConfigStore(CONFIG_FILE).read()
    current = snapshot['items']
    existing_name = source.existing_name or source.name
    existing = next((i for i, item in enumerate(current) if item['name'] == existing_name), None)
    body = source.model_dump(exclude={'existing_name', 'use_saved_credentials', 'revision'})
    if existing is not None:
        old = current[existing]
        if source.name != old['name']:
            raise HTTPException(status_code=400, detail='为保留历史和目录引用，此次升级暂不支持修改源名称')
        body['username'] = body.get('username') or old.get('username', '')
        body['password'] = body.get('password') or old.get('password', '')
        if body.get('playback_canary_path') is None:
            body['playback_canary_path'] = old.get('playback_canary_path')
        if any(item['name'] == source.name for i, item in enumerate(current) if i != existing):
            raise HTTPException(status_code=409, detail='源名称已存在')
        current[existing] = body
    else:
        current.append(body)
    _replace_config('sources', current, _expected_revision(request, source.revision))
    await request_reload(reason='source_saved', dedupe=True)
    return {'status': 'success', 'message': '已保存并自动刷新'}


def _source_auth_credentials(payload):
    if payload.use_saved_credentials:
        src = next((item for item in load_config() if item['name'] == payload.name), None)
        if not src or src['url'] != payload.url or _normalize_source_driver_value(src.get('driver')) != _normalize_source_driver_value(payload.driver):
            raise HTTPException(status_code=400, detail='已保存源与请求不匹配')
        return payload.username or src.get('username', ''), payload.password or src.get('password', '')
    return payload.username, payload.password


@app.post("/v1/source/test-login")
async def test_source_login(payload: SourceAuthModel):
    username, password = _source_auth_credentials(payload)
    async with httpx.AsyncClient() as client:
        if _normalize_source_driver_value(payload.driver) == "webdav":
            ok, login_err, _ = await WebDavHelper.test_auth(client, payload.url, username, password)
            if not ok:
                raise HTTPException(status_code=400, detail=login_err or "WebDAV login failed")
        else:
            token, login_err = await get_source_token(client, payload.url, username, password, force_refresh=True)
            if not token:
                raise HTTPException(status_code=400, detail=login_err or "Login failed")
    return {"status": "success"}


@app.post("/v1/source/dirs")
async def browse_source_dirs(payload: SourceDirsModel):
    username, password = _source_auth_credentials(payload)
    async with httpx.AsyncClient() as client:
        if _normalize_source_driver_value(payload.driver) == "webdav":
            files, err, _ = await WebDavHelper.list_files_with_error(client, payload.url, username, password, payload.path or "/")
        else:
            token, login_err = await get_source_token(client, payload.url, username, password)
            if not token:
                raise HTTPException(status_code=400, detail=login_err or "Login failed")
            files, err = await AlistHelper.list_files_with_error(client, payload.url, token, payload.path or "/", refresh=payload.refresh)
            if err and _is_refreshable_token_error(err):
                token, login_err = await get_source_token(client, payload.url, username, password, force_refresh=True)
                if not token:
                    raise HTTPException(status_code=400, detail=login_err or "Login failed")
                files, err = await AlistHelper.list_files_with_error(client, payload.url, token, payload.path or "/", refresh=payload.refresh)
        if err:
            raise HTTPException(status_code=502, detail=err)

    return [
        {
            "name": item.get("name", ""),
            "path": os.path.join(payload.path or "/", item.get("name", "")).replace("\\", "/"),
            "is_dir": bool(item.get("is_dir", False)),
        }
        for item in files
        if item.get("is_dir")
    ]

@app.post("/v1/reload")
async def reload_sources():
    """手动触发源配置刷新"""
    try:
        snapshot = await request_reload(reason="manual", dedupe=False)
        return {
            "status": "success",
            "message": "Reload queued",
            "queue_size": snapshot.get("queue_size", 0),
            "active_job_id": snapshot.get("active_job_id", 0),
            "progress_percent": snapshot.get("progress_percent", 0.0),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/v1/reload/status")
async def get_reload_status():
    """获取当前刷新状态"""
    snap = await get_reload_state_snapshot()
    return {
        "is_refreshing": bool(snap.get("is_refreshing", False)),
        "sources_count": len(alist_instances),
        "video_pool_size": len(video_pool),
        "queue_size": int(snap.get("queue_size", 0)),
        "active_job_id": int(snap.get("active_job_id", 0)),
        "progress_percent": float(snap.get("progress_percent", 0.0)),
        "progress_stage": str(snap.get("progress_stage", "idle")),
        "progress_detail": str(snap.get("progress_detail", "")),
        "progress_completed_units": int(snap.get("progress_completed_units", 0)),
        "progress_total_units": int(snap.get("progress_total_units", 0)),
        "sources_total": int(snap.get("sources_total", 0)),
        "sources_done": int(snap.get("sources_done", 0)),
        "paths_total": int(snap.get("paths_total", 0)),
        "paths_done": int(snap.get("paths_done", 0)),
        "current_source": str(snap.get("current_source", "")),
        "current_path": str(snap.get("current_path", "")),
        "last_started_ts": snap.get("last_started_ts"),
        "last_finished_ts": snap.get("last_finished_ts"),
        "last_duration_ms": float(snap.get("last_duration_ms", 0.0)),
        "last_result": str(snap.get("last_result", "idle")),
        "last_error": str(snap.get("last_error", "")),
        "last_reason": str(snap.get("last_reason", "")),
        "total_requested": int(snap.get("total_requested", 0)),
        "total_completed": int(snap.get("total_completed", 0)),
        "total_failed": int(snap.get("total_failed", 0)),
    }


@app.get("/v1/reload/queue")
async def get_reload_queue():
    return await get_reload_status()


@app.get("/v1/stream/health")
async def get_stream_health(window_sec: int = 600):
    window_sec = max(60, min(int(window_sec), 86400))
    payload = _stream_health_snapshot(window_sec)
    snap = await get_reload_state_snapshot()
    payload.update({
        "app_ready": _app_ready_from_reload_snapshot(snap),
        "is_refreshing": bool(snap.get("is_refreshing", False)),
        "reload_queue_size": int(snap.get("queue_size", 0)),
        "reload_progress_percent": float(snap.get("progress_percent", 0.0)),
        "reload_progress_stage": str(snap.get("progress_stage", "idle")),
        "sources_count": len(alist_instances),
        "video_pool_size": len(video_pool),
        "stream_events_cached": len(stream_events),
    })
    payload.update(_hls_health_snapshot())
    payload.update(_playback_profile_health_snapshot())
    return payload


def _canary_path_for_source(source: str) -> str:
    instance = alist_instances.get(source) or {}
    conf = instance.get("conf", {})
    explicit = str(conf.get("playback_canary_path") or conf.get("canary_path") or "").strip()
    if explicit:
        return _normalize_media_path(explicit)
    # Sample identity is persisted separately from credentials.
    filename = os.path.join(DATA_DIR, "canaries.json")
    try:
        with open(filename, encoding="utf-8") as stream:
            samples = json.load(stream)
    except FileNotFoundError:
        samples = {}
    except (ValueError, OSError):
        return ""
    if samples.get(source):
        return str(samples[source])
    for media in video_pool:
        if str(media.get("source") or "") == source and media.get("path"):
            samples[source] = str(media["path"])
            os.makedirs(DATA_DIR, exist_ok=True)
            temporary = filename + ".tmp"
            with open(temporary, "w", encoding="utf-8") as stream:
                json.dump(samples, stream, ensure_ascii=False)
            os.chmod(temporary, 0o600)
            os.replace(temporary, filename)
            return str(media["path"])
    return ""


@app.get("/v1/playback/canary")
async def playback_canary():
    if shared_http_client is None:
        return {"ok": False, "error_type": "upstream_unavailable", "sources": []}
    names = {src["name"] for src in load_config()}
    async def probe(source):
        path = _canary_path_for_source(source)
        item = {"source": source, "driver": _source_driver(source),
                "path_hash": _path_hash(path) if path else "", "range_ok": False,
                "resolve_status": "unknown", "error_type": "", "probe_status": None}
        if not path:
            item["error_type"] = "sample_not_configured"
            return item
        context = PROBE_CONTEXT.set(True)
        try:
            resolved = await asyncio.wait_for(resolve_media_playback(source, path, evict_on_not_found=False), 20)
            item["resolve_status"] = resolved.status
            item["error_type"] = resolved.error_type
            if resolved.status == "ok":
                headers = dict(resolved.headers or {})
                headers["Range"] = "bytes=0-0"
                async with shared_http_client.stream("GET", resolved.url, headers=headers,
                        auth=resolved.auth, follow_redirects=True, timeout=12.0) as resp:
                    item["probe_status"] = resp.status_code
                    header_ok = bool(re.fullmatch(r"bytes 0-0/[1-9][0-9]*", resp.headers.get("content-range", "")))
                    content = b""
                    if resp.status_code == 206 and header_ok:
                        async for chunk in resp.aiter_bytes():
                            content += chunk[:2]
                            if content:
                                break
                    item["range_ok"] = resp.status_code == 206 and header_ok and len(content) == 1
                    if not item["range_ok"]:
                        item["error_type"] = "range_invalid"
        except Exception as exc:
            item["error_type"] = type(exc).__name__
        finally:
            PROBE_CONTEXT.reset(context)
        item["resolve_status"] = "ok" if item["range_ok"] else item["resolve_status"]
        probe_results[source] = {**item, "checked_at": int(time.time())}
        return item
    results = await asyncio.gather(*(probe(name) for name in sorted(names)))
    return {"ok": bool(results) and all(item["range_ok"] for item in results), "sources": results}


@app.post("/v1/stream/prune_stale")
async def prune_stale_stream_entries(sample_size: int = 120):
    result = await _prune_stale_media_once(sample_size)
    return {"status": "success", **result, "video_pool_size": len(video_pool)}


@app.delete("/v1/sources/{name}")
async def remove_source(name: str, request: Request = None):
    current = JsonConfigStore(CONFIG_FILE).read()['items']
    current = [s for s in current if s['name'] != name]
    _replace_config('sources', current, _expected_revision(request))
    asyncio.create_task(request_reload(reason="source_deleted", dedupe=True))
    return {"status": "success", "message": "已删除并自动刷新"}

# --- Folder Config API ---
@app.get("/v1/folders")
async def get_folders():
    return _load_folders_config()


@app.post("/v1/folders")
async def save_folders(folders: List[dict], request: Request = None):
    normalized = [_normalize_folder_item(item) for item in folders]
    saved = _replace_config('folders', normalized, _expected_revision(request))
    return {"status": "success", "count": len(normalized), "revision": saved['revision']}


@app.post("/v1/folders/item")
async def create_folder_item(payload: FolderConfigModel, request: Request = None):
    folders = _load_folders_config()
    item = _normalize_folder_item(payload.dict())
    folders.append(item)
    saved = _replace_config('folders', folders, _expected_revision(request))
    return {"status": "success", "item": item, "revision": saved['revision']}


@app.put("/v1/folders/{folder_id}")
async def update_folder_item(folder_id: str, payload: FolderConfigModel, request: Request = None):
    folders = _load_folders_config()
    idx = next((i for i, f in enumerate(folders) if f.get("id") == folder_id), -1)
    if idx < 0:
        raise HTTPException(status_code=404, detail="folder config not found")
    body = payload.dict()
    body["id"] = folder_id
    folders[idx] = _normalize_folder_item(body)
    saved = _replace_config('folders', folders, _expected_revision(request))
    return {"status": "success", "item": folders[idx], "revision": saved['revision']}


@app.delete("/v1/folders/{folder_id}")
async def delete_folder_item(folder_id: str, request: Request = None):
    folders = _load_folders_config()
    new_folders = [f for f in folders if f.get("id") != folder_id]
    if len(new_folders) == len(folders):
        raise HTTPException(status_code=404, detail="folder config not found")
    saved = _replace_config('folders', new_folders, _expected_revision(request))
    return {"status": "success", "message": "配置已删除", "revision": saved['revision']}


@app.delete("/v1/folders-target")
async def delete_folder_target(payload: FolderTargetDeleteModel):
    source_name = payload.source
    dir_path = _normalize_media_path(payload.path)
    if source_name not in alist_instances:
        raise HTTPException(status_code=404, detail="source not found")
    _raise_if_readonly_source(source_name, "delete_folder", dir_path)

    instance = alist_instances[source_name]
    conf = instance.get('conf', {})
    token = instance['token']

    # 仅允许删除空目录（避免误删）
    files, err = await AlistHelper.list_files_with_error(
        shared_http_client or httpx.AsyncClient(),
        instance['url'].rstrip('/').replace('/dav', ''),
        token,
        dir_path,
    )
    if err:
        raise HTTPException(status_code=502, detail=err)
    if files:
        raise HTTPException(status_code=400, detail="目录非空，禁止删除")

    base_url = instance['url'].rstrip('/').replace('/dav', '')
    url = f"{base_url}/api/fs/remove"
    parent, name = os.path.split(dir_path.rstrip('/'))
    parent = parent or '/'
    body = {"dir": parent, "names": [name]}

    client = shared_http_client or httpx.AsyncClient()
    resp = await client.post(url, headers=AlistHelper.get_headers(token), json=body, timeout=15.0)
    data = resp.json()
    if data.get('code') != 200:
        msg = str(data.get('message') or 'delete dir failed')
        if 'token' in msg.lower():
            new_token, _ = await get_source_token(
                shared_http_client, base_url,
                str(conf.get('username') or ''), str(conf.get('password') or ''), force_refresh=True)
            if new_token:
                instance['token'] = new_token
        raise HTTPException(status_code=500, detail=msg)

    return {"status": "success", "message": "真实目录已删除"}

def _safe_playback_debug_path(path: str) -> str:
    return _path_hash(path or "/")


@app.post("/v1/playback-debug")
async def playback_debug(payload: PlaybackDebugEventModel):
    if payload.phase == "start":
        route_starts = playback_debug_counters.get("route_starts")
        if not isinstance(route_starts, dict):
            route_starts = {}
            playback_debug_counters["route_starts"] = route_starts
        route = payload.mode if payload.mode in {"direct","hls","transcode"} else "unknown"
        route_starts[route] = int(route_starts.get(route, 0)) + 1
    if str(payload.detail or "") == "no_video_frames":
        playback_debug_counters["no_frame_fallbacks"] = int(playback_debug_counters.get("no_frame_fallbacks", 0)) + 1
    def tag(value):
        return value if re.fullmatch(r"[a-zA-Z0-9_.:-]{0,72}", value) else "other"
    print(
        f"📱 PlaybackDebug selection={tag(payload.selection)} elapsed_ms={payload.elapsed_ms} "
        f"attempt={payload.attempt_id} phase={tag(payload.phase)} mode={tag(payload.mode)} "
        f"path_hash={_safe_playback_debug_path(payload.raw_path)} detail={tag(payload.detail)}"
    )
    return {"status": "ok"}

# --- Media API ---
@app.get("/v1/transcode/capabilities")
async def get_transcode_capabilities():
    requested = _parse_transcode_backends()
    effective = get_effective_transcode_backends()
    return {
        "requested": requested,
        "effective": effective,
        "capabilities": TRANSCODE_CAPABILITIES,
    }


@app.get("/v1/playback/profile")
async def get_playback_profile(source: str, path: str):
    try:
        profile = await _get_media_profile(source, path)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail={
            "error_type": "profile_probe_failed",
            "message": str(exc)[:240],
        })
    if not profile.get("has_video"):
        raise HTTPException(status_code=422, detail={
            "error_type": "no_video_stream",
            "message": "The selected file has no video stream",
        })
    meta = await _head_resolved_media(await resolve_media_playback(source, path, evict_on_not_found=False))
    return {
        "direct_safe": bool(profile.get("direct_safe")),
        "preferred_route": str(profile.get("preferred_route") or "hls"),
        "reason": str(profile.get("reason") or "unknown"),
        "video_codec": str(profile.get("video_codec") or ""),
        "audio_codec": str(profile.get("audio_codec") or ""),
        "duration_seconds": float(profile.get("duration_seconds") or 0),
        "width": int(profile.get("width") or 0),
        "height": int(profile.get("height") or 0),
        "video_profile": str(profile.get("video_profile") or ""),
        "video_level": int(profile.get("video_level") or 0),
        "audio_tracks": profile.get("audio_tracks") or [],
        "subtitle_tracks": profile.get("subtitle_tracks") or [],
        "range_supported": "bytes" in str(meta.get("accept-ranges") or "").lower(),
    }


@app.post("/v1/playback/sessions")
async def create_playback_session(payload: PlaybackSessionCreateModel):
    """Open one authoritative playback session for a selected media item."""
    resolved = await resolve_media_playback(payload.source, payload.path, evict_on_not_found=False)
    _raise_for_resolve_result(resolved)
    profile = await _get_media_profile(payload.source, payload.path, resolved=resolved)
    if not profile.get("has_video"):
        raise HTTPException(status_code=422, detail={"error_type": "no_video_stream"})
    meta = await _head_resolved_media(resolved)
    range_supported = "bytes" in str(meta.get("accept-ranges") or "").lower()
    decision = choose_route(profile, range_supported)
    record = PLAYBACK_STORE.create_session(
        payload.source,
        _normalize_media_path(payload.path),
        decision.route,
        resume=str(payload.mode).lower() == "library",
    )
    encoded_source = urllib.parse.quote(payload.source, safe="")
    encoded_path = urllib.parse.quote(_normalize_media_path(payload.path), safe="")
    return {
        "session_id": record["id"],
        "route": decision.route,
        "reason": decision.reason,
        "resume_position": record["resume_position"],
        "duration_seconds": float(profile.get("duration_seconds") or 0),
        "range_supported": range_supported,
        "urls": {
            "direct": f"/v1/stream?source={encoded_source}&path={encoded_path}",
            "hls": f"/v1/hls/playlist?source={encoded_source}&path={encoded_path}",
        },
    }


@app.put("/v1/playback/sessions/{session_id}/progress")
async def update_playback_progress(session_id: str, payload: PlaybackProgressModel):
    try:
        PLAYBACK_STORE.save_progress(session_id, payload.position_seconds, payload.duration_seconds, payload.completed)
    except KeyError:
        raise HTTPException(status_code=404, detail={"error_type": "playback_session_not_found"})
    return {"status": "ok"}


@app.post("/v1/playback/sessions/{session_id}/commands")
async def playback_command(session_id: str, payload: PlaybackCommandModel):
    # Commands are intentionally explicit even when no server-side work is
    # needed today; this keeps quality/audio/subtitle controls session-scoped.
    if payload.command not in {"quality", "audio_track", "subtitle_track"}:
        raise HTTPException(status_code=400, detail={"error_type": "unsupported_playback_command"})
    return {"status": "accepted", "session_id": session_id, "command": payload.command}


@app.delete("/v1/playback/sessions/{session_id}")
async def close_playback_session(session_id: str):
    PLAYBACK_STORE.close_session(session_id)
    return {"status": "ok"}

@app.get("/v1/get_video")
async def get_random_video(request: Request):
    candidates = _random_video_candidates()
    if not candidates:
        asyncio.create_task(request_reload(reason="empty_pool", dedupe=True))
        raise HTTPException(status_code=503, detail="媒体源暂不可用，正在重试" if video_pool else "正在初始化媒体目录")
    media = random.choice(candidates)
    return build_media_response(request, media)

def build_media_response(request: Request, media: dict):
    encoded_path = urllib.parse.quote(media['path'])
    encoded_source = urllib.parse.quote(str(media['source']), safe="")
    # Use root-relative URLs to avoid mixed-content issues behind reverse proxies
    # (e.g. app served over HTTPS while uvicorn sees HTTP internally).
    stream_url = f"/v1/stream?source={encoded_source}&path={encoded_path}"
    transcode_url = f"/v1/transcode?source={encoded_source}&path={encoded_path}"
    hls_url = f"/v1/hls/playlist?source={encoded_source}&path={encoded_path}"
    download_url = f"/v1/download?source={encoded_source}&path={encoded_path}"
    return {
        "url": stream_url, "transcode_url": transcode_url, "hls_url": hls_url, "download_url": download_url,
        "source": media['source'], "raw_path": media['path'], "img_url": media.get('thumb') or "",
        "type": media.get('type', 'video'),
        "name": os.path.basename(media['path'])
    }


def _evict_media_from_pool(source: str, path: str) -> None:
    # Compatibility hook: transient playback failures schedule verification.
    # They must never mutate the durable or visible media directory.
    return None


def _sources_with_consecutive_failures(limit: int = 3, window_sec: int = 600) -> set[str]:
    cutoff = time.time() - max(60, int(window_sec))
    relevant = [evt for evt in stream_events if float(evt.get("ts", 0.0)) >= cutoff]
    blocked: set[str] = set()
    sources = {str(evt.get("source") or "") for evt in relevant if evt.get("source")}
    for source in sources:
        source_events = [evt for evt in relevant if str(evt.get("source") or "") == source]
        tail = source_events[-max(1, int(limit)):]
        if len(tail) >= limit and all(not evt.get("ok") for evt in tail):
            blocked.add(source)
    return blocked


def _random_video_candidates() -> List[Dict[str, str]]:
    blocked_sources = _sources_with_consecutive_failures() | {name for name, state in source_health.items() if state.get("status") == "offline"}
    if not blocked_sources:
        return list(video_pool)
    candidates = [
        media for media in video_pool
        if str(media.get("source") or "") not in blocked_sources
    ]
    return candidates


def _source_clean_base_url(source: str) -> str:
    instance = alist_instances.get(source) or {}
    return str(instance.get("url") or "").rstrip('/').replace('/dav', '')


def _evict_media_by_backend_path(clean_base_url: str, path: str) -> int:
    global video_pool
    target_path = _normalize_media_path(path)
    removed = 0
    kept = []
    for media in video_pool:
        media_source = str(media.get("source") or "")
        media_path = _normalize_media_path(str(media.get("path") or "/"))
        media_base = _source_clean_base_url(media_source)
        same_backend = (not clean_base_url) or (media_base == clean_base_url)
        if same_backend and media_path == target_path:
            CATALOG_STORE.mark_explicit_delete(media_source, target_path)
            removed += 1
            continue
        kept.append(media)
    if removed:
        video_pool = kept
        _save_directory_checkpoint(video_pool)
        stream_counters["evicted_stale"] = int(stream_counters.get("evicted_stale", 0)) + removed
        print(f"Evicted media by backend+path: base={clean_base_url}, path={target_path}, removed={removed}")
    return removed


def _is_path_in_any_random_scope(path: str) -> bool:
    target_path = _normalize_media_path(path)
    for instance in alist_instances.values():
        conf = instance.get("conf", {})
        if not _source_random_enabled(conf):
            continue
        for selected in _selected_paths_from_conf(conf):
            if _path_in_scope(target_path, selected):
                return True
    return False


def _probe_hls_copy_compatible(*_args, **_kwargs) -> bool:
    """Compatibility shim for old callers; 3.0 never publishes copy HLS."""
    return False


async def _resolve_media_raw_url(source: str, path: str, evict_on_not_found: bool = True) -> str:
    result = await resolve_media_playback(source, path, evict_on_not_found=evict_on_not_found)
    _raise_for_resolve_result(result)
    return result.url


def _source_driver(source: str) -> str:
    instance = alist_instances.get(source) or {}
    conf = instance.get("conf", {})
    driver = conf.get("driver") or conf.get("type") or conf.get("driver_name")
    return _normalize_source_driver_value(driver)


def _is_link_generation_error(message: Optional[str]) -> bool:
    msg = str(message or "").lower()
    return (
        "failed link" in msg
        or "failed get link" in msg
        or "redirect failed" in msg
    )


def _build_alist_proxy_url(clean_base_url: str, path: str) -> str:
    encoded = urllib.parse.quote(_normalize_media_path(path), safe="/")
    return f"{clean_base_url.rstrip('/')}/d{encoded}"


def _sanitize_proxy_headers(headers: Dict[str, str]) -> Dict[str, str]:
    return {
        str(key): str(value)
        for key, value in (headers or {}).items()
        if value is not None and str(key).lower() != "content-type"
    }


def _path_hash(path: str) -> str:
    return hashlib.sha256(_normalize_media_path(path).encode("utf-8")).hexdigest()[:12]


def _resolve_failure_result(
    source: str,
    path: str,
    *,
    status: str,
    error_type: str,
    message: str = "",
    driver: str = "",
) -> PlaybackResolveResult:
    _record_stream_result(
        False,
        source,
        error_type,
        driver=driver or _source_driver(source),
        message=message,
        path=path,
    )
    return PlaybackResolveResult(
        status=status,
        source=source,
        path=_normalize_media_path(path),
        error_type=error_type,
        message=message,
    )


def _raise_for_resolve_result(result: PlaybackResolveResult) -> None:
    if result.status == "ok":
        return

    status_map = {
        "source_not_found": 404,
        "not_found": 404,
        "auth_failed": 400,
        "http_client_not_ready": 503,
        "upstream_unavailable": 502,
    }
    message = result.message or result.error_type or "stream resolve failed"
    detail = {
        "error_type": result.error_type or result.status,
        "message": message,
        "source": result.source,
        "path_hash": _path_hash(result.path),
    }
    raise HTTPException(
        status_code=status_map.get(result.status, 502),
        detail=detail,
        headers={"X-Tikplayer-Error-Type": detail["error_type"]},
    )


MEDIA_FORWARD_HEADERS = ["content-type", "content-length", "content-range", "accept-ranges", "etag", "last-modified", "cache-control"]


def _forward_media_headers(headers: httpx.Headers) -> Dict[str, str]:
    forward = {}
    for key in MEDIA_FORWARD_HEADERS:
        value = headers.get(key)
        if value:
            forward[key] = value
    return forward


async def _wait_for_initial_reload_if_needed(source: str, timeout_seconds: float = 180.0) -> bool:
    if source in alist_instances:
        return True
    if initial_reload_complete_event.is_set():
        return source in alist_instances
    try:
        await asyncio.wait_for(initial_reload_complete_event.wait(), timeout=max(0.1, timeout_seconds))
    except asyncio.TimeoutError:
        return False
    return source in alist_instances


async def resolve_media_playback(
    source: str,
    path: str,
    evict_on_not_found: bool = True,
) -> PlaybackResolveResult:
    probe_path = _normalize_media_path(path)
    await _wait_for_initial_reload_if_needed(source)
    driver = _source_driver(source)
    if source not in alist_instances:
        return _resolve_failure_result(
            source,
            probe_path,
            status="source_not_found",
            error_type="source_not_found",
            message="Source not found",
            driver=driver,
        )

    if shared_http_client is None:
        return _resolve_failure_result(
            source,
            probe_path,
            status="http_client_not_ready",
            error_type="upstream_unavailable",
            message="HTTP client not initialized",
            driver=driver,
        )

    instance = alist_instances[source]
    conf = instance.get('conf', {})
    username = str(conf.get('username') or "")
    password = str(conf.get('password') or "")

    if driver == "webdav":
        resolved_url, err, auth_mode = await WebDavHelper.resolve_media(
            shared_http_client,
            instance['url'],
            username,
            password,
            probe_path,
        )
        if auth_mode:
            conf["webdav_auth_mode"] = auth_mode
        if err:
            if _is_object_not_found_error(err):
                if evict_on_not_found:
                    _evict_media_from_pool(source, probe_path)
                return _resolve_failure_result(
                    source,
                    probe_path,
                    status="not_found",
                    error_type="not_found",
                    message="object not found",
                    driver=driver,
                )
            return _resolve_failure_result(
                source,
                probe_path,
                status="auth_failed" if "auth" in err.lower() else "upstream_unavailable",
                error_type="auth_failed" if "auth" in err.lower() else "upstream_unavailable",
                message=err,
                driver=driver,
            )
        _record_stream_result(True, source, driver=driver, path=probe_path)
        return PlaybackResolveResult(
            status="ok",
            url=resolved_url or WebDavHelper.build_url(instance['url'], probe_path),
            mode="webdav_proxy",
            source=source,
            path=probe_path,
            headers={"User-Agent": WebDavHelper.USER_AGENT},
            auth=WebDavHelper.get_auth(username, password, auth_mode),
        )

    clean_url = instance['url'].rstrip('/').replace('/dav', '')

    last_err = ""
    # 并发下 OpenList 偶发瞬时失败，做短重试；对象确实不存在则立刻淘汰池中脏条目
    for attempt in range(3):
        token = instance.get('token') or ""
        details, err = await AlistHelper.get_file_details_with_error(shared_http_client, clean_url, token, probe_path)
        if err and _is_refreshable_token_error(err):
            token, login_err = await get_source_token(shared_http_client, clean_url, username, password, force_refresh=True)
            if not token:
                return _resolve_failure_result(
                    source,
                    probe_path,
                    status="auth_failed",
                    error_type="auth_failed",
                    message=login_err or "Login failed",
                    driver=driver,
                )
            instance['token'] = token
            details, err = await AlistHelper.get_file_details_with_error(shared_http_client, clean_url, token, probe_path)

        if err:
            last_err = err
            if _is_object_not_found_error(err):
                # 并发高峰下个别后端会瞬时报 not found，先短重试再判定
                if attempt < 2:
                    await asyncio.sleep(0.08 * (2 ** attempt))
                    continue
                if evict_on_not_found:
                    _evict_media_from_pool(source, probe_path)
                return _resolve_failure_result(
                    source,
                    probe_path,
                    status="not_found",
                    error_type="not_found",
                    message="object not found",
                    driver=driver,
                )
            if _is_link_generation_error(err):
                proxy_url = _build_alist_proxy_url(clean_url, probe_path)
                _record_stream_result(
                    True,
                    source,
                    "link_generation_failed",
                    driver=driver,
                    message=err,
                    path=probe_path,
                )
                return PlaybackResolveResult(
                    status="ok",
                    url=proxy_url,
                    mode="alist_proxy",
                    source=source,
                    path=probe_path,
                    error_type="link_generation_failed",
                    message=err,
                    headers=_sanitize_proxy_headers(AlistHelper.get_headers(token)),
                )
            if attempt < 2:
                await asyncio.sleep(0.08 * (2 ** attempt))
                continue
            return _resolve_failure_result(
                source,
                probe_path,
                status="upstream_unavailable",
                error_type="upstream_unavailable",
                message=err,
                driver=driver,
            )

        if details and details.get('raw_url'):
            _record_stream_result(True, source, driver=driver, path=probe_path)
            return PlaybackResolveResult(
                status="ok",
                url=str(details.get('raw_url')),
                mode="raw_url",
                source=source,
                path=probe_path,
            )

        last_err = "File unavailable"
        if attempt < 2:
            await asyncio.sleep(0.08 * (2 ** attempt))
            continue
        return _resolve_failure_result(
            source,
            probe_path,
            status="not_found",
            error_type="not_found",
            message="File unavailable",
            driver=driver,
        )

    return _resolve_failure_result(
        source,
        probe_path,
        status="upstream_unavailable",
        error_type="upstream_unavailable",
        message=last_err or "stream resolve failed",
        driver=driver,
    )


def _normalize_media_path(path: str) -> str:
    if not isinstance(path, str):
        return "/"
    clean = "/" + path.strip().lstrip("/")
    clean = re.sub(r"/+", "/", clean)
    return clean or "/"


def _join_media_path(dir_path: str, file_name: str) -> str:
    base = _normalize_media_path(dir_path)
    if base == "/":
        return _normalize_media_path(file_name)
    return _normalize_media_path(f"{base.rstrip('/')}/{str(file_name).lstrip('/')}")


def _is_object_not_found_error(message: Optional[str]) -> bool:
    if not message:
        return False
    msg = message.lower()
    if "object not found" in msg:
        return True
    if "file not found" in msg:
        return True
    if "failed to get obj" in msg and ": 404" in msg:
        return True
    if "failed get objs" in msg and ": 404" in msg:
        return True
    if "not found" in msg and "token" not in msg:
        return True
    return "status: 404" in msg


def _action_response(operation: str, status: str, message: str, **kwargs):
    body = {
        "operation": operation,
        "status": status,
        "message": message,
    }
    body.update(kwargs)
    return body


def _raise_if_readonly_source(source_name: str, operation: str, path: str = "") -> None:
    # Direct WebDAV supports safe single-resource deletion. Other mutations
    # remain disabled because their semantics differ across WebDAV servers.
    if _source_driver(source_name) != "webdav" or operation == "delete":
        return
    raise HTTPException(
        status_code=400,
        detail=_action_response(
            operation,
            "failed",
            "WebDAV 源当前为只读模式",
            failed_reason="unsupported_operation",
            path=path,
        ),
    )


async def _operation_file_details(instance, path, client=None):
    """Read type without relying on a download link or treating errors as files."""
    client = client or shared_http_client
    if client is None:
        return None, 'http_client_not_ready'
    conf = instance.get('conf', {})
    path = safe_path(path)
    parent, name = os.path.split(path.rstrip('/'))
    if _normalize_source_driver_value(conf.get('driver')) == 'webdav':
        items, error, _ = await WebDavHelper.list_files_with_error(client, instance['url'],
            conf.get('username', ''), conf.get('password', ''), parent or '/')
    else:
        details, error = await AlistHelper.get_file_details_with_error(client, instance['url'], instance.get('token', ''), path)
        if not error and details and isinstance(details.get('is_dir'), bool):
            return details, None
        if error and not _is_link_generation_error(error):
            return None, error
        items, error = await AlistHelper.list_files_with_error(client, instance['url'], instance.get('token', ''), parent or '/', refresh=True)
    if error is not None:
        return None, error or 'listing_failed'
    matches = [item for item in items if item.get('name') == name]
    if not matches:
        return None, 'object not found'
    if len(matches) != 1 or not isinstance(matches[0].get('is_dir'), bool):
        return None, 'origin_type_unverified'
    return matches[0], None


async def _probe_media_exists(instance: dict, path: str) -> tuple[Optional[bool], Optional[str]]:
    if shared_http_client is None:
        return None, "HTTP client not initialized"

    clean_url = instance['url'].rstrip('/').replace('/dav', '')
    conf = instance.get('conf', {})
    username = str(conf.get('username') or "")
    password = str(conf.get('password') or "")
    token = str(instance.get('token') or "")
    query_path = _normalize_media_path(path)

    if _normalize_source_driver_value(conf.get("driver")) == "webdav":
        _, err, auth_mode = await WebDavHelper.resolve_media(
            shared_http_client,
            instance['url'],
            username,
            password,
            query_path,
        )
        if auth_mode:
            conf["webdav_auth_mode"] = auth_mode
        if not err:
            return True, None
        if _is_object_not_found_error(err):
            return False, None
        return None, err

    details, err = await AlistHelper.get_file_details_with_error(shared_http_client, clean_url, token, query_path)
    if err and _is_refreshable_token_error(err):
        new_token, login_err = await get_source_token(
            shared_http_client, clean_url, username, password, force_refresh=True
        )
        if not new_token:
            return None, login_err or "Login failed"
        token = new_token
        instance['token'] = token
        details, err = await AlistHelper.get_file_details_with_error(shared_http_client, clean_url, token, query_path)

    if err:
        if _is_link_generation_error(err):
            details, metadata_error = await _operation_file_details(instance, query_path)
            if _is_object_not_found_error(metadata_error):
                return False, None
            return (bool(details), None) if metadata_error is None else (None, metadata_error)
        if _is_object_not_found_error(err):
            return False, None
        return None, err
    return bool(details), None


async def _verify_delete_committed(instance: dict, file_path: str) -> tuple[bool, str, dict]:
    target = _normalize_media_path(file_path)
    # OpenList/后端存储状态可能有短暂延迟，做短轮询避免“假成功”
    delays = (0.0, 0.5, 1.0, 2.0, 4.0, 8.0)
    last_err = ""
    last_exists = None
    for delay in delays:
        if delay > 0:
            await asyncio.sleep(delay)
        exists, err = await _probe_media_exists(instance, target)
        if err:
            last_err = err
            continue
        last_exists = exists
        if exists is False:
            return True, "", {"target_exists": exists, "last_error": "", "wait_profile": list(delays)}
    if last_err:
        return False, f"删除后复核失败: {last_err}", {"target_exists": last_exists, "last_error": last_err, "wait_profile": list(delays)}
    return False, f"删除后复核失败: 文件仍存在 {target}", {"target_exists": last_exists, "last_error": "", "wait_profile": list(delays)}


async def _verify_move_committed(instance: dict, src_path: str, dst_path: str) -> tuple[bool, str, dict]:
    src = _normalize_media_path(src_path)
    dst = _normalize_media_path(dst_path)
    delays = (0.0, 0.5, 1.0, 2.0, 4.0, 8.0)
    last_err = ""
    last_src_exists: Optional[bool] = None
    last_dst_exists: Optional[bool] = None

    for delay in delays:
        if delay > 0:
            await asyncio.sleep(delay)
        src_exists, src_err = await _probe_media_exists(instance, src)
        dst_exists, dst_err = await _probe_media_exists(instance, dst)
        if src_err or dst_err:
            last_err = "; ".join([x for x in [src_err, dst_err] if x])
            continue
        last_src_exists = src_exists
        last_dst_exists = dst_exists
        if src_exists is False and dst_exists is True:
            return True, "", {"src_exists": src_exists, "dst_exists": dst_exists, "last_error": "", "wait_profile": list(delays)}

    if last_err:
        return False, f"移动后复核失败: {last_err}", {"src_exists": last_src_exists, "dst_exists": last_dst_exists, "last_error": last_err, "wait_profile": list(delays)}
    return False, (
        f"移动后复核超时(源是否存在={last_src_exists}, 目标是否存在={last_dst_exists})，"
        "可能仍在后台任务执行中，请稍后刷新确认"
    ), {"src_exists": last_src_exists, "dst_exists": last_dst_exists, "last_error": "", "wait_profile": list(delays)}


@app.api_route("/v1/stream", methods=["GET", "HEAD"])
async def stream_video(request: Request, source: str, path: str):
    resolved = await resolve_media_playback(source, path, evict_on_not_found=(request.method != "HEAD"))
    _raise_for_resolve_result(resolved)

    if shared_http_client is None:
        raise HTTPException(status_code=503, detail="HTTP client not initialized")

    proxy_headers = dict(resolved.headers or {})
    proxy_headers["Accept-Encoding"] = "identity"
    range_header = request.headers.get("range")
    if range_header:
        proxy_headers["Range"] = range_header

    method = request.method.upper()

    try:
        if method == "HEAD":
            upstream = await shared_http_client.request(
                "HEAD",
                resolved.url,
                headers=proxy_headers,
                auth=resolved.auth,
                follow_redirects=True,
                timeout=30.0,
            )
            if range_header and (upstream.status_code != 206 or not upstream.headers.get("content-range")):
                await upstream.aclose()
                probe_cm = shared_http_client.stream(
                    "GET",
                    resolved.url,
                    headers=proxy_headers,
                    auth=resolved.auth,
                    follow_redirects=True,
                )
                probe = await probe_cm.__aenter__()
                forward = _forward_media_headers(probe.headers)
                status_code = probe.status_code
                await probe_cm.__aexit__(None, None, None)
                return Response(status_code=status_code, headers=forward)

            forward = _forward_media_headers(upstream.headers)
            await upstream.aclose()
            return Response(status_code=upstream.status_code, headers=forward)

        stream_cm = shared_http_client.stream(
            "GET",
            resolved.url,
            headers=proxy_headers,
            auth=resolved.auth,
            follow_redirects=True,
        )
        upstream = await stream_cm.__aenter__()

        forward = _forward_media_headers(upstream.headers)

        async def release():
            await stream_cm.__aexit__(None, None, None)

        async def iter_upstream():
            # Preserve the original byte ranges even when a source ignores identity.
            async for chunk in upstream.aiter_raw():
                yield chunk

        if upstream.headers.get("content-encoding"):
            forward["content-encoding"] = upstream.headers["content-encoding"]
        return OwnedStream(iter_upstream(), release, status_code=upstream.status_code, headers=forward)
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="upstream stream proxy error")

@app.api_route("/v1/transcode", methods=["GET", "HEAD"])
async def transcode_video(request: Request, source: str, path: str, budget_ms: int = 20000):
    started = time.monotonic()
    resolved = await resolve_media_playback(source, path)
    _raise_for_resolve_result(resolved)
    if request.method.upper() == "HEAD":
        return Response(headers={
            "content-type": "video/mp4",
            "cache-control": "no-store",
        })
    input_url = resolved.url
    input_headers = resolved.headers
    if _source_driver(source) == "webdav":
        encoded_source = urllib.parse.quote(source)
        encoded_path = urllib.parse.quote(path)
        input_url = f"http://127.0.0.1:8000/v1/stream?source={encoded_source}&path={encoded_path}"
        input_headers = None
    global mp4_active
    if mp4_active >= 3 or mp4_active + _hls_active_session_count() >= MAX_ENCODERS:
        raise HTTPException(status_code=503, detail="转码队列已满，请稍后重试")
    mp4_active += 1
    budget = min(20, budget_ms/1000) - (time.monotonic()-started)
    stream = ffmpeg_transcode_generator(input_url, input_headers, budget)
    async def release():
        global mp4_active
        mp4_active -= 1
        await _notify_hls_capacity_waiters()
    startup = asyncio.create_task(anext(stream))
    try:
        while not startup.done():
            if await request.is_disconnected():
                raise ConnectionAbortedError()
            await asyncio.wait({startup}, timeout=.2)
        first = startup.result()
    except BaseException as exc:
        with anyio.CancelScope(shield=True):
            startup.cancel()
            await asyncio.gather(startup, return_exceptions=True)
            try:
                await stream.aclose()
            finally:
                await release()
        if isinstance(exc, ConnectionAbortedError):
            return Response(status_code=499)
        if isinstance(exc, (TimeoutError, RuntimeError, OSError, StopAsyncIteration)):
            raise HTTPException(status_code=503 if isinstance(exc, TimeoutError) else 502,
                                detail="transcode unavailable") from exc
        raise

    async def chunks():
        yield first
        async for chunk in stream:
            yield chunk

    async def close_stream():
        try:
            await stream.aclose()
        finally:
            await release()
    return OwnedStream(chunks(), close_stream, media_type="video/mp4", headers={"Cache-Control":"no-store"})


@app.api_route("/v1/hls/playlist", methods=["GET", "HEAD"])
async def hls_playlist(request: Request, source: str, path: str, variant: str = "default", budget_ms: int = 20000):
    if variant not in {"default", "compat"}:
        raise HTTPException(status_code=400, detail={
            "error_type": "invalid_hls_variant",
            "message": "Unsupported HLS variant",
        })
    if request.method.upper() == "HEAD":
        resolved = await resolve_media_playback(source, path, evict_on_not_found=False)
        _raise_for_resolve_result(resolved)
        return Response(headers={
            "content-type": "application/vnd.apple.mpegurl",
            "cache-control": "no-store",
        })

    try:
        session_id = await shared_start(source, path, variant, request, max(.1,min(20,budget_ms/1000)))
    except ConnectionAbortedError:
        return Response(status_code=499)
    except TimeoutError:
        raise HTTPException(status_code=503, detail={"error_type":"startup_timeout"})
    except HlsCapacityError as e:
        raise HTTPException(status_code=503, detail={
            "error_type": "transcode_busy",
            "message": str(e),
        })
    except HlsStorageError as e:
        raise HTTPException(status_code=507, detail={
            "error_type": "hls_storage_full",
            "message": str(e),
        })
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail={
            "error_type": "hls_generation_failed",
            "message": str(e),
        })

    playlist_path = _hls_playlist_path(session_id)
    if not os.path.exists(playlist_path):
        raise HTTPException(status_code=503, detail="hls playlist not ready")
    # Snapshot the atomically replaced playlist, including its actual length.
    try:
        with open(playlist_path, "rb") as playlist:
            return Response(playlist.read(), media_type="application/vnd.apple.mpegurl",
                            headers={"Cache-Control": "no-cache"})
    except FileNotFoundError:
        raise HTTPException(status_code=503, detail="hls playlist not ready")


@app.get("/v1/hls/segment/{session}/{name}")
async def hls_segment(session: str, name: str):
    if not _is_safe_hls_session_id(session) or not _is_safe_hls_segment_name(name):
        raise HTTPException(status_code=400, detail="invalid hls segment")
    info = hls_sessions.get(session)
    if info:
        info["last_access"] = time.time()
        info["consumer_seen"] = True
    segment_path = _hls_segment_path(session, name)
    if not os.path.exists(segment_path):
        raise HTTPException(status_code=404, detail="hls segment not found")
    return FileResponse(
        segment_path,
        media_type="video/mp2t",
        headers={"Cache-Control": "public, max-age=60"},
    )

@app.get("/v1/download")
async def download_video(source: str, path: str):
    resolved = await resolve_media_playback(source, path)
    _raise_for_resolve_result(resolved)
    async def iterfile():
        if shared_http_client is None:
            raise HTTPException(status_code=503, detail="HTTP client not initialized")
        async with shared_http_client.stream("GET", resolved.url, headers=resolved.headers or {}, auth=resolved.auth, follow_redirects=True) as r:
            async for chunk in r.aiter_bytes():
                yield chunk
    file_name = os.path.basename(path)
    return StreamingResponse(iterfile(), headers={"Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(file_name)}"}, media_type="application/octet-stream")

# --- File System Operations (Move, Delete, Rename, Mkdir) ---

@app.post("/v1/delete_video")
async def delete_video(payload: dict):
    return await submit_media_operation({'kind': 'delete', 'operationId': payload.get('operationId'),
        'configRevision': payload.get('configRevision'),
        'origin': payload.get('origin') or {'sourceKey': payload.get('source'), 'path': payload.get('path')}})


async def _execute_delete_video(payload: dict):
    source_name = payload.get("source")
    file_path = payload.get("path")
    if not isinstance(file_path, str) or not file_path:
        raise HTTPException(status_code=400)
    if source_name not in alist_instances:
        raise HTTPException(status_code=404, detail=_action_response("delete", "failed", "源不存在", failed_reason="source_not_found", path=file_path))
    _raise_if_readonly_source(source_name, "delete", file_path)
    instance = alist_instances[source_name]
    conf = instance.get('conf', {})
    driver = _source_driver(source_name)
    token = str(instance.get('token') or '')

    pre_exists, pre_err = await _probe_media_exists(instance, file_path)
    if pre_err:
        raise HTTPException(status_code=502, detail=pre_err)
    if pre_exists is False:
        raise HTTPException(status_code=404, detail=_action_response("delete", "failed", "源文件不存在", failed_reason="source_file_missing", path=file_path))

    # 带重试的删除（处理 SMB 共享锁 STATUS_SHARING_VIOLATION）
    max_retries = 3
    for attempt in range(max_retries):
        if driver == "webdav":
            success, msg = await WebDavHelper.delete_file(
                shared_http_client,
                instance['url'],
                str(conf.get('username') or ''),
                str(conf.get('password') or ''),
                file_path,
            )
        else:
            success, msg = await AlistHelper.delete_file(instance['url'], token, file_path)
        if success:
            break
        # token 过期 → 刷新后重试
        if driver != "webdav" and 'token' in msg.lower():
            new_token, _ = await get_source_token(
                shared_http_client, instance['url'].rstrip('/').replace('/dav', ''),
                str(conf.get('username') or ''), str(conf.get('password') or ''), force_refresh=True)
            if new_token:
                token = new_token
                instance['token'] = token
                continue
        # SMB 共享锁 → 等待后重试（文件句柄可能还未释放）
        if 'sharing' in msg.lower() or 'share access' in msg.lower() or 'incompatible' in msg.lower():
            if attempt < max_retries - 1:
                await asyncio.sleep(1 * (2 ** attempt))  # 指数退避: 1s, 2s, 4s
                continue
        break

    if success:
        verified, verify_msg, verify_state = await _verify_delete_committed(instance, file_path)
        evicted = 0
        if verified:
            evicted = _evict_media_by_backend_path(instance['url'].rstrip('/').replace('/dav', ''), file_path)
            return _action_response(
                "delete",
                "confirmed",
                "删除成功",
                path=file_path,
                evicted=evicted,
                verify_state=verify_state,
            )
        print(f"[delete][pending] path={file_path} verify_state={verify_state}")
        return _action_response(
            "delete",
            "pending",
            "已提交删除，稍后刷新确认",
            path=file_path,
            detail=verify_msg,
            evicted=evicted,
            verify_state=verify_state,
        )
    raise HTTPException(status_code=500, detail=_action_response("delete", "failed", "删除失败", failed_reason="upstream_delete_failed", path=file_path, detail=msg))

@app.post("/v1/move_video")
async def move_video(payload: dict):
    # Compatibility route shares validation and idempotency with the new API.
    # A legacy request has no destination source and cannot safely be inferred.
    enriched = {**payload, 'kind': 'move'}
    if not enriched.get('origin') and payload.get('source'):
        enriched['origin'] = {'sourceKey': payload['source'], 'path': payload.get('src_path')}
    request, sources, revision = _operation_request(enriched)
    prepared = _prepare_operation(request, sources, revision)
    if not prepared['allowed']:
        _api_error(409, prepared['reasonCode'], prepared['message'])
    return await submit_media_operation(enriched)

@app.post("/v1/fs/rename")
async def rename_file(payload: RenameModel):
    try:
        safe_path(payload.path)
    except PolicyError as exc:
        _api_error(400, exc.code, str(exc))
    if not payload.new_name or payload.new_name in {'.', '..'} or any(char in payload.new_name for char in ('/', '\\', '\x00')):
        _api_error(400, 'invalid_name', '新名称不能包含目录分隔符或父目录跳转')
    if payload.source not in alist_instances:
        raise HTTPException(status_code=404, detail=_action_response("rename", "failed", "源不存在", failed_reason="source_not_found", src_path=payload.path))
    _raise_if_readonly_source(payload.source, "rename", payload.path)
    instance = alist_instances[payload.source]
    base_url = instance['url'].rstrip('/').replace('/dav', '')
    url = f"{base_url}/api/fs/rename"
    body = {"name": payload.new_name, "path": payload.path, "overwrite": False}
    try:
        client = shared_http_client or httpx.AsyncClient()
        destination = _join_media_path(os.path.dirname(payload.path) or '/', payload.new_name)
        if destination == _normalize_media_path(payload.path):
            return _action_response('rename', 'confirmed', '名称未变化', src_path=payload.path, dst_path=destination)
        existing, error = await AlistHelper.get_file_details_with_error(client, base_url, instance['token'], destination)
        if existing is not None:
            _api_error(409, 'target_exists', '同名目标已存在，禁止覆盖')
        if error and not _is_object_not_found_error(error):
            _api_error(502, 'target_unavailable', '无法确认目标不存在，未提交重命名')
        resp = await client.post(url, headers=AlistHelper.get_headers(instance['token']), json=body, timeout=15.0)
        data = resp.json()
        if data.get('code') != 200:
            raise HTTPException(status_code=500, detail=_action_response("rename", "failed", "重命名失败", failed_reason="upstream_rename_failed", src_path=payload.path, detail=data.get('message')))

        src_path = _normalize_media_path(payload.path)
        parent_dir = os.path.dirname(src_path) or "/"
        dst_path = _join_media_path(parent_dir, payload.new_name)
        verified, verify_msg, verify_state = await _verify_move_committed(instance, src_path, dst_path)
        if verified:
            return _action_response(
                "rename",
                "confirmed",
                "重命名成功",
                src_path=src_path,
                dst_path=dst_path,
                verify_state=verify_state,
            )
        print(f"[rename][pending] src={src_path} dst={dst_path} verify_state={verify_state}")
        return _action_response(
            "rename",
            "pending",
            "已提交重命名，稍后刷新确认",
            src_path=src_path,
            dst_path=dst_path,
            detail=verify_msg,
            verify_state=verify_state,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=_action_response("rename", "failed", "重命名异常", failed_reason="rename_exception", src_path=payload.path, detail=str(e)))

@app.post("/v1/fs/mkdir")
async def make_directory(payload: MkdirModel):
    if payload.source not in alist_instances:
        raise HTTPException(status_code=404)
    _raise_if_readonly_source(payload.source, "mkdir", payload.path)
    instance = alist_instances[payload.source]
    conf = instance.get('conf', {})
    base_url = instance['url'].rstrip('/').replace('/dav', '')
    url = f"{base_url}/api/fs/mkdir"
    body = {"path": payload.path}
    try:
        client = shared_http_client or httpx.AsyncClient()
        token = instance['token']
        data = {}
        for attempt in range(2):
            resp = await client.post(url, headers=AlistHelper.get_headers(token), json=body, timeout=15.0)
            data = resp.json()
            message = str(data.get('message') or '').lower()
            token_invalid = resp.status_code in {401, 403} or any(
                marker in message for marker in ('token', 'unauthorized', 'invalidated')
            )
            if data.get('code') == 200 or not token_invalid or attempt == 1:
                break
            refreshed, refresh_err = await get_source_token(
                client,
                base_url,
                str(conf.get('username') or ''),
                str(conf.get('password') or ''),
                force_refresh=True,
            )
            if not refreshed:
                raise HTTPException(status_code=502, detail=refresh_err or 'OpenList token refresh failed')
            token = refreshed
            instance['token'] = token
        if data.get('code') == 200:
            parent_path = os.path.dirname(_normalize_media_path(payload.path)) or "/"
            with suppress(Exception):
                await AlistHelper.list_files_with_error(client, base_url, token, parent_path, refresh=True)
            return {"status": "success"}

        # OpenList's fs/mkdir currently fails for WebDAV-backed mounts while
        # the underlying WebDAV server supports MKCOL. Resolve the mount
        # mapping from OpenList and retry against that backend directly.
        if _source_driver(payload.source) == "openlist":
            try:
                storage_resp = await client.get(
                    f"{base_url}/api/admin/storage/list",
                    headers=AlistHelper.get_headers(token),
                    timeout=15.0,
                )
                storage_data = storage_resp.json()
                storages = ((storage_data.get("data") or {}).get("content") or [])
                requested_path = _normalize_media_path(payload.path)
                mount = next(
                    (
                        item for item in storages
                        if isinstance(item, dict)
                        and str(item.get("driver") or "").lower() == "webdav"
                        and requested_path == str(item.get("mount_path") or "")
                        or (
                            isinstance(item, dict)
                            and str(item.get("driver") or "").lower() == "webdav"
                            and requested_path.startswith(str(item.get("mount_path") or "").rstrip("/") + "/")
                        )
                    ),
                    None,
                )
                if mount:
                    addition = json.loads(str(mount.get("addition") or "{}"))
                    mount_path = _normalize_media_path(str(mount.get("mount_path") or "/"))
                    suffix = requested_path[len(mount_path):].lstrip("/")
                    root_folder = _normalize_media_path(str(addition.get("root_folder_path") or "/"))
                    direct_path = _join_media_path(root_folder, suffix)
                    direct_url = WebDavHelper.build_url(str(addition.get("address") or ""), direct_path)
                    dav_resp, _ = await WebDavHelper.request(
                        client,
                        "MKCOL",
                        direct_url,
                        str(addition.get("username") or ""),
                        str(addition.get("password") or ""),
                        timeout=15.0,
                    )
                    if dav_resp.status_code in {200, 201, 204}:
                        parent_path = os.path.dirname(requested_path) or "/"
                        with suppress(Exception):
                            await AlistHelper.list_files_with_error(client, base_url, token, parent_path, refresh=True)
                        return {"status": "success", "backend": "webdav"}
            except Exception as exc:
                print(f"[mkdir] WebDAV fallback failed: {exc}")
        raise HTTPException(status_code=500, detail=data.get('message'))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/v1/browse")
async def browse_directory(source: str, path: str, unfiltered: bool = False, refresh: bool = False):
    if source not in alist_instances: raise HTTPException(status_code=404, detail="Source not found")
    instance = alist_instances[source]
    conf = instance.get('conf', {})
    username = str(conf.get('username') or "")
    password = str(conf.get('password') or "")
    driver = _source_driver(source)
    async with httpx.AsyncClient() as client:
        if driver == "webdav":
            files, err, auth_mode = await WebDavHelper.list_files_with_error(client, instance['url'], username, password, path)
            if auth_mode:
                conf["webdav_auth_mode"] = auth_mode
        else:
            clean_url = instance['url'].rstrip('/').replace('/dav', '')
            files, err = await AlistHelper.list_files_with_error(client, clean_url, instance['token'], path, refresh=refresh)
            if err and _is_refreshable_token_error(err):
                token, login_err = await get_source_token(client, clean_url, username, password, force_refresh=True)
                if token:
                    instance['token'] = token
                    files, err = await AlistHelper.list_files_with_error(client, clean_url, token, path, refresh=refresh)
                elif login_err:
                    raise HTTPException(status_code=400, detail=login_err)
    if err:
        raise HTTPException(status_code=502, detail=err)
    # 获取该源的 selected_paths，用于过滤浏览结果
    norm_selected = _selected_paths_from_conf(conf)

    def is_path_allowed(item_path: str, is_dir: bool) -> bool:
        """检查路径是否在 selected_paths 范围内（或是其祖先目录）"""
        np = item_path.rstrip('/') or '/'
        for sp in norm_selected:
            # 文件/目录在选定路径内部
            if _path_in_scope(np, sp):
                return True
            # 目录是选定路径的祖先（允许导航到选定路径）
            if is_dir and sp.startswith(np + '/'):
                return True
        return False

    result = []
    for item in files:
        is_dir = item['is_dir']
        ext = os.path.splitext(item['name'])[1].lower()
        if not (is_dir or ext in MEDIA_EXTENSIONS):
            continue
        item_path = os.path.join(path, item['name']).replace('\\', '/')
        if not unfiltered and not is_path_allowed(item_path, is_dir):
            continue
        result.append({
            "name": item['name'],
            "path": item_path,
            "is_dir": is_dir,
            "thumb": item.get('thumb', ''),
            "size": item.get('size', 0),
            "type": "folder" if is_dir else ("image" if ext in {'.jpg', '.jpeg', '.png', '.gif', '.webp'} else "video")
        })
    return result
