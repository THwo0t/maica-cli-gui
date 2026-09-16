# -*- coding: utf-8 -*-
"""Disposable, generation-based memory indexes. SQLite remains authoritative."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import threading
import time
import uuid

from language_runtime import source_hash, target_language

_CACHE = {}
_BUILD_LOCK = threading.Lock()
TEXT_VERSION = 2


def model_fingerprint(config):
    from embedding_index import resolve_app_path
    model = resolve_app_path(config.get('embedding_model_path', '../Qwen3-Embedding-0.6B'))
    files = []
    if model.is_dir():
        for path in sorted(model.rglob('*')):
            if path.is_file() and path.suffix in {'.json', '.safetensors', '.bin', '.model'}:
                stat = path.stat()
                files.append((str(path.relative_to(model)), stat.st_size, stat.st_mtime_ns))
    return source_hash(json.dumps([str(model), files, TEXT_VERSION], sort_keys=True))


def identity(store, config):
    return {'db_id': store.database_state()['db_id'], 'model': model_fingerprint(config),
            'language': target_language(config), 'index_type': 'memory-and-examples-v2'}


def index_root(store, config):
    from embedding_index import _memory_paths
    _, index, _ = _memory_paths(config)
    db_id = source_hash(store.database_state()['db_id'])[:24]
    return index.parent / (index.name + '.generations') / db_id / target_language(config)


def _hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _json_write(path, value):
    with path.open('w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())


def load_generation(store, config):
    root = index_root(store, config)
    name = (root / 'CURRENT').read_text(encoding='utf-8').strip()
    if len(name) != 32 or any(c not in '0123456789abcdef' for c in name):
        raise ValueError('Invalid memory index generation')
    directory = root / name
    signature = identity(store, config)
    cached = _CACHE.get(str(root))
    if cached and cached[0] == name and cached[1]['identity'] == signature:
        return cached[1:]
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    if manifest['identity'] != signature or manifest['text_version'] != TEXT_VERSION:
        raise ValueError('Memory index belongs to another database, model or language')
    if _hash(directory / 'rows.jsonl') != manifest['rows_hash']:
        raise ValueError('Memory metadata checksum mismatch')
    with (directory / 'rows.jsonl').open(encoding='utf-8') as stream:
        rows = [json.loads(line) for line in stream]
    index = None
    if manifest['count']:
        import faiss
        if _hash(directory / 'index.faiss') != manifest['index_hash']:
            raise ValueError('Memory index checksum mismatch')
        index = faiss.read_index(str(directory / 'index.faiss'))
        if index.ntotal != len(rows) or index.d != manifest['dimension']:
            raise ValueError('Memory index and metadata disagree')
    if len(rows) != manifest['count']:
        raise ValueError('Memory index count mismatch')
    if len(_CACHE) > 8:
        _CACHE.clear()
    _CACHE[str(root)] = (name, manifest, index, rows)
    return manifest, index, rows


def build(store, config, encode, cancelled=lambda: False):
    with _BUILD_LOCK:
        with store.transaction(write=False):
            state = store.database_state()
            records = [dict(row) for row in store.conn.execute('SELECT id,text FROM memories ORDER BY id')]
        root = index_root(store, config)
        signature = identity(store, config)
        previous_index, old_rows = None, []
        try:
            manifest, previous_index, old_rows = load_generation(store, config)
            if manifest['memory_revision'] == state['memory_revision'] and manifest['epoch'] == state['epoch']:
                return {'built': True, 'count': len(records), 'encoded': 0, 'unchanged': True}
        except (OSError, ValueError, KeyError, RuntimeError):
            pass
        rows = [{'id': item['id'], 'text_hash': source_hash(item['text'])} for item in records]
        old = {(row['id'], row['text_hash']): pos for pos, row in enumerate(old_rows)}
        changed = [pos for pos, row in enumerate(rows) if (row['id'], row['text_hash']) not in old]
        if cancelled():
            raise RuntimeError('Memory index update cancelled')
        dimension, index = 0, None
        if rows:
            import numpy as np
            import faiss
            new_vectors = None
            if changed:
                new_vectors = encode([records[pos]['text'] for pos in changed], config, show_progress=False).astype('float32')
                if new_vectors.ndim != 2 or new_vectors.shape[0] != len(changed) or not np.isfinite(new_vectors).all():
                    raise ValueError('Invalid memory embeddings')
            dimension = new_vectors.shape[1] if new_vectors is not None else previous_index.d
            vectors = np.empty((len(rows), dimension), dtype='float32')
            changed_map = {pos: index for index, pos in enumerate(changed)}
            for pos, row in enumerate(rows):
                vectors[pos] = new_vectors[changed_map[pos]] if pos in changed_map else previous_index.reconstruct(old[(row['id'], row['text_hash'])])
            faiss.normalize_L2(vectors)
            index = faiss.IndexFlatIP(dimension)
            index.add(vectors)
        root.mkdir(parents=True, exist_ok=True)
        generation = uuid.uuid4().hex
        directory = root / generation
        directory.mkdir()
        pointer = root / ('.CURRENT-' + generation)
        published = False
        try:
            with (directory / 'rows.jsonl').open('w', encoding='utf-8') as stream:
                for row in rows:
                    stream.write(json.dumps(row) + '\n')
                stream.flush()
                os.fsync(stream.fileno())
            if index is not None:
                faiss.write_index(index, str(directory / 'index.faiss'))
                with (directory / 'index.faiss').open('rb') as stream:
                    os.fsync(stream.fileno())
                verified = faiss.read_index(str(directory / 'index.faiss'))
                if verified.ntotal != len(rows) or verified.d != dimension:
                    raise ValueError('Written memory index failed validation')
            manifest = {'identity': signature, 'text_version': TEXT_VERSION,
                        'memory_revision': state['memory_revision'], 'epoch': state['epoch'],
                        'count': len(rows), 'dimension': dimension,
                        'rows_hash': _hash(directory / 'rows.jsonl'),
                        'index_hash': _hash(directory / 'index.faiss') if index else ''}
            _json_write(directory / 'manifest.json', manifest)
            with pointer.open('w', encoding='utf-8') as stream:
                stream.write(generation)
                stream.flush()
                os.fsync(stream.fileno())
            with store.transaction():
                current = store.database_state()
                if cancelled() or any(current[key] != state[key] for key in ('db_id', 'memory_revision', 'epoch')):
                    return {'built': False, 'stale': True, 'count': len(rows), 'encoded': len(changed)}
                if model_fingerprint(config) != signature['model']:
                    raise ValueError('Embedding model changed while building')
                os.replace(pointer, root / 'CURRENT')
                published = True
                store.clear_memory_vector_dirty()
            _CACHE.pop(str(root), None)
            # Old readers may fall back to SQLite if their generation is retired.
            previous = sorted((p for p in root.iterdir() if p.is_dir() and len(p.name) == 32),
                              key=lambda p: p.stat().st_mtime_ns, reverse=True)
            for obsolete in previous[2:]:
                if obsolete != directory:
                    shutil.rmtree(obsolete, ignore_errors=True)
            return {'built': True, 'count': len(rows), 'dimension': dimension, 'encoded': len(changed),
                    'index_path': str(directory / 'index.faiss'), 'meta_path': str(directory / 'rows.jsonl')}
        finally:
            pointer.unlink(missing_ok=True)
            if not published:
                shutil.rmtree(directory, ignore_errors=True)


def candidates(store, query, config, encode, limit=8, min_score=0.55):
    if not query.strip() or limit <= 0:
        return []
    if _BUILD_LOCK.locked():
        raise RuntimeError('Memory index is updating; use database retrieval')
    manifest, index, rows = load_generation(store, config)
    if index is None:
        return []
    vector = encode([query], config, show_progress=False).astype('float32')
    scores, positions = index.search(vector, min(max(1, int(limit)), 100, len(rows)))
    return [dict(rows[pos], _vector_score=float(score)) for pos, score in zip(positions[0], scores[0])
            if 0 <= pos < len(rows) and float(score) >= min_score]


def hydrate(store, rows):
    result = []
    with store.transaction(write=False):
        for item in rows[:100]:
            identifier = item.get('id')
            if type(identifier) is not int or not 0 < identifier <= 2**63 - 1:
                continue
            row = store.conn.execute('SELECT * FROM memories WHERE id=?', (identifier,)).fetchone()
            if row and source_hash(row['text']) == item.get('text_hash'):
                result.append(dict(row, _vector_score=float(item['_vector_score'])))
    return result


class MemoryIndexMaintainer:
    """Debounce updates and own the worker connection; never block chat on a build."""
    def __init__(self, path, config, model_lock=None):
        self.path, self.config = path, dict(config)
        self.stop_event = threading.Event()
        self.wake = threading.Event()
        self.model_lock = model_lock or threading.Lock()
        self.last_result = {}
        self.thread = threading.Thread(target=self._run, name='memory-index-maintenance', daemon=True)
        self.thread.start()

    def request(self):
        self.wake.set()

    def close(self):
        self.stop_event.set()
        self.wake.set()
        self.thread.join(timeout=2)

    def _run(self):
        from embedding_index import _encode_texts
        from store import Store
        attempted = None
        retry_at = 0.0
        try:
            with closing(Store(self.path)) as store:
                while not self.stop_event.is_set():
                    self.wake.wait(0.75)
                    self.wake.clear()
                    if self.stop_event.is_set():
                        break
                    state = store.database_state()
                    revision = (state['memory_revision'], state['epoch'])
                    if revision == attempted and time.monotonic() < retry_at:
                        continue
                    try:
                        with self.model_lock:
                            self.last_result = build(store, self.config, _encode_texts, self.stop_event.is_set)
                        attempted = revision
                        retry_at = time.monotonic() + (3600 if self.last_result.get('built') else 1)
                    except Exception:
                        self.last_result = {'built': False, 'error': 'Memory index maintenance failed; using database retrieval.'}
                        attempted, retry_at = revision, time.monotonic() + 15
        except Exception:
            self.last_result = {'built': False, 'error': 'Memory index database is unavailable.'}
