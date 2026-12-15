"""Classify management writes so the isolated gray instance stays read-only."""

def management_request(method, path):
    if method in {'GET', 'HEAD', 'OPTIONS'}:
        return False
    # Playback progress, playback sessions and debug events are ordinary playback.
    return (path in {'/v1/sources', '/v1/source/test-login', '/v1/source/dirs',
                     '/v1/reload', '/v1/reload/queue', '/v1/stream/prune_stale', '/v1/folders-target',
                     '/v1/delete_video', '/v1/move_video'}
            or path.startswith(('/v1/sources/', '/v1/fs/', '/v1/folders')))

