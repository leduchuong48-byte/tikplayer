"""OpenList native move adapter. Intent is persisted before the sole submission.

Cross-mount OpenList moves may copy then remove. Confirmation requires fresh
listings and content evidence; uncertain submissions are never retried here.
"""
import hashlib
import json
import os
import posixpath
from urllib.parse import quote, urlsplit, urlunsplit

from guarded_move import MoveUnavailable, sampled_identity
from operation_policy import safe_path

ADAPTER = 'openlist-native-v1'


def connection_revision(sources):
    identities = [{k: s.get(k, 'openlist' if k == 'driver' else '')
                   for k in ('name', 'driver', 'url', 'username', 'password')}
                  for s in sorted(sources, key=lambda s: s['name'])]
    return hashlib.sha256(json.dumps(identities, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':')).encode()).hexdigest()


def canonical_url(value):
    p = urlsplit(value.rstrip('/').removesuffix('/dav'))
    if p.scheme not in {'http', 'https'} or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise MoveUnavailable('invalid_openlist_connection', 'OpenList 连接地址无效')
    port = p.port
    netloc = p.hostname.lower()
    if ':' in netloc:
        netloc = '[' + netloc + ']'
    if port and (p.scheme, port) not in {('http', 80), ('https', 443)}:
        netloc += ':' + str(port)
    return urlunsplit((p.scheme.lower(), netloc, p.path.rstrip('/'), '', ''))


def _same_instance(left, right, sources):
    if (canonical_url(left['url']) == canonical_url(right['url']) and
            (left.get('username'), left.get('password')) == (right.get('username'), right.get('password'))):
        return True
    path = os.getenv('TIKPLAYER_OPENLIST_INSTANCES', '/app/data/openlist_instances.json')
    try:
        if os.stat(path).st_mode & 0o077:
            return False
        with open(path, encoding='utf-8') as stream:
            data = json.load(stream)
        if data.get('schemaVersion') != 1:
            return False
        names = {left['name'], right['name']}
        by_name = {s['name']: s for s in sources}
        for item in data.get('instances', []):
            keys = item.get('sourceKeys', [])
            if names.issubset(keys) and item.get('instanceId') and all(k in by_name for k in keys):
                if item.get('connectionRevision') == connection_revision([by_name[k] for k in keys]):
                    return True
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return False


async def _api(client, ctx, path, body=None, method='POST'):
    response = await client.request(method, ctx['base'] + path,
        headers={'Authorization': ctx['token'], 'Cache-Control': 'no-cache'},
        json=body, follow_redirects=False, timeout=30)
    payload = response.json()
    if response.status_code != 200 or payload.get('code') != 200:
        code = 'openlist_task_not_found' if payload.get('code') == 404 and '/api/task/' in path else 'openlist_request_failed'
        raise MoveUnavailable(code, 'OpenList 无法确认请求结果，请稍后核验')
    return payload.get('data')


def validate_connections(record, sources):
    by_name = {s['name']: s for s in sources}
    try:
        start = by_name[record['origin']['sourceKey']]
        end = by_name[record['destination']['sourceKey']]
    except (KeyError, TypeError):
        raise MoveUnavailable('source_not_found', '来源不存在，请重新选择来源') from None
    if any(str(s.get('driver', 'openlist')).lower() in {'dav', 'webdav'} for s in (start, end)):
        raise MoveUnavailable('webdav_move_unsupported', '请使用 OpenList 入口转移')
    if not _same_instance(start, end, sources):
        raise MoveUnavailable('cross_instance_unverified', '两个来源尚未验证属于同一 OpenList 实例')
    origin = safe_path(record['origin']['path'])
    directory = safe_path(record['destination']['directory'])
    target = safe_path(posixpath.join(directory, posixpath.basename(origin)))
    if origin == target or directory == origin or directory.startswith(origin + '/'):
        raise MoveUnavailable('same_location', '起点与目标相同或目标位于自身目录内')
    return start, end


async def context(client, record, sources, instances):
    try:
        start, end = validate_connections(record, sources)
        contexts = []
        for source in (start, end):
            instance = (instances or {}).get(source['name'], {})
            token = instance.get('token', '') if instance.get('url') == source['url'] else ''
            ctx = {'base': canonical_url(source['url']), 'token': token}
            if not token:
                response = await client.post(ctx['base'] + '/api/auth/login', json={
                    'username': source.get('username', ''), 'password': source.get('password', '')},
                    follow_redirects=False, timeout=15)
                payload = response.json()
                if response.status_code != 200 or payload.get('code') != 200:
                    raise MoveUnavailable('openlist_auth_failed', 'OpenList 身份核验失败')
                ctx['token'] = (payload.get('data') or {}).get('token', '')
            account = await _api(client, ctx, '/api/me', method='GET')
            if not isinstance(account, dict) or account.get('disabled') or account.get('role') != 2 or account.get('username') != source.get('username'):
                raise MoveUnavailable('openlist_auth_failed', 'OpenList 身份核验失败')
            contexts.append((ctx, account))
        # Both ingress identities must resolve the same absolute virtual paths.
        if any(a.get('base_path', '/') != '/' for _, a in contexts):
            raise MoveUnavailable('openlist_base_path_unsupported', '转移要求 OpenList 账号使用根路径')
        ctx = contexts[0][0]
        ctx['destinationContext'] = contexts[1][0]
        ctx['connectionRevision'] = connection_revision(list({s['name']: s for s in (start, end)}.values()))
        previous = (record.get('verification') or {}).get('connectionRevision')
        if previous and previous != ctx['connectionRevision']:
            raise MoveUnavailable('configuration_changed', '来源连接已变化，需人工核验转移结果')
        ctx['origin'] = safe_path(record['origin']['path'])
        ctx['directory'] = safe_path(record['destination']['directory'])
        ctx['target'] = safe_path(posixpath.join(ctx['directory'], posixpath.basename(ctx['origin'])))
        if ctx['origin'] == ctx['target'] or ctx['directory'] == ctx['origin'] or ctx['directory'].startswith(ctx['origin'] + '/'):
            raise MoveUnavailable('same_location', '起点与目标相同或目标位于自身目录内')
        return ctx
    except MoveUnavailable:
        raise
    except Exception:
        raise MoveUnavailable('openlist_context_unavailable', '无法核验 OpenList 连接，未提交转移') from None


async def _listing(client, ctx, directory):
    data = await _api(client, ctx, '/api/fs/list', {'path': directory, 'password': '',
                      'page': 1, 'per_page': 0, 'refresh': True})
    entries = (data or {}).get('content')
    total = (data or {}).get('total')
    if entries is None and total == 0:
        entries = []
    if not isinstance(entries, list) or type(total) is not int or total != len(entries):
        raise MoveUnavailable('openlist_listing_incomplete', '目录列表不完整，无法确认文件状态')
    return entries


async def _entry(client, ctx, path):
    entries = await _listing(client, ctx, posixpath.dirname(path) or '/')
    matches = [e for e in entries if e.get('name') == posixpath.basename(path)]
    if len(matches) > 1:
        raise MoveUnavailable('openlist_listing_ambiguous', '目录文件身份不明确')
    return matches[0] if matches else None


async def _fingerprint(client, ctx, path):
    data = await _api(client, ctx, '/api/fs/get', {'path': path, 'password': ''})
    if not isinstance(data, dict) or data.get('is_dir') is not False or not data.get('raw_url'):
        return None
    result = await sampled_identity(client, data['raw_url'], None)
    return result if result and result['size'] == data.get('size') else None


async def prepare(client, record, sources, instances):
    ctx = await context(client, record, sources, instances)
    source = await _entry(client, ctx, ctx['origin'])
    if not source or source.get('is_dir') is not False:
        raise MoveUnavailable('origin_type_unverified', '仅支持转移已确认存在的媒体文件')
    target_ctx = ctx.get('destinationContext', ctx)
    directory = await _api(client, target_ctx, '/api/fs/get', {'path': ctx['directory'], 'password': ''})
    if not isinstance(directory, dict) or directory.get('is_dir') is not True:
        raise MoveUnavailable('destination_type_unverified', '无法确认目标是有效目录')
    if await _entry(client, target_ctx, ctx['target']) is not None:
        raise MoveUnavailable('target_exists', '目标已存在同名文件，未提交转移')
    return ctx


def _result(status, code, message, **extra):
    return {'status': status, 'errorCode': code, 'message': message, **extra}


async def dispatch(client, record, context, persist):
    ctx = context
    # Repeat immediately before dispatch, since prepare may have preceded a wait.
    if await _entry(client, ctx.get('destinationContext', ctx), ctx['target']) is not None:
        return _result('failed', 'target_exists', '目标已存在同名文件，未提交转移')
    fingerprint = await _fingerprint(client, ctx, ctx['origin'])
    if not fingerprint:
        return _result('failed', 'origin_identity_unavailable', '无法取得源文件内容证据，未提交转移')
    evidence = {'adapter': ADAPTER, 'originFingerprint': fingerprint,
                'connectionRevision': ctx.get('connectionRevision', '')}
    await persist(evidence)
    try:
        data = await _api(client, ctx, '/api/fs/move', {
            'src_dir': posixpath.dirname(ctx['origin']) or '/', 'dst_dir': ctx['directory'],
            'names': [posixpath.basename(ctx['origin'])], 'overwrite': False, 'skip_existing': False})
        tasks = (data or {}).get('tasks', []) if isinstance(data, dict) else []
        task_ids = [str(t['id']) for t in tasks if isinstance(t, dict) and t.get('id') is not None]
        evidence['taskIds'] = task_ids
        reference = json.dumps({'adapter': ADAPTER, 'taskIds': task_ids}, separators=(',', ':'))
        await persist(evidence, reference)
        return _result('pending', '', '转移已提交，等待任务和文件核验', verification=evidence, upstreamRef=reference)
    except Exception:
        return _result('unknown', 'upstream_result_unknown', '提交结果尚未确认，请查询核验；不会自动重发', verification=evidence)


async def verify(client, record, context):
    ctx = context
    evidence = dict(record.get('verification') or {})
    fingerprint = evidence.get('originFingerprint')
    if not fingerprint:
        return _result('unknown', 'identity_evidence_missing', '缺少源文件证据，需人工核验')
    task_ids = evidence.get('taskIds', [])
    try:
        for identifier in task_ids:
            try:
                task = await _api(client, ctx, '/api/task/move/info?tid=' + quote(str(identifier), safe=''))
            except MoveUnavailable as exc:
                if exc.code == 'openlist_task_not_found':
                    continue
                raise
            if not isinstance(task, dict):
                return _result('unknown', 'task_state_unknown', '无法确认上游任务状态')
            state = task.get('state')
            if state in {0, 1, 3, 5, 6, 8, 9}:
                return _result('pending', 'upstream_task_pending', '上游转移任务尚未完成')
            if state in {4, 7}:
                return _result('failed', 'upstream_task_failed', '上游任务失败或中断，请检查两端文件', verification=evidence)
            if state != 2:
                return _result('unknown', 'task_state_unknown', '无法确认上游任务状态')
        source = await _entry(client, ctx, ctx['origin'])
        target_ctx = ctx.get('destinationContext', ctx)
        target = await _entry(client, target_ctx, ctx['target'])
        if source is not None:
            return _result('pending', 'origin_still_present', '源文件仍存在，等待上游完成并核验')
        if target is None or target.get('is_dir') is not False:
            return _result('unknown', 'destination_unverified', '无法确认目标文件，需继续核验')
        if await _fingerprint(client, target_ctx, ctx['target']) != fingerprint:
            return _result('unknown', 'identity_not_verified', '目标文件内容证据不匹配，需人工核验')
        evidence.update(originExists=False, destinationIdentity=fingerprint,
                        evidenceLimit='文件大小及三个32KiB内容抽样')
        return _result('confirmed', '', '转移完成，源路径和目标内容抽样已核验', verification=evidence)
    except Exception:
        return _result('unknown', 'verification_unavailable', '暂时无法核验上游结果；不会自动重发')
