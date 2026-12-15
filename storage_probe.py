"""Read a bounded Range sample; never buffer a server's full 200 response."""
import hashlib
import re


async def range_fingerprint(client, url, *, headers=None, auth=None, maximum=1024):
    headers = dict(headers or {})
    headers.update({'Range': f'bytes=0-{maximum-1}', 'Accept-Encoding': 'identity'})
    async with client.stream('GET', url, headers=headers, auth=auth,
                             follow_redirects=True, timeout=12.0) as response:
        match = re.fullmatch(r'bytes 0-(\d+)/(\d+)', response.headers.get('content-range', ''))
        if response.status_code != 206 or not match:
            return None
        last, total = map(int, match.groups())
        expected = min(total, maximum)
        if total < 1 or last + 1 != expected:
            return None
        content = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=maximum):
            content.extend(chunk[:maximum + 1 - len(content)])
            if len(content) > expected:
                return None
        if len(content) != expected:
            return None
        return {'size': total, 'sha256': hashlib.sha256(content).hexdigest()}
