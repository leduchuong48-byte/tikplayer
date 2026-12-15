"""Validate saved source/location identities before considering a mutation."""
import posixpath


MESSAGES = {
    "origin_required": "需要重新选择媒体来源和路径",
    "destination_required": "需要重新选择目标来源和目录，不能从当前播放来源推断",
    "source_not_found": "来源不存在，请重新选择来源",
    "invalid_path": "路径必须为绝对路径，且不能包含父目录跳转或反斜杠",
    "same_location": "起点与目标相同",
    "move_into_self": "不能移入自身或自身子目录",
    "webdav_move_unsupported": "此 WebDAV 连接暂不支持移动，请选择已验证的 OpenList 入口",
    "cross_source_unverified": "两个来源的权限、路径映射和存储身份尚未验证，本期不能跨来源移动",
    "storage_boundary_unverified": "尚未验证同一底层存储，不能仅凭同一 OpenList 来源执行移动",
    "no_replace_not_guaranteed": "上游未提供已验证的原子不覆盖语义，同名文件存在并发覆盖风险，移动暂不可用",
    "unsupported_kind": "此操作尚未接入持久任务接口",
    "configuration_changed": "来源配置已变化，请重新确认本次操作",
}


class PolicyError(ValueError):
    def __init__(self, code):
        super().__init__(MESSAGES.get(code, code))
        self.code = code


def safe_path(value):
    if (not isinstance(value, str) or not value.startswith("/") or "\x00" in value
            or "\\" in value or any(part in {".", ".."} for part in value.split("/"))):
        raise PolicyError("invalid_path")
    return "/" + posixpath.normpath("/" + value.lstrip("/")).lstrip("/")


def normalize_request(payload, revision, require_id=False):
    if not isinstance(payload, dict):
        raise PolicyError("origin_required")
    kind = payload.get("kind", "move")
    if kind not in {"move", "delete", "rename", "mkdir"}:
        raise PolicyError("unsupported_kind")
    raw_origin = payload.get("origin")
    if not isinstance(raw_origin, dict) or not isinstance(raw_origin.get("sourceKey"), str) or not raw_origin["sourceKey"]:
        raise PolicyError("origin_required")
    origin = {"sourceKey": raw_origin["sourceKey"], "path": safe_path(raw_origin.get("path"))}
    if origin['path'] == '/' and kind in {'move', 'delete', 'rename'}:
        raise PolicyError('invalid_path')
    destination = None
    if kind == "move":
        raw_destination = payload.get("destination")
        if not isinstance(raw_destination, dict) or not isinstance(raw_destination.get("sourceKey"), str) or not raw_destination["sourceKey"]:
            raise PolicyError("destination_required")
        destination = {"sourceKey": raw_destination["sourceKey"], "directory": safe_path(raw_destination.get("directory"))}
        path, directory = origin["path"], destination["directory"]
        if origin["sourceKey"] == destination["sourceKey"]:
            if posixpath.dirname(path) == directory or path == directory:
                raise PolicyError("same_location")
            if directory.startswith(path.rstrip("/") + "/"):
                raise PolicyError("move_into_self")
    result = {"kind": kind, "origin": origin, "destination": destination,
              "configRevision": str(payload.get("configRevision") or revision)}
    if require_id:
        result["operationId"] = payload.get("operationId")
    return result


def source_capabilities(source):
    webdav = str(source.get("driver", "openlist")).lower() in {"dav", "webdav"}
    return {"browse": True, "move": not webdav, "rename": not webdav,
            "delete": True, "mkdir": not webdav, "atomicNoReplace": False,
            "reasons": {"move": "webdav_move_unsupported" if webdav else "openlist_native_move",
                        "rename": "webdav_move_unsupported" if webdav else "legacy_conflict_checks_only"}}


def prepare_operation(request, sources, revision):
    by_name = {source["name"]: source for source in sources}
    origin = by_name.get(request["origin"]["sourceKey"])
    destination = by_name.get((request.get("destination") or {}).get("sourceKey"))
    code = ""
    if request["configRevision"] != revision:
        code = "configuration_changed"
    elif origin is None or (request["kind"] == "move" and destination is None):
        code = "source_not_found"
    elif request["kind"] == "move":
        if any(str(item.get("driver", "openlist")).lower() in {"webdav", "dav"} for item in (origin, destination)):
            code = "webdav_move_unsupported"
        elif origin["name"] != destination["name"]:
            code = "cross_source_unverified"
        else:
            # fs/move has no conditional no-replace contract. Do not promote a
            # stat-then-move check into an atomic overwrite guarantee.
            code = "no_replace_not_guaranteed"
    elif request["kind"] != "delete":
        code = "unsupported_kind"
    return {**request, "allowed": not code, "reasonCode": code,
            "message": MESSAGES.get(code, "可以提交"), "configRevision": revision,
            "capabilities": source_capabilities(origin) if origin else {}}
