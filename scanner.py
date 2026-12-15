"""Bounded, completeness-aware directory traversal, with injected protocol listing."""
from collections import deque
from dataclasses import dataclass, field
import fnmatch
import posixpath
import time


@dataclass
class ScanResult:
    entries: list = field(default_factory=list)
    complete: bool = True
    error_code: str = ""
    failed_paths: list = field(default_factory=list)


def normalize(path):
    return posixpath.normpath('/' + str(path or '/').lstrip('/'))


def is_temporary(name):
    return any(fnmatch.fnmatch(name.lower(), pattern) for pattern in (
        '.xmonitor-work', '.lowres-copy-*', '*.partial', '*.part', '*.tmp',
        '*.crdownload', '.uploading', '@eadir', '#recycle', '.recycle',
    ))


async def scan_tree(list_directory, root, source, extensions, *, max_directories=10000,
                    max_entries=200000, timeout=300):
    result = ScanResult()
    root = normalize(root)
    queue, seen = deque([root]), set()
    started = time.monotonic()
    inspected = 0
    while queue:
        path = queue.popleft()
        if path in seen:
            continue
        if len(seen) >= max_directories or time.monotonic() - started > timeout:
            result.complete, result.error_code = False, 'scan_limit'
            break
        seen.add(path)
        try:
            items, error = await list_directory(path)
        except Exception as exc:
            items, error = [], type(exc).__name__
        if error is not None:
            result.complete = False
            result.error_code = 'listing_failed'
            result.failed_paths.append(path)
            continue
        if not isinstance(items, list):
            result.complete, result.error_code = False, 'invalid_listing'
            result.failed_paths.append(path)
            continue
        for item in items:
            inspected += 1
            if inspected > max_entries:
                result.complete, result.error_code = False, 'scan_limit'
                return result
            name = item.get('name') if isinstance(item, dict) else None
            if not isinstance(name, str) or name in ('', '.', '..') or '/' in name or '\\' in name or not isinstance(item.get('is_dir'), bool):
                result.complete, result.error_code = False, 'invalid_entry'
                result.failed_paths.append(path)
                continue
            if is_temporary(name):
                continue
            full = normalize(posixpath.join(path, name))
            if full != root and not full.startswith(root.rstrip('/') + '/'):
                result.complete, result.error_code = False, 'out_of_scope'
                continue
            if item.get('is_dir'):
                queue.append(full)
            elif posixpath.splitext(name)[1].lower() in extensions:
                ext = posixpath.splitext(name)[1].lower()
                result.entries.append({'source': source, 'path': full,
                    'thumb': item.get('thumb', ''),
                    'type': 'image' if ext in {'.jpg','.jpeg','.png','.gif','.webp','.bmp'} else 'video'})
    return result
