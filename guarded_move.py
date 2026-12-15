"""Conditional MOVE for server-approved OpenList WebDAV mount pairs only.

The browser never supplies an endpoint, credential, mount ID or physical path.
The protected mapping file must be provisioned after real no-replace tests.
Content verification is sampled evidence, not a claim against every external
filesystem writer; mismatches/insufficient evidence remain unknown.
"""
import hashlib
import json
import os
import posixpath
import re
import time
from urllib.parse import quote

import httpx

from operation_policy import PolicyError, safe_path


class MoveUnavailable(PolicyError):
    def __init__(self, code, message):
        ValueError.__init__(self, message)
        self.code = code


def in_scope(path, root):
    return root == '/' or path == root or path.startswith(root.rstrip('/') + '/')


def connection_revision(sources, mappings):
    by_name = {source['name']: source for source in sources}
    names = {name for item in mappings for name in item.get('sourceKeys', [])}
    names.update(item['backendSourceKey'] for item in mappings)
    identities = []
    for name in sorted(names):
        if name not in by_name:
            raise ValueError('mapped source was removed')
        source = by_name[name]
        identities.append({key: source.get(key, 'openlist' if key == 'driver' else '')
                           for key in ('name', 'driver', 'url', 'username', 'password')})
    return hashlib.sha256(json.dumps(identities, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def validate_openlist_account(account, source):
    """Match the account/permission evidence approved for this deployment."""
    if (not source.get('username') or account.get('id') != 1 or account.get('role') != 2
            or account.get('permission') != 29695 or account.get('base_path') != '/'
            or bool(account.get('disabled')) or account.get('username') != source.get('username')):
        raise MoveUnavailable('openlist_permissions_changed', 'OpenList 账号或权限已变化，移动已禁用，请重新核验')


def validate_mapping_layout(storages, mapping, sources):
    """Compare authoritative storage state, including private credential refs."""
    by_name = {source['name']: source for source in sources}
    backend = by_name.get(mapping.get('backendSourceKey'))
    selected = [item for item in storages if isinstance(item, dict) and str(item.get('id')) == str(mapping['storageId'])]
    if len(selected) != 1 or not backend or str(backend.get('driver', '')).lower() not in {'dav', 'webdav'}:
        raise MoveUnavailable('upstream_mapping_changed', '上游存储身份已变化，移动已禁用')
    item = selected[0]
    try:
        addition = item.get('addition', {})
        if isinstance(addition, str):
            addition = json.loads(addition)
        unchanged = (item.get('driver', '').lower() == 'webdav' and not item.get('disabled')
            and safe_path(item.get('mount_path')) == safe_path(mapping['mountPath'])
            and safe_path(addition.get('root_folder_path', '/')) == safe_path(mapping['backendRoot'])
            and addition.get('address', '').rstrip('/') == backend.get('url', '').rstrip('/')
            and addition.get('username', '') == backend.get('username', '')
            and addition.get('password', '') == backend.get('password', ''))
    except (ValueError, TypeError, AttributeError, KeyError):
        unchanged = False
    if not unchanged:
        raise MoveUnavailable('upstream_mapping_changed', 'OpenList 挂载、根目录或凭据映射已变化，未提交移动')
    mount = safe_path(mapping['mountPath'])
    for other in storages:
        if not isinstance(other, dict):
            raise MoveUnavailable('live_mapping_verification_failed', '上游存储列表不完整，未提交移动')
        if str(other.get('id')) != str(mapping['storageId']):
            try:
                other_mount = safe_path(other.get('mount_path'))
            except PolicyError:
                raise MoveUnavailable('live_mapping_verification_failed', '上游存储列表格式不正确，未提交移动') from None
            if in_scope(other_mount, mount):
                raise MoveUnavailable('nested_storage_unverified', '上游出现新的嵌套挂载，需重新核验该位置对')


async def verify_live_mapping(client, request, mapping, sources, instances=None):
    """Fresh server evidence; the caller must invoke this at actual dispatch.

    Local mapping/connection revisions are only hints. They cannot authorize a
    MOVE when OpenList's own admin configuration has changed in the meantime.
    """
    by_name = {source['name']: source for source in sources}
    keys = {request['origin']['sourceKey'], request['destination']['sourceKey']}
    try:
        for key in sorted(keys):
            source = by_name[key]
            if key not in mapping.get('sourceKeys', []) or str(source.get('driver', 'openlist')).lower() in {'dav', 'webdav'}:
                raise MoveUnavailable('upstream_mapping_changed', '来源不再属于已验证的 OpenList 映射')
            base = source['url'].rstrip('/').removesuffix('/dav')
            instance = (instances or {}).get(key, {})
            token = instance.get('token', '') if instance.get('url') == source['url'] else ''
            headers = {'Authorization': token, 'Cache-Control': 'no-cache'}
            response = await client.get(base + '/api/me', headers=headers, follow_redirects=False, timeout=15)
            payload = response.json()
            if response.status_code != 200 or payload.get('code') != 200:
                response = await client.post(base + '/api/auth/login', json={
                    'username': source.get('username', ''), 'password': source.get('password', '')},
                    follow_redirects=False, timeout=15)
                login = response.json()
                if response.status_code != 200 or login.get('code') != 200 or not (login.get('data') or {}).get('token'):
                    raise MoveUnavailable('live_mapping_verification_failed', '无法核验 OpenList 账号，未提交移动')
                headers['Authorization'] = login['data']['token']
                response = await client.get(base + '/api/me', headers=headers, follow_redirects=False, timeout=15)
                payload = response.json()
            if response.status_code != 200 or payload.get('code') != 200:
                raise MoveUnavailable('live_mapping_verification_failed', '无法读取当前 OpenList 账号，未提交移动')
            validate_openlist_account(payload.get('data') or {}, source)
            response = await client.get(base + '/api/admin/storage/list', params={'page': 1, 'per_page': 1000},
                headers=headers, follow_redirects=False, timeout=15)
            payload = response.json()
            if response.status_code != 200 or payload.get('code') != 200:
                raise MoveUnavailable('live_mapping_verification_failed', '无法读取当前存储配置，未提交移动')
            body = payload.get('data') or {}
            storages = body.get('content')
            if not isinstance(storages, list) or type(body.get('total')) is not int or body['total'] != len(storages):
                raise MoveUnavailable('live_mapping_verification_failed', '当前存储配置列表不完整，未提交移动')
            validate_mapping_layout(storages, mapping, sources)
        return {'liveMappingVerifiedAt': time.time()}
    except MoveUnavailable:
        raise
    except Exception:
        # Do not expose private admin responses, URL credentials or auth tokens.
        raise MoveUnavailable('live_mapping_verification_failed', '实时存储核验暂不可用，未提交移动') from None


class TrustedMoveMappings:
    def __init__(self, path, sources, revision):
        self.sources = {source['name']: source for source in sources}
        self.revision = revision
        self.items = []
        self.error = 'verified_mapping_missing'
        try:
            if os.stat(path).st_mode & 0o077:
                self.error = 'mapping_permissions_invalid'
                return
            with open(path, encoding='utf-8') as stream:
                data = json.load(stream)
            mappings = data.get('mappings', [])
            same_connections = (data.get('connectionRevision') and
                                data['connectionRevision'] == connection_revision(sources, mappings))
            if data.get('schemaVersion') != 1 or not (data.get('configRevision') == revision or same_connections):
                self.error = 'verified_mapping_stale'
                return
            evidence = data.get('evidence', {})
            if evidence.get('overwriteFVerified') is not True or evidence.get('collisionRounds', 0) < 10:
                return
            self.items = mappings
            if not isinstance(self.items, list):
                self.items = []
        except (OSError, ValueError, TypeError, AttributeError):
            self.items = []

    def source_enabled(self, key):
        source = self.sources.get(key, {})
        return str(source.get('driver', 'openlist')).lower() not in {'dav', 'webdav'} and any(
            key in item.get('sourceKeys', []) and item.get('permissionsVerified') is True for item in self.items)

    def resolve(self, request):
        origin, destination = request['origin'], request['destination']
        if any(str(self.sources.get(key, {}).get('driver', '')).lower() in {'dav', 'webdav'}
               for key in (origin['sourceKey'], destination['sourceKey'])):
            raise MoveUnavailable('webdav_move_unsupported', '直接 WebDAV 来源暂不支持移动')
        def match(source_key, path):
            candidates = [item for item in self.items if source_key in item.get('sourceKeys', [])
                          and in_scope(path, safe_path(item['mountPath']))]
            return max(candidates, key=lambda item: len(item['mountPath']), default=None)
        try:
            start = match(origin['sourceKey'], origin['path'])
            end = match(destination['sourceKey'], destination['directory'])
            if not start or not end:
                raise MoveUnavailable(self.error, '该位置尚未建立已验证的服务端存储映射，请重新选择受支持目标')
            if start['storageId'] != end['storageId'] or start is not end:
                raise MoveUnavailable('cross_storage_unsupported', '不支持跨底层存储移动，请选择同一挂载内的目标')
            backend = self.sources.get(start.get('backendSourceKey'))
            if not backend or str(backend.get('driver', '')).lower() not in {'dav', 'webdav'}:
                raise MoveUnavailable('backend_reference_invalid', '受控映射的服务端连接已失效')
            roots = [safe_path(root) for root in start.get('enabledRoots', [])]
            if start.get('permissionsVerified') is not True or not any(
                    all(in_scope(path, root) for path in (origin['path'], destination['directory'])) for root in roots):
                raise MoveUnavailable('position_pair_unverified', '此位置对尚未通过权限和禁止覆盖验证')
            return {**start, 'backend': backend}
        except (KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, MoveUnavailable):
                raise
            raise MoveUnavailable('verified_mapping_invalid', '受控映射格式不正确，移动已禁用') from exc


def upstream_path(mapping, virtual_path):
    mount, root = safe_path(mapping['mountPath']), safe_path(mapping['backendRoot'])
    if not in_scope(virtual_path, mount):
        raise MoveUnavailable('out_of_scope', '路径不属于已验证挂载')
    suffix = virtual_path[len(mount):].lstrip('/') if mount != '/' else virtual_path.lstrip('/')
    return safe_path(posixpath.join(root, suffix))


def backend_url(mapping, virtual_path):
    return mapping['backend']['url'].rstrip('/') + '/' + quote(upstream_path(mapping, virtual_path).lstrip('/'), safe='/')


def backend_auth(mapping):
    backend = mapping['backend']
    return httpx.BasicAuth(backend.get('username', ''), backend.get('password', ''))


async def sampled_identity(client, url, auth, sample_size=32768):
    """At most three 32KiB ranges, independent of video duration/file size."""
    size, chunks = None, []
    offsets = [0]
    for offset in offsets:
        end = offset + sample_size - 1
        async with client.stream('GET', url, auth=auth, headers={
                'Range': f'bytes={offset}-{end}', 'Accept-Encoding': 'identity'},
                follow_redirects=False, timeout=15.0) as response:
            match = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', response.headers.get('content-range', ''))
            if response.status_code != 206 or not match:
                return None
            begin, last, total = map(int, match.groups())
            expected = min(sample_size, total - offset)
            if total < 1 or begin != offset or expected < 1 or last != offset + expected - 1 or (size is not None and total != size):
                return None
            content = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=4096):
                content.extend(chunk[:expected + 1 - len(content)])
                if len(content) > expected:
                    return None
            if len(content) != expected:
                return None
            chunks.append({'offset': offset, 'length': expected, 'sha256': hashlib.sha256(content).hexdigest()})
            if size is None:
                size = total
                for next_offset in (max(0, (total - sample_size) // 2), max(0, total - sample_size)):
                    if next_offset not in offsets:
                        offsets.append(next_offset)
    return {'method': 'sha256-three-ranges', 'size': size, 'samples': chunks}


async def verify_move(client, request, mapping, fingerprint):
    if not fingerprint:
        return {'status': 'unknown', 'errorCode': 'identity_evidence_missing', 'message': '缺少提交前的文件证据，需人工核验'}
    auth = backend_auth(mapping)
    source_url = backend_url(mapping, request['origin']['path'])
    target_path = posixpath.join(request['destination']['directory'], posixpath.basename(request['origin']['path']))
    target_url = backend_url(mapping, target_path)
    response = await client.request('HEAD', source_url, auth=auth, follow_redirects=False, timeout=15.0)
    if response.status_code != 404:
        return {'status': 'pending', 'errorCode': 'origin_still_present', 'message': '源路径状态尚未确认；不会自动重发移动'}
    target_fingerprint = await sampled_identity(client, target_url, auth)
    if target_fingerprint != fingerprint:
        return {'status': 'unknown', 'errorCode': 'identity_not_verified', 'message': '目标文件证据不足或不匹配，需核验'}
    return {'status': 'confirmed', 'errorCode': '', 'message': '移动完成，源路径及目标内容抽样已核验',
            'verification': {'originExists': False, 'destinationIdentity': target_fingerprint,
                             'evidenceLimit': '内容抽样证据，不保证阻止其他文件系统入口修改'}}


async def dispatch_move(client, request, mapping, persist_identity):
    auth = backend_auth(mapping)
    source_url = backend_url(mapping, request['origin']['path'])
    target_path = posixpath.join(request['destination']['directory'], posixpath.basename(request['origin']['path']))
    target_url = backend_url(mapping, target_path)
    # A preflight collision check gives a useful error. Overwrite:F is the
    # enforced no-replace condition when another writer races after this check.
    response = await client.request('HEAD', target_url, auth=auth, follow_redirects=False, timeout=15.0)
    if response.status_code != 404:
        return {'status': 'failed', 'errorCode': 'target_exists' if response.status_code == 200 else 'target_unavailable',
                'message': '目标已存在或无法确认目标权限；未提交移动'}
    fingerprint = await sampled_identity(client, source_url, auth)
    if not fingerprint:
        return {'status': 'failed', 'errorCode': 'origin_identity_unavailable', 'message': '无法取得源文件内容证据，未提交移动'}
    await persist_identity(fingerprint)
    print('guarded_move_dispatch', request.get('operationId', 'untracked-test'), flush=True)
    response = await client.request('MOVE', source_url, auth=auth,
        headers={'Destination': target_url, 'Overwrite': 'F'}, follow_redirects=False, timeout=30.0)
    if response.status_code in {412, 423, 401, 403, 404, 405, 409}:
        return {'status': 'failed', 'errorCode': 'target_exists' if response.status_code == 412 else 'upstream_move_rejected',
                'message': '目标同名或上游拒绝移动，未覆盖目标'}
    if response.status_code not in {201, 204}:
        return {'status': 'unknown', 'errorCode': 'upstream_result_unknown', 'message': '上游结果未知，请查询核验；不会自动重发移动'}
    return await verify_move(client, request, mapping, fingerprint)
