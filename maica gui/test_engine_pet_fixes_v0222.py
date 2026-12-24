# -*- coding: utf-8 -*-
"""Regression tests for v0.22.2 engine, sandbox, data-integrity, and pet fixes."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
import urllib.error
import uuid
import zipfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / 'maica cli'),
    str(ROOT / 'maica gui'),
    str(ROOT / 'monika desktop pet'),
]

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QIcon, QMouseEvent, QPixmap
from PySide6.QtWidgets import QApplication

APP = QApplication.instance() or QApplication([])


class GitIgnoreTests(unittest.TestCase):
    def test_wal_shm_and_temp_config_files_ignored(self):
        targets = [
            'maica cli/maica_cli.db-wal',
            'maica cli/maica_cli.db-shm',
            'maica cli/maica_cli.db-journal',
            'maica cli/config.json.tmp',
            'maica cli/config.json.broken-20260101-000000',
            'maica gui/test.db-wal',
            'maica gui/test.db-shm',
            'monika desktop pet/pet_config.json.tmp',
            'monika desktop pet/pet_state.json.tmp',
        ]
        # Isolated test runner copies files without .git; fall back to checking .gitignore text.
        if (ROOT / '.git').exists():
            for target in targets:
                res = subprocess.run(
                    ['git', 'check-ignore', '-q', target],
                    cwd=ROOT,
                    check=False,
                )
                self.assertEqual(res.returncode, 0, f'Expected ignored: {target}')
        else:
            text = (ROOT / '.gitignore').read_text(encoding='utf-8')
            for pattern in (
                'maica cli/*.db-wal',
                'maica cli/*.db-shm',
                'maica cli/config.json.tmp',
                'maica cli/config.json.broken-*',
                'maica gui/*.db-wal',
                'maica gui/*.db-shm',
                'monika desktop pet/pet_config.json.tmp',
                'monika desktop pet/pet_state.json.tmp',
            ):
                self.assertIn(pattern, text)


class SandboxFixesTests(unittest.TestCase):
    def test_system_lib_args_maps_lib64_symlink(self):
        import sandbox

        def fake_is_symlink(path_self):
            return str(path_self) in {'/lib', '/lib64'}

        def fake_realpath(mount):
            return '/usr/lib64' if mount == '/lib64' else '/usr/lib'

        with patch.object(Path, 'is_symlink', fake_is_symlink), \
             patch.object(sandbox.os.path, 'realpath', side_effect=fake_realpath):
            args = sandbox._system_lib_args()
        self.assertEqual(args, ['--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64'])

    def test_isolation_status_works_when_monotonic_under_30(self):
        import sandbox

        orig_status = sandbox._STATUS
        try:
            sandbox._STATUS = None
            probe = {
                'ok': True,
                'no_new_privs': True,
                'capabilities_dropped': True,
                'home_hidden': True,
                'clean_environment': True,
                'net_ns': 'net:[999999]',
            }
            with patch.object(sandbox.time, 'monotonic', return_value=5.0), \
                 patch.object(sandbox, '_run', return_value=probe) as run_mock, \
                 patch.object(sandbox.os, 'readlink', return_value='net:[1]'):
                status = sandbox.isolation_status()
            self.assertTrue(status['available'])
            run_mock.assert_called_once()
        finally:
            sandbox._STATUS = orig_status

    def test_permission_info_handles_invalid_roots(self):
        import sandbox

        with patch.object(sandbox, 'isolation_status', return_value={'available': True, 'backend': 'bubblewrap', 'error': ''}):
            info = sandbox.permission_info({'sandbox_root': '/tmp/../bad'})
            self.assertFalse(info['available'])
            self.assertEqual(info['writable_root'], '')
            self.assertEqual(info['readonly_roots'], [])
            self.assertIn('Parent traversal', info['error'])

            info_bad_list = sandbox.permission_info({
                'sandbox_root': str(Path(tempfile.gettempdir()) / 'maica-perm-ok'),
                'sandbox_readonly_allowlist': 'not-a-list',
            })
            self.assertFalse(info_bad_list['available'])
            self.assertIn('list', info_bad_list['error'])

    def test_invoke_mounts_only_needed_readonly_root(self):
        import sandbox

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / 'Monika'
            valid = base / 'valid'
            missing = base / 'missing'
            valid.mkdir()
            config = {
                'sandbox_root': str(root),
                'sandbox_readonly_allowlist': [str(missing), str(valid)],
            }
            audit_dir = base / 'audit'
            calls = []

            def fake_run(sroot, ro_list, req):
                calls.append((sroot, ro_list, req))
                return {'ok': True, 'path': req['args'].get('path', 'notes/a.txt'), 'content': 'ok'}

            with patch.dict(os.environ, {'MAICA_AUDIT_DIR': str(audit_dir)}), \
                 patch.object(sandbox, 'isolation_status', return_value={'available': True, 'backend': 'bubblewrap', 'error': ''}), \
                 patch.object(sandbox, '_run', side_effect=fake_run):
                sandbox.invoke(config, 'write_my_file', {'path': 'notes/a.txt', 'content': 'hi'})
                self.assertEqual(calls[-1][1], [])
                self.assertEqual(calls[-1][2]['mount'], '/sandbox')

                res = sandbox.invoke(config, 'read_user_file', {'path': str(valid / 'doc.txt')})
                self.assertEqual(calls[-1][1], [valid.resolve()])
                self.assertEqual(calls[-1][2]['mount'], '/readonly/0')
                self.assertEqual(res['resolved_path'], str(valid.resolve() / 'doc.txt'))


class ClientEngineVisionFixesTests(unittest.TestCase):
    def test_api_key_precedence_and_env_redaction(self):
        from client import OpenAICompatibleClient
        from text_utils import config_secrets

        with patch.dict(os.environ, {'MAICA_CLI_API_KEY': 'env-secret-12345'}):
            explicit = OpenAICompatibleClient({'api_key': 'cfg-secret-99999'})
            self.assertEqual(explicit._headers()['Authorization'], 'Bearer cfg-secret-99999')

            blocked = OpenAICompatibleClient({'api_key': '', '_allow_env_api_key': False, 'api_key_required': False})
            self.assertNotIn('Authorization', blocked._headers())

            fallback = OpenAICompatibleClient({'api_key': ''})
            self.assertEqual(fallback._headers()['Authorization'], 'Bearer env-secret-12345')

            self.assertIn('env-secret-12345', config_secrets({'api_key': 'cfg-secret-99999'}))

            exc = urllib.error.HTTPError(
                'https://example.invalid', 401, 'Unauthorized', {},
                io.BytesIO(b'bad key env-secret-12345'),
            )
            err = blocked._http_error(exc, {'messages': []})
            self.assertNotIn('env-secret-12345', str(err))

    def test_client_guards_malformed_choices(self):
        from client import IncompleteResponse, OpenAICompatibleClient

        client = OpenAICompatibleClient({'api_base': 'https://example.invalid/v1', 'api_key': 'k'})
        with patch.object(client, '_request', return_value={'choices': ['bad']}):
            with self.assertRaises(IncompleteResponse):
                client.chat_with_usage([{'role': 'user', 'content': 'hi'}])
            with self.assertRaises(IncompleteResponse):
                client.complete_with_tools([{'role': 'user', 'content': 'hi'}])
        with patch.object(client, '_request', return_value={'choices': [{'finish_reason': 'stop', 'message': 'not-dict'}]}):
            out = client.chat_with_usage([{'role': 'user', 'content': 'hi'}])
            self.assertEqual(out['content'], '')

    def test_resolve_llm_provider_defaults_unified_and_blocks_env_leak(self):
        from engine import MaicaEngine, resolve_llm_provider

        cfg = {
            'api_base': 'https://main.invalid/v1',
            'api_key': 'main-key',
            'model': 'main-model',
            'agent_api_base': 'https://agent.invalid/v1',
            'agent_api_key': '',
            'agent_model': 'agent-model',
        }
        self.assertEqual(resolve_llm_provider(cfg, 'agent')['model'], 'main-model')
        with tempfile.TemporaryDirectory() as tmp:
            eng = MaicaEngine(
                config={**cfg, 'llm_call_mode': 'split', 'auto_backup_enabled': False},
                db_path=Path(tmp) / 'e.db',
            )
            self.addCleanup(eng.close)
            agent_client = eng._resolve_agent_client()
            self.assertFalse(agent_client.config['_allow_env_api_key'])

    def test_screen_vision_keyless_cancel_and_powershell_escape(self):
        import screen_vision
        from runtime_events import CancellationToken, TurnCancelled

        captured = []

        def fake_run(cmd, **_kwargs):
            ps_path = Path(cmd[-1])
            captured.append(ps_path.read_text(encoding='utf-8'))

        with patch.object(screen_vision, '_run', side_effect=fake_run):
            screen_vision._capture_windows(Path(r"C:\Users\O'Brien\out.png"))
        self.assertEqual(len(captured), 1)
        self.assertIn("$bmp.Save('C:\\Users\\O''Brien\\out.png'", captured[0])

        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / 'cap.png'
            img.write_bytes(b'\x89PNG')
            with patch.object(screen_vision, 'capture_active_window', return_value=img), \
                 patch('client.OpenAICompatibleClient.chat_with_usage', return_value={'content': 'coding'}):
                res = screen_vision.describe_screen({
                    'api_base': 'http://localhost:11434/v1',
                    'api_key_required': False,
                })
            self.assertTrue(res['ok'])
            self.assertEqual(res['description'], 'coding')

            img2 = Path(tmp) / 'cap2.png'
            img2.write_bytes(b'\x89PNG')
            token = CancellationToken()
            with patch.object(screen_vision, 'capture_active_window', return_value=img2), \
                 patch('client.OpenAICompatibleClient.chat_with_usage', side_effect=TurnCancelled('stop')):
                with self.assertRaises(TurnCancelled):
                    screen_vision.describe_screen({'api_key': 'k'}, cancel_token=token)

    def test_engine_propagates_cancel_and_records_agent_model(self):
        from engine import MaicaEngine
        from runtime_events import TurnCancelled

        with tempfile.TemporaryDirectory() as tmp:
            eng = MaicaEngine(
                config={
                    'api_key_required': False,
                    'auto_backup_enabled': False,
                    'jsonl_logs_enabled': False,
                    'metadata_extract_enabled': True,
                    'language_enforce_rewrite': True,
                    'max_tokens': 1200,
                    'language': 'en',
                },
                db_path=Path(tmp) / 'e.db',
            )
            self.addCleanup(eng.close)
            with patch.object(eng, '_call_aux', side_effect=TurnCancelled('stop')):
                with self.assertRaises(TurnCancelled):
                    eng._extract_metadata_if_needed({'text': 'hello', 'emotion': 'neutral', 'action': {}})
                with self.assertRaises(TurnCancelled):
                    eng._enforce_reply_language('这是一句需要重写的中文回复。')

            seen_overrides = []

            def fake_aux(messages, source, overrides=None):
                seen_overrides.append(overrides)
                return 'This is rewritten English.'

            with patch.object(eng, '_call_aux', side_effect=fake_aux):
                eng._enforce_reply_language('这是一句需要重写的中文回复。')
            self.assertEqual(seen_overrides[0]['max_tokens'], 1200)

            class ModelAgentClient:
                def complete_with_tools(self, messages, tools=None, overrides=None):
                    return {
                        'message': {'role': 'assistant', 'content': 'Hi!'},
                        'usage': {'prompt_tokens': 3, 'completion_tokens': 2, 'total_tokens': 5},
                        'model': 'actual-agent-model',
                        'complete': True,
                    }

            eng.config['agent_tools_enabled'] = True
            eng.config['mfocus_mode'] = 'rule'
            eng.config['mtrigger_mode'] = 'rule'
            eng.config['style_enabled'] = False
            eng.config['metadata_extract_enabled'] = False
            eng._agent_client_override = ModelAgentClient()
            res = eng.chat('hello')
            self.assertTrue(res['ok'])
            rows = eng.store.conn.execute("SELECT source, model FROM token_usage WHERE source='chat_agent'").fetchall()
            self.assertEqual([(r['source'], r['model']) for r in rows], [('chat_agent', 'actual-agent-model')])


class DatabaseRuntimeFixesTests(unittest.TestCase):
    def test_dead_thread_connections_pruned_and_close_current_thread(self):
        from store import Store

        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / 'leak.db')
            self.addCleanup(store.close)
            _ = store.conn
            threads = []
            for _ in range(5):
                t = threading.Thread(target=lambda: store.conn.execute('SELECT 1').fetchone())
                t.start()
                threads.append(t)
            for t in threads:
                t.join(timeout=5)
            # Access conn from main thread to trigger pruning.
            _ = store.conn.execute('SELECT 1').fetchone()
            self.assertEqual(len(store._connections), 1)
            self.assertEqual(len(store._thread_connections), 1)

            def open_and_close():
                _ = store.conn.execute('SELECT 1').fetchone()
                store.close_current_thread()

            t2 = threading.Thread(target=open_and_close)
            t2.start()
            t2.join(timeout=5)
            self.assertEqual(len(store._connections), 1)


class ResponseFixesTests(unittest.TestCase):
    def test_parse_assistant_response_does_not_scrape_inline_json(self):
        from response import parse_assistant_response

        prose = '[smile] Put {"text": "hello"} in your config.'
        parsed = parse_assistant_response(prose)
        self.assertEqual(parsed['emotion'], 'smile')
        self.assertIn('Put {"text": "hello"} in your config.', parsed['text'])

        meta = parse_assistant_response('{"emotion": "shy", "action": {"type": "none"}}')
        self.assertEqual(meta['emotion'], 'shy')
        self.assertEqual(meta['action'], {'type': 'none'})

        non_envelope = parse_assistant_response('{"host": "localhost"}')
        self.assertEqual(non_envelope['text'], '{"host": "localhost"}')

        empty_text_with_marker = parse_assistant_response('{"text": "", "emotion": "gentle"}')
        self.assertEqual(empty_text_with_marker['emotion'], 'gentle')

    def test_limit_dialogue_sentences_preserves_spaces_decimals_ellipses(self):
        from response import limit_dialogue_sentences

        self.assertEqual(
            limit_dialogue_sentences('Good morning! Missed you. How did you sleep?', 2),
            'Good morning! Missed you.',
        )
        self.assertEqual(
            limit_dialogue_sentences('Wait... check v0.20.11 in config.json! Dr. Smith paid $3.14. Extra.', 2),
            'Wait... check v0.20.11 in config.json! Dr. Smith paid $3.14.',
        )
        self.assertEqual(
            limit_dialogue_sentences('你好呀。今天过得怎么样？明天见！', 2),
            '你好呀。今天过得怎么样？',
        )


class PromptSpireEvalFixesTests(unittest.TestCase):
    def test_mfocus_keeps_headers_attached_and_labels_accurately(self):
        from mfocus import build_mfocus_context
        from store import Store

        class FakeClient:
            def chat(self, messages, overrides):
                items = json.loads(messages[-1]['content'])['items']
                return json.dumps({'items': [{'id': row['id'], 'text': 'Translated item.'} for row in items]})

        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / 'm.db')
            self.addCleanup(store.close)
            store.add_memory('考试很忙')
            store.add_summary('最近要考试')
            cfg = {'language': 'en', 'style_enabled': False, 'monika_lens_enabled': False}
            with patch('mfocus.build_sfe_facts', return_value=['这是一条事实']):
                text, _meta = build_mfocus_context(store, cfg, '考试', FakeClient())
            lines = text.splitlines()
            self.assertIn('Stable local facts:', lines)
            header_idx = lines.index('Stable local facts:')
            self.assertIn('Translated fact:', lines[header_idx + 1])
            self.assertIn('Translated memory:', lines[0])
            self.assertTrue(any(line.startswith('Translated summary:') for line in lines))

    def test_spire_topics_english_and_zero_values(self):
        from spire_topics import choose_spire_topic
        from store import Store

        class LowRNG:
            def random(self):
                return 0.0

            def choice(self, seq):
                return seq[0]

        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / 's.db')
            self.addCleanup(store.close)
            cfg = {
                'language': 'en',
                'idle_self_actions_enabled': True,
                'agent_tools_enabled': True,
                'file_tools_enabled': True,
                'idle_self_action_probability': 0.0,
                'spire_wikipedia_enabled': True,
                'spire_wikipedia_probability': 0.0,
                'spire_reflective_probability': 0.0,
                'spire_recent_topic_window': 0,
            }
            with patch('spire_topics._fetch_wiki', side_effect=AssertionError('wiki should not be called')):
                topic = choose_spire_topic(store, cfg, '', rng=LowRNG())
            self.assertEqual(topic['mode'], 'daily')
            self.assertTrue(topic['hint'].isascii())

    def test_context_translation_source_id_fallback(self):
        from context_translation import translate_context_items
        from store import Store

        class Client:
            def chat(self, messages, overrides):
                item = json.loads(messages[-1]['content'])['items'][0]
                return json.dumps({'items': [{'id': item['id'], 'text': '你好。'}]})

        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / 't.db')
            self.addCleanup(store.close)
            items = [{'source_kind': 'memory', 'id': 42, 'text': 'Hello world.'}]
            out, _ = translate_context_items(store, Client(), {'language': 'zh'}, items)
            self.assertEqual(out[0]['target_text'], '你好。')
            self.assertEqual(store.get_translation('memory', 42, 'Hello world.', 'zh'), '你好。')

    def test_image_attachments_and_run_eval_safety(self):
        from image_attachments import ImageAttachment, attach_to_messages, image_user_text
        from eval import run_eval

        self.assertIn('附图', image_user_text('', 1, 'zh-CN'))
        img = ImageAttachment(data=b'\xff\xd8\xff\x00\xff\xd9', width=10, height=10)
        msgs = attach_to_messages([{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'hi'}], (img,), 'zh-CN')
        self.assertIn('本轮附图', msgs[1]['content'])

        with patch('config_io.load_json', return_value={
            'agent_tools_enabled': True,
            'file_tools_enabled': True,
            'vision_enabled': True,
        }):
            cfg = run_eval.build_base_config(offline=False)
        self.assertFalse(cfg['agent_tools_enabled'])
        self.assertFalse(cfg['file_tools_enabled'])
        self.assertFalse(cfg['vision_enabled'])


class DataAndConfigFixesTests(unittest.TestCase):
    def test_store_validation_language_and_invalidation(self):
        from store import Store

        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / 'd.db')
            self.addCleanup(store.close)
            with self.assertRaises(ValueError):
                store.set_affection(float('nan'))
            with self.assertRaises(ValueError):
                store.set_affection(float('inf'))

            mid = store.add_memory('Hello there')
            self.assertTrue(store.update_memory_text(mid, '现在是中文记忆了'))
            self.assertEqual(store.conn.execute('SELECT language FROM memories WHERE id=?', (mid,)).fetchone()[0], 'zh')

            fid = store.add_fact('Likes tea')
            self.assertTrue(store.update_fact_text(fid, '喜欢喝绿茶'))
            self.assertEqual(store.conn.execute('SELECT language FROM facts WHERE id=?', (fid,)).fetchone()[0], 'zh')

            s0 = store.database_state()
            store.clear_facts()
            s1 = store.database_state()
            self.assertGreater(s1['revision'], s0['revision'])
            self.assertNotEqual(s0['epoch'], s1['epoch'])
            store.clear_events()
            s2 = store.database_state()
            self.assertNotEqual(s1['epoch'], s2['epoch'])
            store.clear_memories()
            s3 = store.database_state()
            self.assertNotEqual(s2['epoch'], s3['epoch'])

    def test_data_portability_replace_clears_usage_and_rejects_bad_legacy(self):
        import data_portability as dp
        from store import Store

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = Store(base / 'src.db')
            dst = Store(base / 'dst.db')
            self.addCleanup(src.close)
            self.addCleanup(dst.close)
            src.add_memory('Imported memory')
            dst.add_token_usage('chat', 'm', 10, 5, 15)
            pkg = base / 'export.zip'
            dp.export_user_data(src, pkg)
            dp.import_user_data(dst, pkg, replace=True, replacement_confirmed=True)
            self.assertEqual(dst.token_usage_summary()['calls'], 0)

            bad_zip = base / 'bad_legacy.zip'
            with zipfile.ZipFile(bad_zip, 'w') as zf:
                zf.writestr('manifest.json', json.dumps({'format': dp.FORMAT, 'version': 1}))
                zf.writestr('user_data.json', '[]')
            with self.assertRaises(ValueError):
                dp.preview_user_data(bad_zip, dst)

            oversized = base / 'oversized.zip'
            with zipfile.ZipFile(oversized, 'w') as zf:
                zf.writestr('manifest.json', json.dumps({'format': dp.FORMAT, 'version': 1}))
                zf.writestr('user_data.json', '{}')
            with zipfile.ZipFile(oversized, 'r') as zf:
                with self.assertRaises(ValueError):
                    dp._read_member_bytes(zf, 'user_data.json', 1)

    def test_config_io_deepcopy_and_quarantine_non_dict(self):
        import config_io

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            default = {'nested': ['a']}
            missing = base / 'missing.json'
            loaded = config_io.load_json(missing, default)
            loaded['nested'].append('b')
            self.assertEqual(default['nested'], ['a'])

            arr = base / 'array.json'
            arr.write_text('[]', encoding='utf-8')
            recovered = config_io.load_json(arr, default)
            self.assertEqual(recovered, {'nested': ['a']})
            self.assertFalse(arr.exists())
            self.assertTrue(list(base.glob('array.json.broken-*')))

            nested_out = base / 'sub' / 'cfg.json'
            config_io.save_json(nested_out, {'ok': True})
            self.assertTrue(nested_out.exists())


class PetFixesTests(unittest.TestCase):
    def test_pet_link_clears_expected_turn_and_disconnect_state(self):
        from pet_link import PetLinkClient, PetLinkServer

        name = 'maica-v0222-' + uuid.uuid4().hex
        server = PetLinkServer(name=name)
        client = PetLinkClient(name=name)
        states = []
        client.connected_changed.connect(states.append)
        server.requested.connect(lambda: setattr(server, 'expected_turn', 'turn-1'))
        client.set_enabled(True)
        deadline = time.monotonic() + 2
        while True not in states and time.monotonic() < deadline:
            APP.processEvents()
        self.assertIn(True, states)
        client.request()
        deadline = time.monotonic() + 2
        while server.expected_turn != 'turn-1' and time.monotonic() < deadline:
            APP.processEvents()
        self.assertEqual(server.expected_turn, 'turn-1')
        server.close()
        deadline = time.monotonic() + 2
        while client.enabled and time.monotonic() < deadline:
            APP.processEvents()
        self.assertFalse(client.enabled)
        self.assertEqual(server.expected_turn, '')
        self.assertFalse(states[-1])
        client.close()

    def test_pet_window_timers_position_double_click_wrap_and_save_dir(self):
        import monika_pet as pet

        class Assets:
            _avatars = {name: None for name in pet.EXPRESSIONS}
            def __init__(self, *_):
                pass
            def compose(self, *_):
                return QPixmap(20, 20)
            def icon(self):
                return QIcon()

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg_path = base / 'nested' / 'pet_config.json'
            state_path = base / 'nested' / 'pet_state.json'
            with patch.object(pet, 'CONFIG_PATH', cfg_path), \
                 patch.object(pet, 'STATE_PATH', state_path), \
                 patch.object(pet, 'PetAssets', Assets), \
                 patch.object(pet.PetWindow, 'setup_tray'), \
                 patch.object(pet, 'install_kwin_keep_above_rule'):
                window = pet.PetWindow()
                self.assertTrue(cfg_path.exists())
                window.move(123, 234)
                window.close()
                self.assertFalse(window.frame_timer.isActive())
                self.assertFalse(window.logic_timer.isActive())
                saved = json.loads(state_path.read_text(encoding='utf-8'))
                self.assertEqual(saved['window_x'], str(window.x()))
                self.assertEqual(saved['window_y'], str(window.y()))

                window.show_normal()
                self.assertTrue(window.frame_timer.isActive())
                self.assertTrue(window.logic_timer.isActive())

                pos = QPointF(10, 10)
                dbl = QMouseEvent(QEvent.Type.MouseButtonDblClick, pos, pos, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
                rel = QMouseEvent(QEvent.Type.MouseButtonRelease, pos, pos, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
                window.mouseDoubleClickEvent(dbl)
                window.mouseReleaseEvent(rel)
                self.assertIn('blushing', window.bubble_text)

                wrapped = window.wrap_text('Line1\nLine2\nsuperlongtokenwithnospaces', 8)
                self.assertEqual(wrapped[0], 'Line1')
                self.assertEqual(wrapped[1], 'Line2')
                self.assertTrue(all(len(line) <= 8 for line in wrapped[2:]))
                window.close()


if __name__ == '__main__':
    unittest.main()
