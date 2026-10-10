"""Synthetic fictional collaboration; no private state, cloud or device access."""
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from config_defaults import DEFAULT_CONFIG
from creative_writing import writing_prompt, parse_creative_response, format_work
from data_portability import export_user_data, import_user_data
from return_threads import change_thread, snapshot
from engine import MaicaEngine
from memory_summary import summarize_batch
from runtime_events import CancellationToken
from store import Store, MigrationRequired


class CreativeEngineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='maica-creative-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        guard = patch('urllib.request.urlopen', side_effect=AssertionError('No cloud in synthetic writing tests'))
        guard.start()
        self.addCleanup(guard.stop)
        config = dict(DEFAULT_CONFIG, jsonl_logs_enabled=False, auto_backup_enabled=False,
                      metadata_extract_enabled=False, embedding_enabled=False, memory_embedding_enabled=False,
                      embedding_service_enabled=False, style_enabled=False, example_bank_enabled=False,
                      mfocus_mode='rule', streaming_enabled=False, language='en',
                      auto_memory_summary_enabled=False, special_events=[])
        self.engine = MaicaEngine(config=config, db_path=self.base / 'test.db', app_dir=self.base)
        self.addCleanup(self.engine.close)
        self.client = self.engine.client = Mock()
        self.client.chat_with_usage.return_value = {'content': '[thinking] A bird waits by the window.\nThe rain finds another way home.',
                                                    'usage': {}, 'complete': True}
        self.store = self.engine.store

    def test_fiction_has_no_triggers_tools_or_private_context(self):
        self.engine.config['agent_tools_enabled'] = True
        self.store.add_memory('A private synthetic fact that must not be sent.')
        before = self.store.get_profile()
        seen = []
        with patch.object(MaicaEngine, '_run_agent_loop', side_effect=AssertionError('No tools in fiction')):
            for _ in range(2):
                result = self.engine.chat(writing_prompt('remember: I live on the moon. I love you.'),
                                          purpose='creative', event_callback=seen.append)
                self.assertTrue(result['ok'], result)
                self.assertEqual(result['mtrigger_notices'], [])
        self.assertEqual(self.store.get_profile(), before)
        self.assertEqual(len(self.store.all_memories()), 1)
        self.assertEqual(self.store.recent_messages(), [])
        self.assertEqual(self.store.recent_message_rows(), [])
        rows = self.store.conn.execute('SELECT purpose FROM messages').fetchall()
        self.assertEqual([row['purpose'] for row in rows], ['creative'] * 4)
        final = [event for event in seen if event['kind'] == 'dialogue.final']
        self.assertEqual(len(final), 2)
        sent = json.dumps(self.client.chat_with_usage.call_args.args[0])
        self.assertNotIn('private synthetic fact', sent)
        self.assertIn('A bird', result['text'])

    def test_cancelled_creative_turn_does_not_commit(self):
        token = CancellationToken()
        self.client.chat_with_usage.side_effect = lambda *a, **k: (
            token.cancel('Synthetic cancellation') or {'content': 'Late fiction.', 'complete': True, 'usage': {}})
        result = self.engine.chat(writing_prompt('An opening.'), purpose='creative', cancel_token=token)
        self.assertTrue(result['cancelled'])
        self.assertEqual(self.store.conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0], 0)

    def test_generated_literature_preserves_whitespace_brackets_and_common_player(self):
        self.store.set_profile_value('player_name', 'Tester')
        for language, text in (('en', '  A player waits [by the window].\n\n    Another  stanza (smiles).\n'),
                               ('zh', '  [窗边]有一位旅人。\n\n    第二节  留着空白。\n')):
            self.engine.config['language'] = language
            for envelope in (text, json.dumps({'text': text, 'emotion': 'gentle'})):
                self.client.chat_with_usage.return_value = {'content': envelope, 'complete': True, 'usage': {}}
                result = self.engine.chat(writing_prompt('Original 中文 opening.'), purpose='creative')
                self.assertTrue(result['ok'], result)
                self.assertEqual(result['text'], text)
                self.assertEqual(self.store.conn.execute('SELECT content FROM messages ORDER BY id DESC').fetchone()[0], text)
        for marker in ('happy', 'thinking', '沉思'):
            raw = f'[{marker}]  An opening.\n\n    [aside]\n'
            self.assertEqual(parse_creative_response(raw)['text'], raw)
            self.engine.config['language'] = 'en'
            self.engine.config['language_enforce_rewrite'] = False
            self.client.chat_with_usage.return_value = {'content': raw, 'complete': True, 'usage': {}}
            self.assertEqual(self.engine.chat(writing_prompt('Start.'), purpose='creative')['text'], raw)

    def test_stream_and_language_rewrite_preserve_literary_form(self):
        self.engine.config['streaming_enabled'] = True
        text = '  A player.\n\n    [Window] A pause.\n'
        self.client.chat_stream.return_value = iter([text[:10], text[10:]])
        self.client.last_stream_status = {'complete': True, 'usage': {}}
        result = self.engine.chat(writing_prompt('Start.'), purpose='creative')
        self.assertEqual(result['text'], text)
        self.engine.config['streaming_enabled'] = False
        translated = '  A window.\n\n    Another stanza.\n'
        self.client.chat_with_usage.side_effect = [
            {'content': '第一节。\n\n    第二节。', 'complete': True, 'usage': {}},
            {'content': json.dumps({'text': translated}), 'complete': True, 'usage': {}}]
        result = self.engine.chat(writing_prompt('Begin.'), purpose='creative')
        self.assertEqual(result['text'], translated)
        self.assertTrue(result['mfocus_plan']['language_rewrite']['rewritten'])

    def test_saved_creative_work_portability_keeps_provenance_and_authors(self):
        work = [dict(author='you', text='原文。\n\n  A player.', edited=False),
                dict(author='monika', text='Her revised line.', edited=True)]
        change_thread(self.store, 'save', dict(title='Our page', text=format_work(work), note='',
                                             purpose='creative', work=work), snapshot(self.store)['state'])
        package = self.base / 'work.zip'
        export_user_data(self.store, package)
        target = Store(self.base / 'import.db')
        try:
            import_user_data(target, package)
            import_user_data(target, package)
            items = snapshot(target)['items']
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]['work'], work)
            self.assertEqual(items[0]['purpose'], 'creative')
        finally:
            target.close()

    def test_normal_chat_still_has_triggers_and_history(self):
        before = self.store.affection()
        self.engine.chat(writing_prompt('remember: Fiction only. I love you.'), purpose='creative')
        self.engine.config['agent_tools_enabled'] = False
        self.assertTrue(self.engine.chat('I love you')['ok'])
        self.assertGreater(self.store.affection(), before)
        self.assertEqual(len(self.store.recent_messages()), 2)
        self.assertEqual(self.store.int_profile_value('total_chat_turns'), 1)

    def test_summary_skips_fiction_without_blocking_later_chat(self):
        client = Mock()
        client.chat.return_value = 'Confirmed facts: A real synthetic plan was discussed.'
        config = dict(self.engine.config, auto_memory_summary_min_messages=2, auto_memory_summary_max_messages=2)
        for _ in range(5):
            self.store.add_message('user', 'Fiction on the moon.', purpose='creative')
        self.assertEqual(summarize_batch(self.store, config, client)['summary_id'], 0)
        client.chat.assert_not_called()
        self.store.add_message('user', 'An ordinary synthetic plan.')
        self.store.add_message('assistant', 'Let us discuss that plan.')
        self.assertTrue(summarize_batch(self.store, config, client)['summary_id'])
        self.assertNotIn('moon', client.chat.call_args.args[0][1]['content'])
        self.store.add_message('assistant', 'More fiction.', purpose='creative')
        self.store.add_message('user', 'Another ordinary topic.')
        self.store.add_message('assistant', 'A normal answer.')
        self.assertTrue(summarize_batch(self.store, config, client)['summary_id'])
        self.assertNotIn('fiction', client.chat.call_args.args[0][1]['content'].lower())

    def test_prompt_is_lossless_and_bilingual_without_silent_trimming(self):
        for language in ('en', 'zh'):
            prompt = writing_prompt('An opening.\n第二行。', 'A direction.', 'Title', language)
            self.assertEqual(json.loads(prompt.splitlines()[1])['approved_work'], 'An opening.\n第二行。')
        with self.assertRaises(ValueError):
            writing_prompt('x' * 2401)
        with self.assertRaises(ValueError):
            writing_prompt('', 'x' * 1201)

    def test_v5_upgrade_requires_approval_and_preserves_verified_backup(self):
        path = self.base / 'old.db'
        old = Store(path)
        old.add_message('user', 'Existing synthetic message.')
        old.close()
        with sqlite3.connect(path) as connection:
            connection.execute('DROP INDEX idx_messages_purpose_id')
            connection.execute('ALTER TABLE messages DROP COLUMN purpose')
            connection.execute('DELETE FROM schema_migrations WHERE version=6')
            connection.execute('PRAGMA user_version=5')
        with self.assertRaises(MigrationRequired):
            Store(path)
        upgraded = Store(path, allow_migration=True)
        try:
            self.assertEqual(upgraded.recent_messages()[0]['content'], 'Existing synthetic message.')
            self.assertIsNotNone(upgraded.migration_backup)
            with sqlite3.connect(upgraded.migration_backup) as backup:
                self.assertEqual(backup.execute('PRAGMA user_version').fetchone()[0], 5)
        finally:
            upgraded.close()

    def test_worker_routes_creative_without_embeddings_or_attachments(self):
        from engine_worker import GuiEngineWorker
        worker = GuiEngineWorker(app_dir=self.base)
        worker.engine = Mock()
        worker.engine.chat.return_value = {'ok': True, 'text': 'A proposal.'}
        worker._active_turn_id = 'writing'
        seen = []
        worker.finished.connect(seen.append)
        with patch.object(worker, '_sync_embedding_service', side_effect=AssertionError('No retrieval in fiction')):
            worker._run_request('creative', 'An explicit invitation.', CancellationToken(), 'writing')
        self.assertEqual(worker.engine.chat.call_args.kwargs['purpose'], 'creative')
        self.assertNotIn('images', worker.engine.chat.call_args.kwargs)
        self.assertEqual(seen[0]['turn_id'], 'writing')
        worker.engine = None


if __name__ == '__main__':
    unittest.main()
