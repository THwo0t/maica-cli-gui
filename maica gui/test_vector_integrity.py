# -*- coding: utf-8 -*-
"""Synthetic vectors and authenticated localhost service tests; no model weights."""
from contextlib import closing
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
import numpy as np
import memory_index as index
import embedding_service_client as client
from embedding_service import EmbeddingService
from embedding_service_runtime import EmbeddingProcess
from config_io import save_json
from store import Store


class VectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='maica-vector-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.store = Store(self.base / 'test.db')
        self.addCleanup(self.store.close)
        model = self.base / 'fake-model'
        model.mkdir()
        (model / 'config.json').write_text('{}', encoding='utf-8')
        self.config = {'memory_embedding_index_path': str(self.base / 'memory.faiss'),
                       'embedding_model_path': str(model), 'language': 'en',
                       'memory_embedding_enabled': False, 'embedding_service_timeout': 2,
                       'memory_vector_auto_rebuild': False}
        self.encoded = []

    def encode(self, texts, config, **kwargs):
        self.encoded.extend(texts)
        vectors = np.array([[1.0, len(text) % 7 / 7, sum(map(ord, text)) % 101 / 101] for text in texts], dtype='float32')
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    def build(self):
        return index.build(self.store, self.config, self.encode)

    def results(self):
        return index.candidates(self.store, 'synthetic query', self.config, self.encode, 100, -1)

    def test_incremental_changes_reuse_unchanged_and_metadata_only_vectors(self):
        first = self.store.add_memory('Alpha synthetic memory')
        second = self.store.add_memory('Beta synthetic memory')
        self.assertEqual(self.build()['encoded'], 2)
        self.encoded.clear()
        self.assertEqual(self.build()['encoded'], 0)
        self.store.update_memory_tags(first, 'new tag')
        self.store.update_memory_importance(second, 4)
        self.assertEqual(self.build()['encoded'], 0)
        self.assertEqual(self.encoded, [])
        self.store.update_memory_text(first, 'Changed alpha')
        self.assertEqual(self.build()['encoded'], 1)
        self.assertEqual(self.encoded, ['Changed alpha'])
        self.store.delete_memory(second)
        self.assertEqual(self.build()['encoded'], 0)
        self.assertEqual(len(index.hydrate(self.store, self.results())), 1)

    def test_sqlite_filters_deleted_edited_and_forged_cached_text(self):
        first = self.store.add_memory('Current text')
        second = self.store.add_memory('Second text')
        self.build()
        rows = self.results()
        for item in rows:
            item['text'] = 'Forged cache body must not be returned'
        self.assertEqual({r['text'] for r in index.hydrate(self.store, rows)}, {'Current text', 'Second text'})
        self.store.update_memory_text(first, 'Edited after indexing')
        self.store.delete_memory(second)
        self.assertEqual(index.hydrate(self.store, rows), [])
        from mfocus import retrieve_memories_for_mfocus
        config = dict(self.config, memory_embedding_enabled=True, embedding_service_enabled=True)
        with patch('mfocus.search_service_memories', return_value=rows):
            current, debug = retrieve_memories_for_mfocus(self.store, config, 'Edited', 8, True)
        self.assertEqual(current[0]['text'], 'Edited after indexing')
        self.assertTrue(debug['fallback'])

    def test_empty_index_is_valid_and_does_not_load_model(self):
        self.store.add_memory('Will be cleared')
        self.build()
        self.store.clear_memories()
        with patch.object(self, 'encode', side_effect=AssertionError('No model for an empty index')):
            result = self.build()
            self.assertEqual(result['count'], 0)
            self.assertEqual(self.results(), [])
        self.store.add_memory('New memory after empty state')
        self.assertEqual(self.build()['encoded'], 1)

    def test_concurrent_edit_cannot_publish_stale_generation(self):
        identifier = self.store.add_memory('Original text')
        self.build()
        pointer = index.index_root(self.store, self.config) / 'CURRENT'
        original = pointer.read_text(encoding='utf-8')
        self.store.update_memory_text(identifier, 'First edit')
        def slow_encode(texts, config, **kwargs):
            self.store.update_memory_text(identifier, 'Second edit during build')
            return self.encode(texts, config, **kwargs)
        result = index.build(self.store, self.config, slow_encode)
        self.assertFalse(result['built'])
        self.assertTrue(self.store.memory_vector_dirty())
        self.assertEqual(pointer.read_text(encoding='utf-8'), original)
        self.assertEqual(index.hydrate(self.store, self.results()), [])

    def test_failed_build_keeps_old_generation(self):
        self.store.add_memory('First item')
        self.build()
        pointer = index.index_root(self.store, self.config) / 'CURRENT'
        original = pointer.read_text(encoding='utf-8')
        self.store.add_memory('New item')
        with patch.object(index, '_json_write', side_effect=OSError('Synthetic disk failure')):
            with self.assertRaises(OSError):
                self.build()
        self.assertEqual(pointer.read_text(encoding='utf-8'), original)
        self.assertEqual(len(index.hydrate(self.store, self.results())), 1)

    def test_model_or_database_identity_prevents_index_reuse(self):
        self.store.add_memory('One database only')
        self.build()
        with closing(Store(self.base / 'other.db')) as other:
            self.assertNotEqual(index.index_root(self.store, self.config), index.index_root(other, self.config))
            with self.assertRaises(FileNotFoundError):
                index.load_generation(other, self.config)
        (Path(self.config['embedding_model_path']) / 'config.json').write_text('{"revision": 2}', encoding='utf-8')
        with self.assertRaises(ValueError):
            index.load_generation(self.store, self.config)
        self.assertEqual(self.build()['encoded'], 1)

    def test_candidate_metadata_has_no_private_text_and_zero_limit_does_not_encode(self):
        self.store.add_memory('Synthetic confidential example')
        result = self.build()
        metadata = Path(result['meta_path']).read_text(encoding='utf-8')
        self.assertNotIn('confidential', metadata)
        self.assertNotIn('text', self.results()[0])
        with patch.object(self, 'encode', side_effect=AssertionError):
            self.assertEqual(index.candidates(self.store, 'x', self.config, self.encode, 0), [])

    def service(self):
        config = dict(self.config)
        token = 'synthetic-instance-authentication-token-123456'
        signature = index.identity(self.store, config)
        try:
            server = EmbeddingService({'token': token, 'identity': signature, 'config': config, 'db_path': str(self.store.path)})
        except PermissionError:
            if os.environ.get('MAICA_REQUIRE_SERVICE_TESTS') == '1':
                raise
            self.skipTest('Loopback binding blocked by the development sandbox')
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        client.register_session(config, server.server_port, token, signature)
        def cleanup():
            client.forget_session(config)
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.addCleanup(cleanup)
        return server, config, token

    def test_authenticated_health_never_opens_database_or_loads_weights(self):
        server, config, token = self.service()
        with patch('embedding_service.Store', side_effect=AssertionError('Health must not open DB')), \
             patch('embedding_service._encode_texts', side_effect=AssertionError('Health must not load model')):
            for _ in range(5):
                self.assertTrue(client.health(config)['ok'])
        request = urllib.request.Request(client.service_base_url(config) + '/health')
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=2)
        self.assertEqual(error.exception.code, 401)
        self.assertNotIn(token, error.exception.read().decode('utf-8'))
        error.exception.close()

    def test_service_returns_ids_only_and_rejects_limits(self):
        self.store.add_memory('Never send this text from service')
        self.build()
        server, config, token = self.service()
        with patch('embedding_service._encode_texts', self.encode):
            result = client.search_service_memories('test', config, 3, -1)
        self.assertEqual(len(result), 1)
        self.assertNotIn('text', result[0])
        with self.assertRaises(RuntimeError):
            client.search_service_memories('test', config, 101, -1)
        with self.assertRaises(RuntimeError):
            client.post_json(config, '/config', {'api_key': 'no'})

    def test_service_identity_and_authentication_cannot_be_interchanged(self):
        server, config, token = self.service()
        first = dict(config)
        client.register_session(config, server.server_port, token, dict(server.identity, db_id='wrong-database'))
        with self.assertRaisesRegex(RuntimeError, 'identity mismatch'):
            client.health(config)
        client.forget_session(config)
        client.register_session(config, server.server_port, 'wrong-credential', server.identity)
        with self.assertRaises(RuntimeError):
            client.health(config)
        self.assertTrue(client.health(first)['ok'])
        client.forget_session(first)

    def test_real_subprocess_bootstrap_is_ephemeral_and_apply_restarts_instance(self):
        # Probe before starting a child so restricted environments skip promptly.
        self.service()
        command = [sys.executable, str(ROOT / 'maica cli' / 'embedding_service.py')]
        config = dict(self.config, api_key='fake-provider-credential-not-for-embedding')
        process = EmbeddingProcess(command, self.store, config)
        self.addCleanup(process.close)
        self.assertTrue(client.health(config)['ok'])
        self.assertTrue(process.matches(self.store, config))
        self.assertNotIn('fake-provider-credential', repr(process.process.args))
        self.assertNotIn('api_key', process.vector_config)
        path = self.base / 'config.json'
        save_json(path, {'_runtime_embedding_handle': config['_runtime_embedding_handle'], 'language': 'en'})
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')), {'language': 'en'})
        config['language'] = 'zh'
        self.assertFalse(process.matches(self.store, config))
        process.close()
        with self.assertRaises(RuntimeError):
            client.health(config)
        second = EmbeddingProcess(command, self.store, config)
        self.addCleanup(second.close)
        self.assertEqual(client.health(config)['identity']['language'], 'zh')


if __name__ == '__main__':
    unittest.main()
