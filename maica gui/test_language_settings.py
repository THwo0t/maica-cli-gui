"""Synthetic bilingual, zero-value, dataset and offline pet regressions."""
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'maica cli'))
sys.path.insert(0, str(ROOT / 'monika desktop pet'))
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import QImage, QPixmap, QIcon
from PySide6.QtCore import QRect
from store import Store
from context_translation import translate_context_items
from mfocus import build_mfocus_context
from example_bank import select_examples, format_examples_for_prompt
from style import StyleStore

APP = QApplication.instance() or QApplication([])


class LanguageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root / 'test.db')

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_single_batch_all_sources_then_cache(self):
        self.store.add_memory('考试很忙')
        self.store.add_summary('最近要考试')
        calls = []
        class Client:
            def chat(self, messages, overrides):
                items = json.loads(messages[-1]['content'])['items']
                calls.append(items)
                return json.dumps({'items': [{'id': row['id'], 'text': 'The user is preparing for an exam.'} for row in items]})
        config = {'language': 'en', 'style_enabled': False, 'monika_lens_enabled': False}
        with patch('mfocus.build_sfe_facts', return_value=['这是一条事实']):
            first, meta = build_mfocus_context(self.store, config, '考试', Client())
            second, cached = build_mfocus_context(self.store, config, '考试', Client())
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(calls[0]), 3)
        self.assertEqual(meta['context_translation']['translated'], 3)
        self.assertEqual(cached['context_translation']['cache_hits'], 3)
        self.assertIn('Translated memory', first)

    def test_chinese_translation_failure_and_budget(self):
        items = [{'source_kind': 'memory', 'source_id': n, 'text': 'An English memory.'} for n in range(3)]
        class Client:
            def chat(self, *_):
                raise RuntimeError('simulated private upstream details')
        output, meta = translate_context_items(self.store, Client(), {'language': 'zh', 'context_translation_max_items': 1}, items)
        self.assertEqual(output, [])
        self.assertEqual(meta['api_calls'], 1)
        self.assertEqual(meta['budget_skipped'], 2)
        self.assertEqual(meta['skipped'], 3)
        self.assertNotIn('private', str(meta))

    def test_chinese_batch_and_cache(self):
        items = [{'source_kind': 'memory', 'source_id': 1, 'text': 'The exam is tomorrow.'}]
        calls = []
        class Client:
            def chat(self, messages, overrides):
                calls.append(messages)
                item = json.loads(messages[-1]['content'])['items'][0]
                return json.dumps({'items': [{'id': item['id'], 'text': '明天有考试。'}]})
        for _ in range(2):
            rows, _meta = translate_context_items(self.store, Client(), {'language': 'zh'}, items)
            self.assertEqual(rows[0]['target_text'], '明天有考试。')
        self.assertEqual(len(calls), 1)

    def test_disabled_mfocus_does_not_read_store(self):
        self.assertEqual(build_mfocus_context(None, {'mfocus_enabled': False}, 'hello')[0], '')

    def test_disabled_examples_never_retrieve(self):
        with patch('example_bank._vector_candidates', side_effect=AssertionError('retrieval is disabled')):
            for config in ({'example_bank_limit': 0}, {'example_limit': 0}, {'example_bank_weight': 0}):
                self.assertEqual(select_examples('hi', {}, self.store, config), [])

    def test_weight_changes_direction_not_ranking(self):
        example = {'language': 'en', 'user': 'Hello', 'assistant': 'Hello, welcome back.', 'quality': 5, 'category': 'greeting'}
        with patch('example_bank._vector_candidates', return_value=([], 'lexical', '')), patch('example_bank.load_dialogue_examples', return_value=[example]):
            scores = []
            for weight in (.2, 1, 2):
                chosen = select_examples('Hello', {'category': 'greeting'}, self.store,
                                         {'language': 'en', 'example_bank_weight': weight, 'example_bank_min_score': 0})
                scores.append(chosen[0]['score'])
            self.assertEqual(len(set(scores)), 1)
        self.assertIn('Weak', format_examples_for_prompt([example], 'en', .2))
        self.assertIn('Stronger', format_examples_for_prompt([example], 'en', 2))
        self.assertEqual(format_examples_for_prompt([example], 'en', 0), '')

    def test_unknown_or_cross_language_bank_rows_are_skipped(self):
        rows = [{'user': 'hi', 'assistant': '...', 'quality': 5}, {'user': 'hi', 'assistant': '你好呀', 'quality': 5}]
        with patch('example_bank._vector_candidates', return_value=(rows, 'vector', '')):
            self.assertEqual(select_examples('hi', {}, self.store, {'language': 'en', 'example_bank_min_score': 0}), [])

    def test_style_both_formats_published_schema_and_stats(self):
        path = self.root / 'style.db'
        conn = sqlite3.connect(path)
        conn.execute('CREATE TABLE style_examples(id INTEGER PRIMARY KEY, source_file TEXT NOT NULL, source_id TEXT, language TEXT, category TEXT, emotion TEXT, user_text TEXT NOT NULL, assistant_text TEXT NOT NULL, raw_assistant TEXT NOT NULL, length INTEGER, tags TEXT, created_at TEXT NOT NULL)')
        conn.close()
        source = self.root / 'input.jsonl'
        source.write_text('\n'.join(json.dumps(item) for item in [
            {'messages': [{'role': 'user', 'content': 'hello'}, {'role': 'assistant', 'content': 'Hello there.'}]},
            {'conversations': [{'from': 'human', 'value': '你好'}, {'from': 'gpt', 'value': '[微笑]你好呀。'}]},
        ]), encoding='utf-8')
        db = StyleStore(path)
        try:
            self.assertEqual(db.import_jsonl_file(source)['imported'], 2)
            self.assertEqual(db.import_jsonl_file(source)['imported'], 0)
            self.assertEqual(db.stats()['languages'], {'en': 1, 'zh': 1})
            self.assertEqual(len(db.search('hello', language='en', max_length=50)), 1)
            self.assertEqual(db.search('hello', limit=0), [])
        finally:
            db.close()

    def test_gui_zero_settings_survive_render(self):
        from gui_app import SettingsDialog
        owner = QWidget()
        dialog = SettingsDialog(owner)
        dialog.render({'temperature': 0, 'top_p': 0, 'example_bank_limit': 0, 'example_bank_min_score': 0, 'example_bank_weight': 0})
        for name in ('temperature', 'top_p', 'example_bank_limit', 'example_bank_min_score', 'example_bank_weight'):
            self.assertEqual(getattr(dialog, name).value(), 0, name)
        dialog.close()


class PetTests(unittest.TestCase):
    def test_offline_pet_never_imports_or_creates_engine(self):
        import monika_pet as pet
        self.assertNotIn('MaicaEngine', vars(pet))
        class Assets:
            _avatars = {name: None for name in pet.EXPRESSIONS}
            def __init__(self, *_): pass
            def compose(self, *_): return QPixmap(20, 20)
            def icon(self): return QIcon()
        with tempfile.TemporaryDirectory() as tmp, patch.object(pet, 'CONFIG_PATH', Path(tmp) / 'pet.json'), patch.object(pet, 'STATE_PATH', Path(tmp) / 'state.json'), patch.object(pet, 'PetAssets', Assets), patch.object(pet.PetWindow, 'setup_tray'), patch.object(pet, 'install_kwin_keep_above_rule', side_effect=AssertionError('implicit KWin write')):
            window = pet.PetWindow()
            self.assertIsNone(window.link)
            self.assertIsNone(window.brain)
            window.interact_click()
            window.say_idle_line()
            window.logic_tick()
            self.assertGreater(len(window.wrap_text('这是一个非常长的中文句子需要正确分行' * 5, 10)), 1)
            window.close()

    def test_alpha_and_explicit_local_link(self):
        import monika_pet as pet
        image = QImage(10, 10, QImage.Format.Format_RGBA8888)
        image.fill(0)
        image.setPixelColor(5, 5, 'red')
        self.assertEqual(pet.alpha_bounding_rect(image, 0), QRect(5, 5, 1, 1))
        from pet_link import PetLinkServer, PetLinkClient
        name = 'maica-test-' + uuid.uuid4().hex
        server = PetLinkServer(name=name)
        client = PetLinkClient(name=name)
        lines = []
        client.said.connect(lambda text, emotion: lines.append(text))
        server.requested.connect(lambda: server.complete({'ok': True, 'text': 'Test reply', 'emotion': 'smile'}))
        client.request()
        self.assertFalse(lines)
        client.set_enabled(True)
        deadline = time.monotonic() + 2
        while client.socket.state().name != 'ConnectedState' and time.monotonic() < deadline:
            APP.processEvents()
        client.request()
        while not lines and time.monotonic() < deadline:
            APP.processEvents()
        self.assertEqual(lines, ['Test reply'])
        client.close()
        server.close()


if __name__ == '__main__':
    unittest.main()
