#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Owned loopback retrieval service; bootstrap credentials arrive on stdin only."""
from __future__ import annotations

import argparse
from contextlib import closing
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import sys
import threading

from embedding_index import _encode_texts, search_vector_examples
from memory_index import MemoryIndexMaintainer, candidates, identity
from store import Store

MAX_BODY = 65536


class EmbeddingService(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, bootstrap):
        token = bootstrap.get('token')
        if not isinstance(token, str) or len(token) < 32:
            raise ValueError('A per-instance credential is required')
        self.token = token
        self.config = dict(bootstrap['config'])
        self.db_path = Path(bootstrap['db_path']).resolve()
        with closing(Store(self.db_path, readonly=True)) as store:
            self.identity = identity(store, self.config)
        if self.identity != bootstrap.get('identity'):
            raise ValueError('Embedding bootstrap identity mismatch')
        self.model_lock = threading.Lock()
        self.request_slots = threading.BoundedSemaphore(4)
        self.maintenance_lock = threading.Lock()
        self.maintainer = None
        super().__init__(('127.0.0.1', 0), Handler)

    def schedule(self):
        with self.maintenance_lock:
            if self.maintainer is None:
                self.maintainer = MemoryIndexMaintainer(self.db_path, self.config, self.model_lock)
            self.maintainer.request()

    def server_close(self):
        if self.maintainer is not None:
            self.maintainer.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    server: EmbeddingService

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self, *args):
        pass

    def send_json(self, payload, status=200):
        raw = json.dumps(dict(payload, identity=self.server.identity), ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(raw) > 4 * 1024 * 1024:
            raw = json.dumps({'ok': False, 'error': 'Result limit exceeded', 'identity': self.server.identity}).encode('utf-8')
            status = 413
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def authorized(self):
        supplied = self.headers.get('X-Maica-Token', '')
        if not hmac.compare_digest(supplied.encode('utf-8'), self.server.token.encode('utf-8')):
            self.send_json({'ok': False, 'error': 'Unauthorized'}, 401)
            return False
        return True

    def do_GET(self):
        if not self.authorized():
            return
        if self.path != '/health':
            self.send_json({'ok': False, 'error': 'Unknown endpoint'}, 404)
            return
        # Cached identity only: no weights, database connection, or memory scan.
        self.send_json({'ok': True, 'service': 'maica_embedding_service', 'protocol': 2})

    def do_POST(self):
        if not self.authorized():
            return
        if not self.server.request_slots.acquire(blocking=False):
            self.send_json({'ok': False, 'error': 'Busy'}, 503)
            return
        try:
            if self.headers.get('Transfer-Encoding'):
                raise ValueError('Chunked requests are not supported')
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 <= length <= MAX_BODY:
                raise ValueError('Request limit exceeded')
            payload = json.loads(self.rfile.read(length).decode('utf-8')) if length else {}
            if not isinstance(payload, dict):
                raise ValueError('Expected an object')
            if self.path == '/build_memories':
                if payload:
                    raise ValueError('Unexpected build parameters')
                self.server.schedule()
                self.send_json({'ok': True, 'result': {'queued': True}})
                return
            if self.path not in {'/search_memories', '/search_examples'}:
                self.send_json({'ok': False, 'error': 'Unknown endpoint'}, 404)
                return
            if set(payload) - {'query', 'limit', 'min_score'}:
                raise ValueError('Unknown parameters')
            query = payload.get('query', '')
            limit, threshold = payload.get('limit', 8), payload.get('min_score', 0.55)
            if not isinstance(query, str) or len(query) > 8192 or type(limit) is not int or not 0 <= limit <= 100:
                raise ValueError('Invalid query or limit')
            if type(threshold) not in (int, float) or not math.isfinite(threshold) or not -1 <= threshold <= 1:
                raise ValueError('Invalid score')
            # An ongoing build must never make a chat wait behind model loading.
            if not self.server.model_lock.acquire(blocking=False):
                self.send_json({'ok': False, 'error': 'Retrieval is busy'}, 503)
                return
            try:
                if self.path == '/search_examples':
                    rows = search_vector_examples(query, self.server.config, limit, threshold) if limit else []
                else:
                    with closing(Store(self.server.db_path, readonly=True)) as store:
                        if store.database_state()['db_id'] != self.server.identity['db_id']:
                            raise ValueError('Database changed')
                        rows = candidates(store, query, self.server.config, _encode_texts, limit, threshold)
                self.send_json({'ok': True, 'results': rows})
            finally:
                self.server.model_lock.release()
        except (ValueError, TypeError, json.JSONDecodeError):
            self.send_json({'ok': False, 'error': 'Invalid request'}, 400)
        except Exception:
            self.send_json({'ok': False, 'error': 'Retrieval unavailable'}, 503)
        finally:
            self.server.request_slots.release()


def main():
    parser = argparse.ArgumentParser(description='MAICA authenticated embedding retrieval service')
    parser.add_argument('--bootstrap-stdin', action='store_true', help='Receive the private bootstrap over a parent-owned pipe')
    parser.add_argument('--check-dependencies', action='store_true', help='Import optional vector dependencies without loading weights or user data')
    args = parser.parse_args()
    if args.check_dependencies:
        import importlib
        for name in ('numpy', 'torch', 'transformers', 'sentence_transformers', 'faiss'):
            importlib.import_module(name)
        import torch
        assert torch.tensor([1.0]).sum().item() == 1.0
        print('Vector dependency imports and CPU tensor check passed; no model weights loaded.')
        return 0
    if not args.bootstrap_stdin:
        parser.error('Start through MAICA, not a shared unauthenticated port')
    try:
        raw = sys.stdin.buffer.readline(MAX_BODY + 1)
        if len(raw) > MAX_BODY:
            raise ValueError('Bootstrap too large')
        server = EmbeddingService(json.loads(raw.decode('utf-8')))
    except Exception:
        print('Embedding bootstrap rejected.', file=sys.stderr)
        return 2
    print(json.dumps({'port': server.server_port, 'identity': server.identity}), flush=True)
    if server.config.get('memory_embedding_enabled') and server.config.get('memory_vector_auto_rebuild', True):
        server.schedule()
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
