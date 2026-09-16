# -*- coding: utf-8 -*-
"""Authenticated client for an owned, loopback-only embedding process."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid

_RUNTIME_SESSIONS = {}
MAX_RESPONSE = 4 * 1024 * 1024


def register_session(config, port, token, identity):
    handle = uuid.uuid4().hex
    _RUNTIME_SESSIONS[handle] = {'url': f'http://127.0.0.1:{int(port)}', 'token': token, 'identity': identity}
    config['_runtime_embedding_handle'] = handle
    return handle


def forget_session(config, handle=None):
    selected = handle if handle is not None else config.get('_runtime_embedding_handle', '')
    _RUNTIME_SESSIONS.pop(selected, None)
    if config.get('_runtime_embedding_handle') == selected:
        config.pop('_runtime_embedding_handle', None)


def _session(config):
    session = _RUNTIME_SESSIONS.get(config.get('_runtime_embedding_handle'))
    if session is None:
        raise RuntimeError('No authenticated embedding instance; using database retrieval.')
    return session


def service_base_url(config):
    return _session(config)['url']


def service_timeout(config):
    return max(0.1, min(30.0, float(config.get('embedding_service_timeout', 8))))


def request_json(config, path, payload=None):
    session = _session(config)
    data = None if payload is None else json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if data is not None and len(data) > 65536:
        raise ValueError('Embedding request is too large')
    request = urllib.request.Request(session['url'] + path, data=data,
        headers={'Content-Type': 'application/json; charset=utf-8', 'X-Maica-Token': session['token']},
        method='GET' if data is None else 'POST')

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise RuntimeError('Embedding service redirects are forbidden')

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=service_timeout(config)) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError('Embedding response exceeds limit')
        result = json.loads(raw.decode('utf-8'))
    except urllib.error.HTTPError as exc:
        exc.close()
        raise RuntimeError('Embedding service unavailable; using database retrieval.') from None
    except Exception:
        # Never expose request headers, credentials, private queries or server traces.
        raise RuntimeError('Embedding service unavailable; using database retrieval.') from None
    if not isinstance(result, dict) or result.get('identity') != session['identity']:
        raise RuntimeError('Embedding instance identity mismatch')
    if not result.get('ok'):
        raise RuntimeError('Embedding request failed; using database retrieval.')
    return result


def post_json(config, path, payload):
    return request_json(config, path, payload)


def health(config):
    return request_json(config, '/health')


def search_service_examples(query_text, config, limit, min_score):
    result = post_json(config, '/search_examples', {'query': query_text, 'limit': limit, 'min_score': min_score})
    return result.get('results', [])


def search_service_memories(query_text, config, limit, min_score):
    result = post_json(config, '/search_memories', {'query': query_text, 'limit': limit, 'min_score': min_score})
    return result.get('results', [])


def build_service_memory_index(config):
    return post_json(config, '/build_memories', {}).get('result', {})
