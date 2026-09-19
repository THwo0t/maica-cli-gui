# -*- coding: utf-8 -*-
"""Deterministic failure, cancellation, summary and session regression tests."""
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from client import OpenAICompatibleClient, IncompleteResponse
from config_defaults import DEFAULT_CONFIG
from engine import MaicaEngine
from memory_summary import summarize_batch
from mtrigger import apply_actions
from runtime_events import CancellationToken, TurnRuntime
from session_state import settle_affection


class FakeClient:
    def __init__(self, callback=None):
        self.callback = callback

    def chat_with_usage(self, messages, overrides=None):
        if self.callback:
            self.callback()
        return {'content': '[smile] A complete synthetic reply.', 'usage': {'total_tokens': 7}, 'complete': True}

    def chat(self, messages, overrides=None):
        if self.callback:
            self.callback()
        return 'Confirmed facts:\n- A synthetic topic was discussed.\nUnresolved topics:\n- More details are needed.'


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='maica-turn-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        network = patch('urllib.request.urlopen', side_effect=AssertionError('Unexpected network access in a synthetic test'))
        network.start()
        self.addCleanup(network.stop)
        self.config = dict(DEFAULT_CONFIG, jsonl_logs_enabled=False, auto_backup_enabled=False,
                           metadata_extract_enabled=False, embedding_enabled=False, memory_embedding_enabled=False,
                           embedding_service_enabled=False, style_enabled=False, example_bank_enabled=False,
                           mtrigger_mode='rule', mfocus_mode='rule', streaming_enabled=False, language='en',
                           auto_memory_summary_enabled=False, special_events=[])
        self.engine = MaicaEngine(config=self.config, db_path=self.base / 'test.db', app_dir=self.base)
        self.engine.client = FakeClient()
        self.addCleanup(self.engine.close)
        self.store = self.engine.store

    def test_two_turns_commit_once_and_final_is_after_database_commit(self):
        counts = []
        def callback(event):
            if event['kind'] == 'dialogue.final':
                counts.append(len(self.store.recent_messages(20)))
        for _ in range(2):
            self.assertTrue(self.engine.chat('Hello', event_callback=callback)['ok'])
        self.assertEqual(counts, [2, 4])
        self.assertEqual(self.store.int_profile_value('total_chat_turns'), 2)

    def test_response_duration_uses_monotonic_not_wall_clock(self):
        ticks = iter((100.0, 102.5))
        with patch('engine.time', SimpleNamespace(monotonic=lambda: next(ticks))):
            result = self.engine.chat('Hello')
        self.assertTrue(result['ok'])
        self.assertEqual(result['response_time'], 2.5)

    def test_state_failure_rolls_back_messages_triggers_and_turn_counter(self):
        before = self.store.get_profile()
        def fail(store, *args):
            store.add_memory('Must roll back')
            store.set_affection(999)
            raise RuntimeError('Injected state failure')
        with patch('engine.apply_mtrigger', fail):
            result = self.engine.chat('Hello')
        self.assertFalse(result['ok'])
        self.assertEqual(self.store.recent_messages(), [])
        self.assertEqual(self.store.all_memories(), [])
        self.assertEqual(self.store.get_profile(), before)
        self.assertTrue(self.engine.chat('Second attempt')['ok'])
        self.assertEqual(len(self.store.recent_messages()), 2)

    def test_cancel_during_context_prevents_late_cache_write(self):
        token = CancellationToken()
        def prepare(store, config, text, client):
            token.cancel('Cancel during translation')
            store.set_translation('memory', 1, 'Source', 'zh', '译文')
            return [], {}
        with patch('engine.build_messages', prepare):
            result = self.engine.chat('Hello', cancel_token=token)
        self.assertTrue(result['cancelled'])
        self.assertEqual(self.store.translation_cache_count(), 0)
        self.assertEqual(self.store.recent_messages(), [])

    def test_cancel_at_commit_rolls_back_all_partial_state(self):
        token = CancellationToken()
        def actions(store, *args):
            store.add_memory('Partial memory')
            token.cancel('Cancel before transaction commit')
            return []
        with patch('engine.apply_mtrigger', actions):
            result = self.engine.chat('Hello', cancel_token=token)
        self.assertTrue(result['cancelled'])
        self.assertEqual(self.store.recent_messages(), [])
        self.assertEqual(self.store.all_memories(), [])
        self.assertEqual(self.store.int_profile_value('total_chat_turns'), 0)

    def test_stop_after_commit_does_not_revoke_saved_dialogue(self):
        token = CancellationToken()
        events = []
        def callback(event):
            events.append(event['kind'])
            if event['kind'] == 'dialogue.final':
                token.cancel('Stop playback after commit')
        result = self.engine.chat('Hello', cancel_token=token, event_callback=callback)
        self.assertTrue(result['ok'])
        self.assertEqual(events[-1], 'turn.finished')
        self.assertNotIn('turn.cancelled', events)
        self.assertEqual(len(self.store.recent_messages()), 2)

    def test_log_failure_does_not_report_a_committed_turn_as_failed(self):
        with patch('engine.write_jsonl_log', side_effect=OSError('Synthetic log failure')):
            result = self.engine.chat('Hello')
        self.assertTrue(result['ok'])
        self.assertEqual(len(self.store.recent_messages()), 2)

    def test_config_is_fixed_for_the_running_turn(self):
        self.engine.client = FakeClient(lambda: self.engine.config.update(language='zh'))
        result = self.engine.chat('你好')
        self.assertTrue(result['ok'])
        row = self.store.conn.execute("SELECT language FROM messages WHERE role='assistant'").fetchone()
        self.assertEqual(row['language'], 'en')
        self.assertEqual(self.engine.config['language'], 'zh')

    def test_data_replacement_invalidates_inflight_reply(self):
        self.engine.client = FakeClient(self.store.reset_database)
        result = self.engine.chat('Hello')
        self.assertTrue(result['cancelled'])
        self.assertEqual(self.store.recent_messages(), [])

    def test_partial_stream_never_falls_back_or_commits(self):
        class BrokenStream(FakeClient):
            def chat_stream(self, *args):
                yield 'Only half a sentence'
                raise OSError('Synthetic connection reset')
            def chat_with_usage(self, *args):
                raise AssertionError('No automatic retry after partial output')
        self.engine.config['streaming_enabled'] = True
        self.engine.client = BrokenStream()
        events = []
        result = self.engine.chat('Hello', event_callback=events.append)
        self.assertFalse(result['ok'])
        self.assertEqual(self.store.recent_messages(), [])
        self.assertEqual(events[-1]['kind'], 'turn.failed')
        self.assertNotIn('dialogue.final', [event['kind'] for event in events])

    def test_cancel_on_tool_started_prevents_the_operation(self):
        class ToolClient(FakeClient):
            def complete_with_tools(self, *args):
                return {'message': {'tool_calls': [{'id': 'synthetic-call', 'function': {
                    'name': 'synthetic_probe', 'arguments': '{}'}}]}}
        calls = []
        self.engine._agent_client_override = ToolClient()
        self.engine.config.update(agent_tools_enabled=True, file_tools_enabled=False)
        self.engine.register_tool('synthetic_probe', {'type': 'function', 'function': {
            'name': 'synthetic_probe', 'description': 'Synthetic test',
            'parameters': {'type': 'object', 'properties': {}}}}, lambda args: calls.append('executed'))
        token = CancellationToken()
        def callback(event):
            if event['kind'] == 'tool.started':
                token.cancel('Before actual operation')
        result = self.engine.chat('Hello', cancel_token=token, event_callback=callback)
        self.assertTrue(result['cancelled'])
        self.assertEqual(calls, [])

    def test_auto_summary_starts_only_after_final_and_terminal(self):
        order = []
        self.engine.config.update(auto_memory_summary_enabled=True, auto_memory_summary_turns=1)
        with patch('engine.SummaryCoordinator') as worker:
            worker.return_value.start.side_effect = lambda: order.append('summary-start')
            result = self.engine.chat('Hello', event_callback=lambda event: order.append(event['kind']))
            self.assertTrue(result['ok'])
            self.assertLess(order.index('dialogue.final'), order.index('summary-start'))
            self.assertLess(order.index('turn.finished'), order.index('summary-start'))

    def test_runtime_delivery_is_ordered_and_terminal_is_unique(self):
        received = []
        def callback(event):
            time.sleep(0.001)
            received.append(event)
        runtime = TurnRuntime(callback)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: runtime.emit('text.delta'), range(20)))
        runtime.finish('turn.failed')
        runtime.emit('turn.started')
        runtime.finish('turn.finished')
        self.assertEqual([event['sequence'] for event in received], list(range(1, 22)))
        self.assertEqual(received[-1]['kind'], 'turn.failed')

    def test_controller_rejects_unexpected_start_and_post_terminal_events(self):
        from PySide6.QtCore import QCoreApplication
        from dialogue_controller import DialogueEventController
        app = QCoreApplication.instance() or QCoreApplication([])
        controller = DialogueEventController()
        received = []
        controller.event.connect(received.append)
        controller.expect('new')
        controller.accept({'turn_id': 'old', 'sequence': 1, 'kind': 'turn.started'})
        self.assertEqual(controller.active_turn_id, 'new')
        controller.accept({'turn_id': 'new', 'sequence': 1, 'kind': 'turn.started'})
        controller.mark_cancel_requested()
        controller.accept({'turn_id': 'new', 'sequence': 2, 'kind': 'text.delta'})
        controller.accept({'turn_id': 'new', 'sequence': 3, 'kind': 'turn.cancelled'})
        controller.accept({'turn_id': 'old', 'sequence': 4, 'kind': 'turn.started'})
        self.assertEqual([item['kind'] for item in received], ['turn.started', 'turn.cancelled'])
        app.processEvents()

    def test_client_requires_explicit_stream_completion(self):
        config = {'api_base': 'http://synthetic.invalid/v1', 'api_key_required': False}
        client = OpenAICompatibleClient(config)
        content = 'data: ' + json.dumps({'choices': [{'delta': {'content': 'Hello'}}]}) + '\n'
        for end in ('', 'data: [DONE]\n', 'data: invalid\n',
                    'data: ' + json.dumps({'choices': [{'delta': {}, 'finish_reason': 'length'}]}) + '\ndata: [DONE]\n'):
            with patch('client.urllib.request.urlopen', return_value=io.BytesIO((content + end).encode('utf-8'))):
                with self.assertRaises(IncompleteResponse):
                    list(client.chat_stream([]))
        end = 'data: ' + json.dumps({'choices': [{'delta': {}, 'finish_reason': 'stop'}]}) + '\ndata: [DONE]\n'
        with patch('client.urllib.request.urlopen', return_value=io.BytesIO((content + end).encode('utf-8'))):
            self.assertEqual(list(client.chat_stream([])), ['Hello'])
        self.assertTrue(client.last_stream_status['complete'])
        with patch.object(client, '_request', return_value={'choices': [{'finish_reason': 'length'}]}):
            with self.assertRaises(IncompleteResponse):
                client.chat_with_usage([])

    def add_messages(self, count):
        with self.store.transaction():
            for number in range(count):
                self.store.add_message('user' if number % 2 == 0 else 'assistant', f'Synthetic message {number}')

    def test_summary_reads_contiguous_batches_not_only_recent_window(self):
        self.add_messages(48)
        first = summarize_batch(self.store, self.config, FakeClient())
        second = summarize_batch(self.store, self.config, FakeClient())
        self.assertEqual((first['start_id'], first['end_id']), (1, 40))
        self.assertEqual((second['start_id'], second['end_id']), (41, 48))
        self.assertEqual(self.store.last_summary_source_end_id(), 48)

    def test_failed_summary_retains_progress_and_changed_data_discards_result(self):
        self.add_messages(8)
        with patch.object(FakeClient, 'chat', side_effect=OSError('Synthetic API failure')):
            with self.assertRaises(OSError):
                summarize_batch(self.store, self.config, FakeClient())
        self.assertEqual(self.store.last_summary_source_end_id(), 0)
        result = summarize_batch(self.store, self.config, FakeClient(self.store.clear_all_messages))
        self.assertFalse(result['ok'])
        self.assertEqual(self.store.recent_summaries(), [])

    def test_summary_allows_new_messages_without_skipping_them(self):
        self.add_messages(8)
        result = summarize_batch(self.store, self.config, FakeClient(lambda: self.store.add_message('user', 'Later message')))
        self.assertTrue(result['ok'])
        self.assertEqual(result['end_id'], 8)
        self.assertEqual(self.store.conn.execute('SELECT MAX(id) FROM messages').fetchone()[0], 9)

    def test_positive_and_negative_caps_do_not_cancel_each_other(self):
        config = dict(self.config, affection_daily_positive_cap=3, affection_daily_negative_cap=-3)
        for amount, source in ((3, 'rule'), (-3, 'rule'), (3, 'different-source')):
            with self.store.transaction():
                apply_actions(self.store, [{'type': 'alter_affection', 'value': amount}], source, config)
        self.assertEqual(self.store.affection(), 200)

    def test_affection_logs_actual_clamped_delta(self):
        config = dict(self.config, affection_max=200.5)
        with self.store.transaction():
            apply_actions(self.store, [{'type': 'alter_affection', 'value': 3}], 'rule', config)
        payload = json.loads(self.store.conn.execute("SELECT payload FROM events WHERE type='mtrigger_affection'").fetchone()[0])
        self.assertEqual(payload['delta'], 0.5)

    def test_absence_is_settled_once_and_clock_rollback_does_not_add_penalty(self):
        now = dt.datetime(2026, 9, 16, 12)
        self.store.set_profile_value('last_seen', (now - dt.timedelta(days=20)).isoformat())
        none = lambda *args: []
        settle_affection(self.store, self.config, none, now)
        first = self.store.affection()
        settle_affection(self.store, self.config, none, now)
        self.assertEqual(self.store.affection(), first)
        self.store.set_profile_value('last_seen', (now + dt.timedelta(days=5)).isoformat())
        with patch.object(self.store, 'now', return_value=now.isoformat()):
            self.store.record_activity()
        self.assertEqual(self.store.get_profile_value('last_seen'), (now + dt.timedelta(days=5)).isoformat())
        settle_affection(self.store, self.config, none, now - dt.timedelta(days=1))
        self.assertEqual(self.store.affection(), first)

    def test_holidays_are_deduplicated_by_date_and_identity(self):
        now = dt.datetime(2026, 9, 16, 12)
        events = lambda *args: [{'id': 'event-a', 'name': 'A'}, {'id': 'event-a', 'name': 'Duplicate'}]
        settle_affection(self.store, self.config, events, now)
        settle_affection(self.store, self.config, events, now)
        self.assertEqual(self.store.affection(), 202)
        settle_affection(self.store, self.config, events, now + dt.timedelta(days=1))
        self.assertEqual(self.store.affection(), 204)

    def test_engine_owns_session_start_and_end_exactly_once(self):
        self.assertEqual(self.store.int_profile_value('session_count'), 1)
        self.engine.close()
        self.engine.close()
        from store import Store
        inspected = Store(self.base / 'test.db', readonly=True)
        try:
            kinds = [row['type'] for row in inspected.recent_events(100)]
            self.assertEqual(kinds.count('session_start'), 1)
            self.assertEqual(kinds.count('session_end'), 1)
            self.assertTrue(inspected.get_profile_value('last_seen'))
        finally:
            inspected.close()


if __name__ == '__main__':
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    unittest.main()
