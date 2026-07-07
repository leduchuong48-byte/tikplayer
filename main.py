import os
import json
import random
import re
import time
import base64
import hashlib
import shutil
import httpx
import asyncio
import urllib.parse
import subprocess
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from collections import deque
from typing import List, Dict, Optional, Any
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, HTMLResponse, StreamingResponse, FileResponse, Response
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


class SourceAuthModel(BaseModel):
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
    icon: str = "📁"
    source: str = ""
    enabled: bool = True
    sort_order: int = 100
    note: str = ""
    last_used_at: Optional[str] = ""


class FolderTargetDeleteModel(BaseModel):
    source: str
    path: str

class PlaybackDebugEventModel(BaseModel):
    attempt_id: int
    phase: str
    mode: str = ""
    source: str = ""
    raw_path: str = ""
    detail: str = ""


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


# --- 全局变量 ---
DATA_DIR = "data"
CONFIG_FILE = os.path.join(DATA_DIR, "sources.json")
FOLDER_CONFIG_FILE = os.path.join(DATA_DIR, "folders.json")
TOKEN_STORE_FILE = os.path.join(DATA_DIR, "tokens.json")
TOKEN_KEY_FILE = os.path.join(DATA_DIR, "token.key")
alist_instances: Dict[str, dict] = {}
video_pool: List[Dict[str, str]] = []
scan_lock = asyncio.Lock()
transcode_semaphore = asyncio.Semaphore(3)  # 最多3个并发转码
token_cache: Dict[str, Dict[str, object]] = {}
persisted_tokens: Dict[str, Dict[str, object]] = {}
token_cipher: Optional[Fernet] = None
shared_http_client: Optional[httpx.AsyncClient] = None
stale_prune_task: Optional[asyncio.Task] = None
reload_state_lock = asyncio.Lock()
reload_worker_task: Optional[asyncio.Task] = None
hls_session_lock = asyncio.Lock()
hls_sessions: Dict[str, Dict[str, Any]] = {}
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
NATIVE_FORMATS = ('.mp4', '.webm', '.mov')
APP_NAME = "Tikplayer"
APP_VERSION = "2.6"

load_dotenv()

HLS_ROOT_DIR = os.getenv("TIKPLAYER_HLS_DIR", "/tmp/tikplayer-hls")
HLS_SESSION_TTL_SECONDS = max(300, int(os.getenv("TIKPLAYER_HLS_TTL_SECONDS", "21600")))
HLS_READY_TIMEOUT_SECONDS = max(5, int(os.getenv("TIKPLAYER_HLS_READY_TIMEOUT_SECONDS", "20")))
TOKEN_TTL_FALLBACK_SECONDS = max(300, int(os.getenv("ALIST_TOKEN_TTL_SECONDS", "21600")))
TOKEN_REFRESH_BUFFER_SECONDS = max(60, int(os.getenv("ALIST_TOKEN_REFRESH_BUFFER_SECONDS", "600")))
TOKEN_REFRESH_RETRY_SECONDS = max(30, int(os.getenv("ALIST_TOKEN_REFRESH_RETRY_SECONDS", "120")))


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
        payload = {"path": path, "password": "", "page": 1, "per_page": 0, "refresh": bool(refresh)}
        try:
            resp = await client.post(url, headers=AlistHelper.get_headers(token), json=payload, timeout=30.0)
            if resp.status_code == 200:
                data = resp.json()
                if data.get('code') == 200:
                    return data['data']['content'] or [], None
                return [], data.get('message') or 'fs/list failed'
            return [], f"HTTP {resp.status_code}"
        except Exception as e:
            print(f"Error: {e}")
            return [], str(e)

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
        request_path = urllib.parse.unquote(urllib.parse.urlparse(request_url).path).rstrip("/") or "/"
        items: List[dict] = []
        for response in root.findall(f".//{WebDavHelper.DAV_NS}response"):
            href_el = response.find(f"{WebDavHelper.DAV_NS}href")
            href_text = href_el.text if href_el is not None else ""
            href_path = urllib.parse.unquote(urllib.parse.urlparse(href_text or "").path).rstrip("/") or "/"
            if href_path == request_path:
                continue

            prop = None
            for propstat in response.findall(f"{WebDavHelper.DAV_NS}propstat"):
                status_text = propstat.findtext(f"{WebDavHelper.DAV_NS}status") or ""
                if " 200 " in status_text or status_text.startswith("HTTP/1.1 200"):
                    prop = propstat.find(f"{WebDavHelper.DAV_NS}prop")
                    break
            if prop is None:
                prop = response.find(f".//{WebDavHelper.DAV_NS}prop")
            if prop is None:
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
            return [], str(e), ""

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
            if resp.status_code in {200, 204, 206}:
                return url, None, auth_mode
            if resp.status_code == 404:
                return None, "object not found", auth_mode
            if resp.status_code in {401, 403}:
                return None, "WebDAV auth failed", auth_mode
            return None, f"HTTP {resp.status_code}", auth_mode
        except Exception as e:
            return None, str(e), ""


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
    common_output = ["-f", "mp4", "-movflags", "frag_keyframe+empty_moov", "pipe:1"]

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
        ] + common_audio + common_output

    if backend == "vaapi":
        return ["ffmpeg", "-vaapi_device", "/dev/dri/renderD128"] + header_args + ["-i", input_url] + [
            "-vf", "format=nv12,hwupload",
            "-c:v", "h264_vaapi",
            "-b:v", "2500k",
            "-maxrate", "3000k",
            "-bufsize", "6000k",
        ] + common_audio + common_output

    # CPU fallback
    return common_input + [
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-tune", "zerolatency",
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

def ffmpeg_transcode_generator(input_url: str, headers: Optional[Dict[str, str]] = None):
    backends = get_effective_transcode_backends()
    last_error = ""

    for backend in backends:
        cmd = _build_ffmpeg_cmd(input_url, backend, headers=headers)
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=10**7)
        try:
            first_chunk = process.stdout.read(32768) if process.stdout else b""
            if first_chunk:
                print(f"✅ Transcode backend in use: {backend}")
                yield first_chunk
                while True:
                    chunk = process.stdout.read(32768) if process.stdout else b""
                    if not chunk:
                        break
                    yield chunk
                return

            if process.poll() is None:
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    retry_chunk = process.stdout.read(32768) if process.stdout else b""
                    if retry_chunk:
                        print(f"✅ Transcode backend in use: {backend}")
                        yield retry_chunk
                        while True:
                            chunk = process.stdout.read(32768) if process.stdout else b""
                            if not chunk:
                                break
                            yield chunk
                        return

            # 读 stderr 时加超时保护，防止阻塞
            err = b""
            if process.stderr:
                import selectors
                sel = selectors.DefaultSelector()
                sel.register(process.stderr, selectors.EVENT_READ)
                ready = sel.select(timeout=3)
                if ready:
                    err = process.stderr.read()
                sel.close()
            last_error = err.decode("utf-8", errors="ignore")[:500]
            print(f"⚠️ Transcode backend failed: {backend} | {last_error}")
        finally:
            _cleanup_process(process)

    raise RuntimeError(f"All transcode backends failed. Last error: {last_error or 'unknown error'}")


def _is_safe_hls_session_id(session_id: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{8,80}", str(session_id or "")))


def _is_safe_hls_segment_name(name: str) -> bool:
    return bool(re.fullmatch(r"seg_\d{5}\.ts", str(name or "")))


def _hls_session_id(source: str, path: str, meta: Optional[Dict[str, str]] = None) -> str:
    payload = {
        "source": source,
        "path": _normalize_media_path(path),
        "etag": str((meta or {}).get("etag") or ""),
        "last_modified": str((meta or {}).get("last-modified") or ""),
        "size": str((meta or {}).get("content-length") or ""),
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


def _probe_hls_copy_compatible(input_url: str, headers: Optional[Dict[str, str]] = None) -> bool:
    cmd = [
        "ffprobe",
        "-v", "error",
        "-rw_timeout", "15000000",
    ] + _ffmpeg_header_args(headers) + [
        "-show_entries", "stream=codec_type,codec_name",
        "-of", "json",
        input_url,
    ]
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=25)
        if p.returncode != 0:
            return False
        data = json.loads((p.stdout or b"{}").decode("utf-8", errors="ignore") or "{}")
        streams = data.get("streams") or []
        video = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
        if not video or str(video.get("codec_name") or "").lower() != "h264":
            return False
        return not audio_streams or str(audio_streams[0].get("codec_name") or "").lower() == "aac"
    except Exception:
        return False


def _common_hls_output_args(session_id: str) -> List[str]:
    session_dir = _hls_session_dir(session_id)
    return [
        "-f", "hls",
        "-hls_time", "6",
        "-hls_list_size", "0",
        "-hls_flags", "independent_segments",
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

    if backend == "copy":
        return ["ffmpeg"] + reconnect + header_args + ["-i", input_url, "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-bsf:v", "h264_mp4toannexb"] + hls_output

    common_audio = ["-c:a", "aac", "-b:a", "128k", "-ac", "2"]
    if backend == "qsv":
        return [
            "ffmpeg",
            "-init_hw_device", "vaapi=va:/dev/dri/renderD128",
            "-init_hw_device", "qsv=qs@va",
            "-filter_hw_device", "qs",
        ] + reconnect + header_args + [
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
        ] + common_audio + hls_output

    if backend == "vaapi":
        return ["ffmpeg", "-vaapi_device", "/dev/dri/renderD128"] + reconnect + header_args + [
            "-i", input_url,
            "-vf", "format=nv12,hwupload",
            "-c:v", "h264_vaapi",
            "-b:v", "2500k",
            "-maxrate", "3000k",
            "-bufsize", "6000k",
        ] + common_audio + hls_output

    return ["ffmpeg"] + reconnect + header_args + [
        "-i", input_url,
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-tune", "zerolatency",
        "-b:v", "2500k",
        "-maxrate", "3000k",
        "-bufsize", "6000k",
        "-g", "60",
    ] + common_audio + hls_output


def _process_alive(process: Optional[subprocess.Popen]) -> bool:
    return bool(process and process.poll() is None)


def _prune_hls_sessions(now: Optional[float] = None) -> None:
    now = now or time.time()
    for session_id, info in list(hls_sessions.items()):
        last_access = float(info.get("last_access") or 0)
        if now - last_access < HLS_SESSION_TTL_SECONDS:
            continue
        process = info.get("process")
        if _process_alive(process):
            _cleanup_process(process)
        hls_sessions.pop(session_id, None)
        shutil.rmtree(_hls_session_dir(session_id), ignore_errors=True)


def _start_hls_process(
    session_id: str,
    input_url: str,
    headers: Optional[Dict[str, str]],
    prefer_copy: bool,
) -> tuple[subprocess.Popen, str]:
    session_dir = _hls_session_dir(session_id)
    os.makedirs(session_dir, exist_ok=True)
    playlist_path = _hls_playlist_path(session_id)
    backends = (["copy"] if prefer_copy else []) + get_effective_transcode_backends()
    last_error = ""

    for backend in backends:
        for filename in os.listdir(session_dir):
            if filename == "hls.log" or filename.endswith(".tmp"):
                continue
            target = os.path.join(session_dir, filename)
            if os.path.isfile(target):
                os.unlink(target)
        cmd = _build_hls_ffmpeg_cmd(input_url, session_id, backend, headers=headers)
        log_path = os.path.join(session_dir, "hls.log")
        log_file = open(log_path, "ab", buffering=0)
        process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=log_file)
        setattr(process, "_tikplayer_log_file", log_file)
        deadline = time.time() + HLS_READY_TIMEOUT_SECONDS
        while time.time() < deadline:
            if _playlist_ready(playlist_path):
                print(f"✅ HLS backend in use: {backend} session={session_id}")
                return process, backend
            if process.poll() is not None:
                break
            time.sleep(0.25)
        last_error = f"{backend} failed to produce playlist"
        _cleanup_process(process)
        try:
            log_file.close()
        except Exception:
            pass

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
            if key.lower() in {"content-length", "etag", "last-modified"}
        }
    except Exception:
        return {}


async def _ensure_hls_session(source: str, path: str) -> str:
    resolved = await resolve_media_playback(source, path, evict_on_not_found=False)
    _raise_for_resolve_result(resolved)
    meta = await _head_resolved_media(resolved)
    session_id = _hls_session_id(source, path, meta)
    input_url, input_headers = _hls_input_for_source(source, path, resolved)

    async with hls_session_lock:
        _prune_hls_sessions()
        current = hls_sessions.get(session_id)
        if current:
            current["last_access"] = time.time()
            if _playlist_ready(_hls_playlist_path(session_id)) and (
                _process_alive(current.get("process")) or os.path.exists(_hls_playlist_path(session_id))
            ):
                return session_id
            process = current.get("process")
            if _process_alive(process):
                _cleanup_process(process)

        prefer_copy = await asyncio.to_thread(_probe_hls_copy_compatible, input_url, input_headers)
        process, backend = await asyncio.to_thread(
            _start_hls_process,
            session_id,
            input_url,
            input_headers,
            prefer_copy,
        )
        hls_sessions[session_id] = {
            "source": source,
            "path": _normalize_media_path(path),
            "process": process,
            "backend": backend,
            "created_at": time.time(),
            "last_access": time.time(),
        }
        return session_id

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
        print(f"Error: {e}")
        return []

def save_config(sources: List[dict]):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(sources, f, indent=2, ensure_ascii=False)



def _normalize_folder_item(raw: dict) -> dict:
    name = str(raw.get("name") or "").strip()
    path = _normalize_media_path(str(raw.get("path") or "/"))
    ftype = str(raw.get("type") or "direct").strip().lower()
    if ftype not in {"direct", "group"}:
        ftype = "direct"
    icon = str(raw.get("icon") or ("📂" if ftype == "group" else "📁"))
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
    _migrate_legacy_configs()
    if not os.path.exists(FOLDER_CONFIG_FILE):
        return []
    try:
        with open(FOLDER_CONFIG_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, list):
            data = []
        normalized = [_normalize_folder_item(item if isinstance(item, dict) else {}) for item in data]
        # rewrite if missing ids/fields migrated
        _save_folders_config(normalized)
        return normalized
    except Exception as e:
        print(f"Error: {e}")
        return []


def _save_folders_config(folders: List[dict]) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(FOLDER_CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(folders, f, indent=2, ensure_ascii=False)

async def deep_scan_alist(client: httpx.AsyncClient, base_url: str, token: str, root_path: str, source_name: str) -> List[dict]:
    results = []
    if not root_path: root_path = "/"
    queue = [root_path]
    clean_base_url = base_url.rstrip('/').replace('/dav', '')
    
    while queue:
        current_path = queue.pop(0)
        files = await AlistHelper.list_files(client, clean_base_url, token, current_path)
        for item in files:
            full_path = os.path.join(current_path, item['name']).replace('\\', '/')
            if item['is_dir']:
                queue.append(full_path)
            else:
                ext = os.path.splitext(item['name'])[1].lower()
                if ext in MEDIA_EXTENSIONS:
                    is_img = ext in {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp'}
                    results.append({
                        "source": source_name, "path": full_path, 
                        "thumb": item.get('thumb', ''), "type": "image" if is_img else "video"
                    })
    return results


async def deep_scan_webdav(client: httpx.AsyncClient, base_url: str, username: str, password: str, root_path: str, source_name: str) -> List[dict]:
    results = []
    queue = [root_path or "/"]
    seen_dirs = set()

    while queue:
        current_path = _normalize_media_path(queue.pop(0))
        if current_path in seen_dirs:
            continue
        seen_dirs.add(current_path)
        files, err, _ = await WebDavHelper.list_files_with_error(client, base_url, username, password, current_path)
        if err:
            print(f"WebDAV scan failed for source '{source_name}' path '{current_path}': {err}")
            continue
        for item in files:
            full_path = os.path.join(current_path, item.get('name', '')).replace('\\', '/')
            if item.get('is_dir'):
                queue.append(full_path)
            else:
                ext = os.path.splitext(item.get('name', ''))[1].lower()
                if ext in MEDIA_EXTENSIONS:
                    is_img = ext in {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp'}
                    results.append({
                        "source": source_name,
                        "path": full_path,
                        "thumb": "",
                        "type": "image" if is_img else "video"
                    })
    return results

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


async def _run_reload_once() -> None:
    global alist_instances, video_pool
    async with scan_lock:
        sources = load_config()
        planned_paths = sum(len(_selected_paths_from_conf(src)) for src in sources if _source_random_enabled(src))
        total_units = max(2, 1 + len(sources) + planned_paths + 1)
        completed_units = 0
        sources_done = 0
        paths_done = 0

        await _reload_set_progress(
            stage="preparing",
            detail=f"准备扫描 {len(sources)} 个源",
            total_units=total_units,
            completed_units=completed_units,
            sources_total=len(sources),
            sources_done=sources_done,
            paths_total=planned_paths,
            paths_done=paths_done,
            current_source="",
            current_path="",
        )

        new_instances = {}
        new_video_pool = []
        async with httpx.AsyncClient() as client:
            for src in sources:
                name = src['name']
                url = src['url']
                driver = _normalize_source_driver_value(src.get('driver') or src.get('type') or src.get('driver_name'))
                username = src.get('username') or ""
                password = src.get('password') or ""
                selected_paths = _selected_paths_from_conf(src)
                random_enabled = _source_random_enabled(src)

                token = ""
                login_err = None
                auth_mode = ""
                if driver == "webdav":
                    ok, login_err, auth_mode = await WebDavHelper.test_auth(
                        client, url, username, password, selected_paths[0] if selected_paths else "/"
                    )
                    if ok:
                        token = "webdav"
                else:
                    token, login_err = await get_source_token(client, url, username, password, verify_cached=True)
                sources_done += 1
                completed_units += 1
                await _reload_set_progress(
                    stage="login",
                    detail=f"{name} 登录{'成功' if token else '失败'}",
                    completed_units=completed_units,
                    sources_done=sources_done,
                    paths_done=paths_done,
                    current_source=name,
                    current_path="",
                )

                if token:
                    normalized_conf = dict(src)
                    normalized_conf["driver"] = driver
                    normalized_conf["selected_paths"] = selected_paths
                    normalized_conf["random_enabled"] = random_enabled
                    if auth_mode:
                        normalized_conf["webdav_auth_mode"] = auth_mode
                    new_instances[name] = {"token": token, "url": url, "conf": normalized_conf}
                    if not random_enabled:
                        await _reload_set_progress(
                            stage="skipped",
                            detail=f"{name} 已禁用随机，跳过扫描",
                            completed_units=completed_units,
                            sources_done=sources_done,
                            paths_done=paths_done,
                            current_source=name,
                            current_path="",
                        )
                        continue
                    source_count = 0
                    print(f"📂 扫描源 '{name}' 的选定路径: {selected_paths}")
                    for root in selected_paths:
                        await _reload_set_progress(
                            stage="scanning",
                            detail=f"{name} 扫描 {root}",
                            completed_units=completed_units,
                            sources_done=sources_done,
                            paths_done=paths_done,
                            current_source=name,
                            current_path=root,
                        )
                        try:
                            if driver == "webdav":
                                videos = await deep_scan_webdav(client, url, username, password, root, name)
                            else:
                                videos = await deep_scan_alist(client, url, token, root, name)
                        except Exception as e:
                            print(f"Reload scan failed for source '{name}' path '{root}': {e}")
                            videos = []
                        new_video_pool.extend(videos)
                        source_count += len(videos)
                        paths_done += 1
                        completed_units += 1
                        await _reload_set_progress(
                            stage="scanning",
                            detail=f"{name} 完成 {root} (+{len(videos)})",
                            completed_units=completed_units,
                            sources_done=sources_done,
                            paths_done=paths_done,
                            current_source=name,
                            current_path=root,
                        )
                    print(f"   └─ 源 '{name}' 共扫描到 {source_count} 个媒体文件")
                else:
                    if login_err:
                        print(f"Reload login failed for source '{name}': {login_err}")
                    skipped_paths = len(selected_paths) if random_enabled else 0
                    paths_done += skipped_paths
                    completed_units += skipped_paths
                    await _reload_set_progress(
                        stage="skipped",
                        detail=f"{name} 登录失败，跳过 {skipped_paths} 路径",
                        completed_units=completed_units,
                        sources_done=sources_done,
                        paths_done=paths_done,
                            current_source=name,
                            current_path="",
                        )

        # 同一后端路径仅保留一条，避免多源重叠导致重复随机
        deduped_pool: List[Dict[str, str]] = []
        seen_keys = set()
        for media in new_video_pool:
            src_name = str(media.get("source") or "")
            media_path = _normalize_media_path(str(media.get("path") or "/"))
            src_instance = new_instances.get(src_name, {})
            src_conf = src_instance.get("conf", {})
            clean_base = str(src_instance.get("url", "")).rstrip('/')
            if _normalize_source_driver_value(src_conf.get("driver")) != "webdav":
                clean_base = clean_base.replace('/dav', '')
            key = f"{clean_base}|{media_path}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            if media.get("path") != media_path:
                media = dict(media)
                media["path"] = media_path
            deduped_pool.append(media)
        if len(deduped_pool) != len(new_video_pool):
            print(f"🔁 去重随机池: {len(new_video_pool)} -> {len(deduped_pool)}")
        new_video_pool = deduped_pool

        await _reload_set_progress(
            stage="finalizing",
            detail=f"应用刷新结果，媒体总数 {len(new_video_pool)}",
            completed_units=max(completed_units, total_units - 1),
            sources_done=sources_done,
            paths_done=paths_done,
            current_source="",
            current_path="",
        )

        alist_instances = new_instances
        if new_video_pool:
            random.shuffle(new_video_pool)
            video_pool = new_video_pool
        elif not sources:
            video_pool = []
        else:
            video_pool = []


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
        try:
            await _run_reload_once()
        except Exception as e:
            err = str(e)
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
                reload_state["last_result"] = "success"
                reload_state["progress_stage"] = "completed"
                reload_state["progress_detail"] = "完成"
                reload_state["total_completed"] = int(reload_state.get("total_completed", 0)) + 1


async def request_reload(reason: str = "manual", dedupe: bool = False) -> dict:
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


async def _prune_stale_media_once(sample_size: int = 120) -> dict:
    if shared_http_client is None:
        return {"sample_size": int(sample_size), "checked": 0, "removed": 0, "skipped": 0, "note": "http client not ready"}
    if scan_lock.locked():
        return {"sample_size": int(sample_size), "checked": 0, "removed": 0, "skipped": 0, "note": "scan in progress"}
    if not video_pool:
        return {"sample_size": int(sample_size), "checked": 0, "removed": 0, "skipped": 0, "note": "empty pool"}

    sample_size = max(10, min(int(sample_size), 1000))
    snapshot = list(video_pool)
    candidates = random.sample(snapshot, min(sample_size, len(snapshot)))
    checked = 0
    removed = 0
    skipped = 0

    for media in candidates:
        source = str(media.get("source") or "")
        path = str(media.get("path") or "")
        if not source or not path or source not in alist_instances:
            skipped += 1
            continue
        checked += 1
        exists, err = await _probe_media_exists(alist_instances[source], path)
        if err:
            continue
        if exists is False:
            _evict_media_from_pool(source, _normalize_media_path(path))
            removed += 1

    stream_counters["last_prune"] = {
        "ts": int(time.time()),
        "sample_size": sample_size,
        "checked": checked,
        "removed": removed,
        "skipped": skipped,
    }
    return {"sample_size": sample_size, "checked": checked, "removed": removed, "skipped": skipped}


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
    global shared_http_client, stale_prune_task, reload_worker_task
    os.makedirs("image", exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(HLS_ROOT_DIR, exist_ok=True)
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
    await request_reload(reason="startup", dedupe=True)
    stale_prune_task = asyncio.create_task(periodic_stale_prune_loop())
    yield
    if stale_prune_task is not None:
        stale_prune_task.cancel()
        with suppress(asyncio.CancelledError):
            await stale_prune_task
        stale_prune_task = None
    if reload_worker_task is not None and not reload_worker_task.done():
        reload_worker_task.cancel()
        with suppress(asyncio.CancelledError):
            await reload_worker_task
        reload_worker_task = None
    for session_id, info in list(hls_sessions.items()):
        process = info.get("process")
        if _process_alive(process):
            _cleanup_process(process)
        hls_sessions.pop(session_id, None)
        shutil.rmtree(_hls_session_dir(session_id), ignore_errors=True)
    if shared_http_client is not None:
        await shared_http_client.aclose()
        shared_http_client = None

app = FastAPI(lifespan=lifespan)
os.makedirs("image", exist_ok=True)
app.mount("/image", StaticFiles(directory="image"), name="image")
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")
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
async def read_index():
    if os.path.exists("index.html"):
        with open("index.html", "r", encoding="utf-8") as f:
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
async def get_sources(): return load_config()

@app.post("/v1/sources")
async def add_source(source: SourceModel):
    current = load_config()
    # 检查是否存在，存在则更新，不存在则添加
    existing = next((i for i, s in enumerate(current) if s['name'] == source.name), None)
    if existing is not None:
        current[existing] = source.dict()
    else:
        current.append(source.dict())
    save_config(current)
    asyncio.create_task(request_reload(reason="source_saved", dedupe=True))
    return {"status": "success", "message": "已保存并自动刷新"}


@app.post("/v1/source/test-login")
async def test_source_login(payload: SourceAuthModel):
    async with httpx.AsyncClient() as client:
        if _normalize_source_driver_value(payload.driver) == "webdav":
            ok, login_err, _ = await WebDavHelper.test_auth(client, payload.url, payload.username, payload.password)
            if not ok:
                raise HTTPException(status_code=400, detail=login_err or "WebDAV login failed")
        else:
            token, login_err = await get_source_token(client, payload.url, payload.username, payload.password, force_refresh=True)
            if not token:
                raise HTTPException(status_code=400, detail=login_err or "Login failed")
    return {"status": "success"}


@app.post("/v1/source/dirs")
async def browse_source_dirs(payload: SourceDirsModel):
    username = payload.username or ""
    password = payload.password or ""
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
        "is_refreshing": bool(snap.get("is_refreshing", False)),
        "reload_queue_size": int(snap.get("queue_size", 0)),
        "reload_progress_percent": float(snap.get("progress_percent", 0.0)),
        "reload_progress_stage": str(snap.get("progress_stage", "idle")),
        "sources_count": len(alist_instances),
        "video_pool_size": len(video_pool),
        "stream_events_cached": len(stream_events),
    })
    return payload


def _canary_path_for_source(source: str) -> str:
    instance = alist_instances.get(source) or {}
    conf = instance.get("conf", {})
    explicit = str(conf.get("playback_canary_path") or conf.get("canary_path") or "").strip()
    if explicit:
        return _normalize_media_path(explicit)

    for media in video_pool:
        if str(media.get("source") or "") == source and str(media.get("path") or ""):
            return _normalize_media_path(str(media.get("path")))

    root_path = str(conf.get("root_path") or "").strip()
    if root_path:
        return _normalize_media_path(root_path)
    return "/"


@app.get("/v1/playback/canary")
async def playback_canary():
    results = []
    if shared_http_client is None:
        return {
            "ok": False,
            "error_type": "upstream_unavailable",
            "message": "HTTP client not initialized",
            "sources": [],
        }

    for source in sorted(alist_instances.keys()):
        path = _canary_path_for_source(source)
        resolved = await resolve_media_playback(source, path, evict_on_not_found=False)
        item = {
            "source": source,
            "driver": _source_driver(source),
            "path_hash": _path_hash(path),
            "resolve_status": resolved.status,
            "mode": resolved.mode,
            "error_type": resolved.error_type,
            "message": resolved.message[:240],
            "probe_status": None,
            "range_ok": False,
        }

        if resolved.status == "ok":
            headers = dict(resolved.headers or {})
            headers["Range"] = "bytes=0-0"
            try:
                resp = await shared_http_client.get(
                    resolved.url,
                    headers=headers,
                    follow_redirects=True,
                    timeout=12.0,
                )
                item["probe_status"] = resp.status_code
                item["range_ok"] = resp.status_code in (200, 206)
            except httpx.HTTPError as e:
                item["error_type"] = "upstream_unavailable"
                item["message"] = str(e)[:240]

        results.append(item)

    return {
        "ok": bool(results) and all(bool(item.get("range_ok")) for item in results),
        "sources": results,
    }


@app.post("/v1/stream/prune_stale")
async def prune_stale_stream_entries(sample_size: int = 120):
    result = await _prune_stale_media_once(sample_size)
    return {"status": "success", **result, "video_pool_size": len(video_pool)}


@app.delete("/v1/sources/{name}")
async def remove_source(name: str):
    current = load_config()
    current = [s for s in current if s['name'] != name]
    save_config(current)
    asyncio.create_task(request_reload(reason="source_deleted", dedupe=True))
    return {"status": "success", "message": "已删除并自动刷新"}

# --- Folder Config API ---
@app.get("/v1/folders")
async def get_folders():
    return _load_folders_config()


@app.post("/v1/folders")
async def save_folders(folders: List[dict]):
    try:
        normalized = [_normalize_folder_item(item if isinstance(item, dict) else {}) for item in folders]
        _save_folders_config(normalized)
        return {"status": "success", "count": len(normalized)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/v1/folders/item")
async def create_folder_item(payload: FolderConfigModel):
    folders = _load_folders_config()
    item = _normalize_folder_item(payload.dict())
    folders.append(item)
    _save_folders_config(folders)
    return {"status": "success", "item": item}


@app.put("/v1/folders/{folder_id}")
async def update_folder_item(folder_id: str, payload: FolderConfigModel):
    folders = _load_folders_config()
    idx = next((i for i, f in enumerate(folders) if f.get("id") == folder_id), -1)
    if idx < 0:
        raise HTTPException(status_code=404, detail="folder config not found")
    body = payload.dict()
    body["id"] = folder_id
    folders[idx] = _normalize_folder_item(body)
    _save_folders_config(folders)
    return {"status": "success", "item": folders[idx]}


@app.delete("/v1/folders/{folder_id}")
async def delete_folder_item(folder_id: str):
    folders = _load_folders_config()
    new_folders = [f for f in folders if f.get("id") != folder_id]
    if len(new_folders) == len(folders):
        raise HTTPException(status_code=404, detail="folder config not found")
    _save_folders_config(new_folders)
    return {"status": "success", "message": "配置已删除"}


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

@app.post("/v1/playback-debug")
async def playback_debug(payload: PlaybackDebugEventModel):
    print(
        f"📱 PlaybackDebug attempt={payload.attempt_id} phase={payload.phase} "
        f"mode={payload.mode} source={payload.source} path={payload.raw_path} detail={payload.detail}"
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

@app.get("/v1/get_video")
async def get_random_video(request: Request):
    candidates = _random_video_candidates()
    if not candidates:
        asyncio.create_task(request_reload(reason="empty_pool", dedupe=True))
        raise HTTPException(status_code=503, detail="Initializing")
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
    lower_path = media['path'].lower()
    is_native = lower_path.endswith(NATIVE_FORMATS)
    # Mobile-risky formats: often unstable as direct play in mobile browsers.
    mobile_risky = lower_path.endswith((".ts", ".flv", ".wmv", ".m2ts"))
    return {
        "url": stream_url, "transcode_url": transcode_url, "hls_url": hls_url, "download_url": download_url,
        "source": media['source'], "raw_path": media['path'], "img_url": media.get('thumb') or "/image/no_preview.png",
        "type": media.get('type', 'video'), "recommend_transcode": not is_native,
        "mobile_risky": mobile_risky,
        "name": os.path.basename(media['path'])
    }


def _evict_media_from_pool(source: str, path: str) -> None:
    global video_pool
    before = len(video_pool)
    video_pool = [v for v in video_pool if not (v.get('source') == source and v.get('path') == path)]
    after = len(video_pool)
    if after != before:
        stream_counters["evicted_stale"] = int(stream_counters.get("evicted_stale", 0)) + (before - after)
        print(f"Evicted stale media from pool: source={source}, path={path}")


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
    blocked_sources = _sources_with_consecutive_failures()
    if not blocked_sources:
        return list(video_pool)
    candidates = [
        media for media in video_pool
        if str(media.get("source") or "") not in blocked_sources
    ]
    return candidates or list(video_pool)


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
            removed += 1
            continue
        kept.append(media)
    if removed:
        video_pool = kept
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
    raise HTTPException(status_code=status_map.get(result.status, 502), detail=detail)


MEDIA_FORWARD_HEADERS = ["content-type", "content-length", "content-range", "accept-ranges", "etag", "last-modified", "cache-control"]


def _forward_media_headers(headers: httpx.Headers) -> Dict[str, str]:
    forward = {}
    for key in MEDIA_FORWARD_HEADERS:
        value = headers.get(key)
        if value:
            forward[key] = value
    return forward


async def resolve_media_playback(
    source: str,
    path: str,
    evict_on_not_found: bool = True,
) -> PlaybackResolveResult:
    probe_path = _normalize_media_path(path)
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
    if _source_driver(source_name) != "webdav":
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

        async def iter_upstream():
            try:
                async for chunk in upstream.aiter_bytes():
                    yield chunk
            finally:
                await stream_cm.__aexit__(None, None, None)

        return StreamingResponse(iter_upstream(), status_code=upstream.status_code, headers=forward)
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"upstream stream proxy error: {e}")

@app.api_route("/v1/transcode", methods=["GET", "HEAD"])
async def transcode_video(request: Request, source: str, path: str):
    resolved = await resolve_media_playback(source, path)
    _raise_for_resolve_result(resolved)
    if request.method.upper() == "HEAD":
        return Response(headers={
            "content-type": "video/mp4",
            "cache-control": "no-store",
        })
    acquired = transcode_semaphore._value > 0  # 检查是否有空位
    if not acquired and transcode_semaphore._value <= 0:
        raise HTTPException(status_code=503, detail="转码队列已满，请稍后重试")
    await transcode_semaphore.acquire()
    input_url = resolved.url
    input_headers = resolved.headers
    if _source_driver(source) == "webdav":
        encoded_source = urllib.parse.quote(source)
        encoded_path = urllib.parse.quote(path)
        input_url = f"http://127.0.0.1:8000/v1/stream?source={encoded_source}&path={encoded_path}"
        input_headers = None
    def guarded_generator():
        try:
            yield from ffmpeg_transcode_generator(input_url, headers=input_headers)
        finally:
            transcode_semaphore.release()
    return StreamingResponse(guarded_generator(), media_type="video/mp4")


@app.api_route("/v1/hls/playlist", methods=["GET", "HEAD"])
async def hls_playlist(request: Request, source: str, path: str):
    if request.method.upper() == "HEAD":
        resolved = await resolve_media_playback(source, path, evict_on_not_found=False)
        _raise_for_resolve_result(resolved)
        return Response(headers={
            "content-type": "application/vnd.apple.mpegurl",
            "cache-control": "no-store",
        })

    try:
        session_id = await _ensure_hls_session(source, path)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=f"hls playlist generation failed: {e}")

    playlist_path = _hls_playlist_path(session_id)
    if not os.path.exists(playlist_path):
        raise HTTPException(status_code=503, detail="hls playlist not ready")
    return FileResponse(
        playlist_path,
        media_type="application/vnd.apple.mpegurl",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/v1/hls/segment/{session}/{name}")
async def hls_segment(session: str, name: str):
    if not _is_safe_hls_session_id(session) or not _is_safe_hls_segment_name(name):
        raise HTTPException(status_code=400, detail="invalid hls segment")
    info = hls_sessions.get(session)
    if info:
        info["last_access"] = time.time()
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
    source_name = payload.get("source")
    file_path = payload.get("path")
    if not isinstance(file_path, str) or not file_path:
        raise HTTPException(status_code=400)
    if source_name not in alist_instances:
        raise HTTPException(status_code=404, detail=_action_response("delete", "failed", "源不存在", failed_reason="source_not_found", path=src_path))
    _raise_if_readonly_source(source_name, "delete", file_path)
    instance = alist_instances[source_name]
    conf = instance.get('conf', {})
    token = instance['token']

    pre_exists, pre_err = await _probe_media_exists(instance, file_path)
    if pre_err:
        raise HTTPException(status_code=502, detail=pre_err)
    if pre_exists is False:
        raise HTTPException(status_code=404, detail=_action_response("delete", "failed", "源文件不存在", failed_reason="source_file_missing", path=file_path))

    # 带重试的删除（处理 SMB 共享锁 STATUS_SHARING_VIOLATION）
    max_retries = 3
    for attempt in range(max_retries):
        success, msg = await AlistHelper.delete_file(instance['url'], token, file_path)
        if success:
            break
        # token 过期 → 刷新后重试
        if 'token' in msg.lower():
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
        evicted = _evict_media_by_backend_path(instance['url'].rstrip('/').replace('/dav', ''), file_path)
        if verified:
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
    source_name, src_path, dst_dir = payload.get("source"), payload.get("src_path"), payload.get("dst_dir")
    if not all([source_name, src_path, dst_dir]): raise HTTPException(status_code=400)
    src_path = str(src_path)
    dst_dir = str(dst_dir)
    if source_name not in alist_instances:
        raise HTTPException(status_code=404, detail=_action_response("delete", "failed", "源不存在", failed_reason="source_not_found", path=src_path))
    _raise_if_readonly_source(source_name, "move", src_path)
    instance = alist_instances[source_name]
    conf = instance.get('conf', {})
    base_url = instance['url'].rstrip('/').replace('/dav', '')
    src_dir, file_name = os.path.split(src_path)
    api_url = f"{base_url}/api/fs/move"
    body = {"src_dir": src_dir or "/", "dst_dir": dst_dir, "names": [file_name]}

    src_exists, src_err = await _probe_media_exists(instance, src_path)
    if src_err:
        raise HTTPException(status_code=502, detail=_action_response("delete", "failed", "源探测失败", failed_reason="probe_failed", path=src_path, detail=src_err))
    if src_exists is False:
        raise HTTPException(status_code=404, detail=_action_response("move", "failed", "源文件不存在", failed_reason="source_file_missing", src_path=src_path, dst_dir=dst_dir))

    async def _do_move(token: str) -> dict:
        client = shared_http_client or httpx.AsyncClient()
        resp = await client.post(api_url, headers=AlistHelper.get_headers(token), json=body, timeout=15.0)
        return resp.json()

    # 带重试的移动（处理 token 过期和 SMB 共享锁）
    max_retries = 3
    last_msg = ''
    token = instance['token']
    for attempt in range(max_retries):
        try:
            data = await _do_move(token)
        except Exception as e:
            last_msg = str(e)
            break
        if data.get('code') == 200:
            dst_path = _join_media_path(dst_dir, file_name)
            verified, verify_msg, verify_state = await _verify_move_committed(instance, src_path, dst_path)
            evicted_old = _evict_media_by_backend_path(base_url, src_path)
            in_random_scope = _is_path_in_any_random_scope(dst_path)
            evicted_dst = 0
            if not in_random_scope:
                evicted_dst = _evict_media_by_backend_path(base_url, dst_path)
            if verified:
                return _action_response(
                    "move",
                    "confirmed",
                    "移动成功",
                    src_path=src_path,
                    dst_path=dst_path,
                    in_random_scope=in_random_scope,
                    evicted_old=evicted_old,
                    evicted_dst=evicted_dst,
                    verify_state=verify_state,
                )
            print(f"[move][pending] src={src_path} dst={dst_path} verify_state={verify_state}")
            return _action_response(
                "move",
                "pending",
                "已提交移动，稍后刷新确认",
                src_path=src_path,
                dst_path=dst_path,
                in_random_scope=in_random_scope,
                detail=verify_msg,
                evicted_old=evicted_old,
                evicted_dst=evicted_dst,
                verify_state=verify_state,
            )
        last_msg = str(data.get('message', ''))
        # token 过期 → 刷新后重试
        if 'token' in last_msg.lower():
            new_token, _ = await get_source_token(
                shared_http_client, base_url,
                str(conf.get('username') or ''), str(conf.get('password') or ''), force_refresh=True)
            if new_token:
                token = new_token
                instance['token'] = token
                continue
        # SMB 共享锁 → 指数退避重试
        if 'sharing' in last_msg.lower() or 'share access' in last_msg.lower() or 'incompatible' in last_msg.lower():
            if attempt < max_retries - 1:
                await asyncio.sleep(1 * (2 ** attempt))  # 指数退避: 1s, 2s, 4s
                continue
        break
    raise HTTPException(status_code=500, detail=_action_response("move", "failed", "移动失败", failed_reason="upstream_move_failed", src_path=src_path, dst_dir=dst_dir, detail=last_msg))

@app.post("/v1/fs/rename")
async def rename_file(payload: RenameModel):
    if payload.source not in alist_instances:
        raise HTTPException(status_code=404, detail=_action_response("rename", "failed", "源不存在", failed_reason="source_not_found", src_path=payload.path))
    _raise_if_readonly_source(payload.source, "rename", payload.path)
    instance = alist_instances[payload.source]
    base_url = instance['url'].rstrip('/').replace('/dav', '')
    url = f"{base_url}/api/fs/rename"
    body = {"name": payload.new_name, "path": payload.path}
    try:
        client = shared_http_client or httpx.AsyncClient()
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
    base_url = instance['url'].rstrip('/').replace('/dav', '')
    url = f"{base_url}/api/fs/mkdir"
    body = {"path": payload.path}
    try:
        client = shared_http_client or httpx.AsyncClient()
        resp = await client.post(url, headers=AlistHelper.get_headers(instance['token']), json=body, timeout=15.0)
        data = resp.json()
        if data.get('code') == 200:
            parent_path = os.path.dirname(_normalize_media_path(payload.path)) or "/"
            with suppress(Exception):
                await AlistHelper.list_files_with_error(client, base_url, instance['token'], parent_path, refresh=True)
            return {"status": "success"}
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
