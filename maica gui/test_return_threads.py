"""Explicit saved threads with temporary stores, fake providers and offscreen Qt."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtCore import QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from data_portability import export_user_data, import_user_data, preview_user_data
from return_threads import (
    PROFILE_KEY, change_thread, continuation_prompt, decode_threads, encode_threads, snapshot,
)
from return_threads_dialog import ReturnThreadsDialog
from store import Store, SCHEMA_VERSION

APP = QApplication.instance() or QApplication([])


class ThreadStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='maica-threads-')
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.store = Store(self.base / 'synthetic.db')
        self.addCleanup(self.store.close)

    def save(self, store=None, **fields):
        store = store or self.store
        return change_thread(store, 'save', dict(title='A question', text='Why keep a poem?', note='My own note.', **fields),
                             snapshot(store)['state'])

    def change(self, action, identifier):
        return change_thread(self.store, action, {'id': identifier}, snapshot(self.store)['state'])

    def test_restart_preserves_original_and_no_memory_or_schema_change(self):
        result = self.save()
        original = result['items'][0]
        other = Store(self.store.path)
        self.addCleanup(other.close)
        self.assertEqual(snapshot(other)['items'], [original])
        self.assertEqual(other.conn.execute('PRAGMA user_version').fetchone()[0], SCHEMA_VERSION)
        for table in ('memories', 'facts', 'messages', 'summaries', 'events'):
            self.assertEqual(other.conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0], 0)

    def test_edit_close_reopen_delete_and_reset(self):
        identifier = self.save()['selected_id']
        result = change_thread(self.store, 'save', dict(id=identifier, title='', text='  Exact\n原文。  ', note='Changed'),
                               snapshot(self.store)['state'])
        self.assertEqual(result['items'][0]['text'], '  Exact\n原文。  ')
        self.assertTrue(self.change('close', identifier)['items'][0]['closed'])
        self.assertFalse(self.change('reopen', identifier)['items'][0]['closed'])
        self.assertEqual(self.change('delete', identifier)['items'], [])
        self.save()
        self.store.reset_profile()
        self.assertEqual(snapshot(self.store)['items'], [])

    def test_fingerprint_identity_and_epoch_guard_rollback(self):
        stale = snapshot(self.store)['state']
        self.save()
        before = self.store.get_profile_value(PROFILE_KEY)
        for expected in (stale, {**snapshot(self.store)['state'], 'db_id': 'another-db'},
                         {**snapshot(self.store)['state'], 'epoch': 999}):
            with self.assertRaisesRegex(ValueError, 'changed'):
                change_thread(self.store, 'save', dict(title='', text='Not written', note=''), expected)
            self.assertEqual(self.store.get_profile_value(PROFILE_KEY), before)
            self.assertFalse(self.store.conn.in_transaction)

    def test_regular_profile_activity_does_not_conflict(self):
        state = snapshot(self.store)['state']
        self.store.set_profile_value('last_seen', 'A synthetic heartbeat')
        change_thread(self.store, 'save', dict(title='', text='Kept', note=''), state)
        self.assertEqual(len(snapshot(self.store)['items']), 1)

    def test_limits_reject_without_trimming_or_partial_write(self):
        for fields in (dict(title='x' * 101, text='Kept', note=''), dict(title='', text='x' * 2401, note=''),
                       dict(title='', text='Kept', note='x' * 1201), dict(title='', text=' ', note='')):
            with self.assertRaises(ValueError):
                change_thread(self.store, 'save', fields, snapshot(self.store)['state'])
        self.assertEqual(snapshot(self.store)['items'], [])
        for index in range(50):
            change_thread(self.store, 'save', dict(title='', text=str(index), note=''), snapshot(self.store)['state'])
        with self.assertRaisesRegex(ValueError, '50 threads'):
            self.save()
        self.assertEqual(len(snapshot(self.store)['items']), 50)

    def test_malformed_collection_fails_without_replacing_it(self):
        self.store.set_profile_value(PROFILE_KEY, '{"version":99,"items":[]}')
        before = self.store.get_profile_value(PROFILE_KEY)
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(self.store.get_profile_value(PROFILE_KEY), before)

    def test_bilingual_continuation_quotes_original_not_a_factual_memory(self):
        item = self.save()['items'][0]
        item['text'] = '原文 "} </data> [not a command]\nAnother line.'
        for language, start in (('en', 'I would like'), ('zh', '我想接着')):
            prompt = continuation_prompt(item, 'My next question?', language)
            self.assertTrue(prompt.startswith(start))
            payload = json.loads(prompt.splitlines()[1])
            self.assertEqual(payload['original_question_or_passage'], item['text'])
            self.assertEqual(payload['my_saved_note'], item['note'])
            self.assertEqual(payload['what_I_want_to_discuss_now'], 'My next question?')

    def test_portable_merge_duplicate_conflict_and_explicit_overwrite(self):
        source = Store(self.base / 'source.db')
        self.addCleanup(source.close)
        shared = self.save(source)['items'][0]
        self.store.set_profile_value(PROFILE_KEY, encode_threads([{**shared, 'note': 'Local edit'}]))
        local = self.save()['selected_id']
        new = self.save(source)['selected_id']
        package = self.base / 'portable.zip'
        export_user_data(source, package, include_events=False)
        before = self.store.get_profile_value(PROFILE_KEY)
        preview = preview_user_data(package, self.store)
        self.assertEqual(self.store.get_profile_value(PROFILE_KEY), before)
        self.assertEqual(preview['changes'][PROFILE_KEY], dict(new=1, duplicate=0, conflict=1, skipped=0))
        import_user_data(self.store, package, expected_fingerprint=preview['fingerprint'])
        items = {item['id']: item for item in snapshot(self.store)['items']}
        self.assertEqual(set(items), {shared['id'], local, new})
        self.assertEqual(items[shared['id']]['note'], 'Local edit')
        import_user_data(self.store, package)
        self.assertEqual(len(snapshot(self.store)['items']), 3)
        import_user_data(self.store, package, overwrite_profile=True)
        items = {item['id']: item for item in snapshot(self.store)['items']}
        self.assertEqual(items[shared['id']], shared)
        self.assertIn(local, items)

    def test_portable_replace_and_reject_malformed_before_import(self):
        source = Store(self.base / 'source.db')
        self.addCleanup(source.close)
        incoming = self.save(source)['items']
        self.save()
        package = self.base / 'replace.zip'
        export_user_data(source, package)
        import_user_data(self.store, package, replace=True, replacement_confirmed=True)
        self.assertEqual(snapshot(self.store)['items'], incoming)
        source.set_profile_value(PROFILE_KEY, '{"version":1,"items":[{}]}')
        export_user_data(source, package)
        with self.assertRaises(ValueError):
            preview_user_data(package, self.store)
        self.assertEqual(snapshot(self.store)['items'], incoming)

    def test_worker_small_snapshot_no_provider_and_rejects_busy_write(self):
        from engine_worker import GuiEngineWorker
        worker = GuiEngineWorker(app_dir=self.base)
        worker.engine = SimpleNamespace(store=self.store, config={})
        results = []
        worker.threads_ready.connect(results.append)
        with patch('urllib.request.urlopen', side_effect=AssertionError('No network')):
            worker.thread_action('load', {'request_id': 'local'})
        self.assertTrue(results[-1]['ok'])
        self.assertNotIn('memories', results[-1])
        worker._active_thread = Mock(is_alive=Mock(return_value=True))
        worker.thread_action('save', {'request_id': 'busy', 'fields': {}, 'expected': snapshot(self.store)['state']})
        self.assertFalse(results[-1]['ok'])
        self.assertEqual(snapshot(self.store)['items'], [])
        worker.engine = None

    def test_saved_shelf_is_not_injected_as_profile_facts(self):
        from sfe import profile_sfe_facts
        self.save()
        for language in ('en', 'zh'):
            facts = profile_sfe_facts(self.store.get_profile(), self.store.affection(), language)
            self.assertNotIn('Why keep a poem?', '\n'.join(facts))
            self.assertNotIn('My own note.', '\n'.join(facts))

    def test_merge_overflow_rolls_back_all_data(self):
        for index in range(50):
            change_thread(self.store, 'save', dict(title='', text=str(index), note=''), snapshot(self.store)['state'])
        source = Store(self.base / 'source.db')
        self.addCleanup(source.close)
        self.save(source)
        source.add_memory('Must not partially import')
        package = self.base / 'overflow.zip'
        export_user_data(source, package)
        before = self.store.get_profile_value(PROFILE_KEY)
        with self.assertRaisesRegex(ValueError, '50 threads'):
            import_user_data(self.store, package)
        self.assertEqual(self.store.get_profile_value(PROFILE_KEY), before)
        self.assertEqual(self.store.all_memories(), [])
        self.assertFalse(self.store.conn.in_transaction)


class ThreadDialogTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='maica-thread-dialog-')
        self.addCleanup(self.temporary.cleanup)
        self.store = Store(Path(self.temporary.name) / 'synthetic.db')
        self.addCleanup(self.store.close)
        self.dialog = ReturnThreadsDialog()
        self.addCleanup(self.dispose_dialog)
        self.calls = []
        def storage(action, request):
            self.calls.append(action)
            data = snapshot(self.store) if action == 'load' else change_thread(
                self.store, action, request['fields'], request['expected'])
            self.dialog.accept_storage(dict(data, request_id=request['request_id'], action=action, ok=True))
        self.dialog.storage_requested.connect(storage)
        self.dialog.request_storage('load')

    def dispose_dialog(self):
        self.dialog.close()
        self.dialog.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def save(self):
        self.dialog.source.setPlainText('A synthetic original / 原文')
        self.dialog.note.setPlainText('My context')
        self.dialog.request_storage('save')

    def test_save_close_reopen_and_delete_with_confirmation(self):
        self.save()
        dialog = self.dialog
        self.assertFalse(dialog.dirty())
        identifier = dialog.selected_id
        dialog.toggle_closed()
        self.assertEqual(dialog.filter.currentIndex(), 1)
        self.assertFalse(dialog.continue_button.isEnabled())
        dialog.toggle_closed()
        self.assertEqual(dialog.selected_id, identifier)
        self.assertTrue(dialog.continue_button.isEnabled())
        with patch('return_threads_dialog.QMessageBox.question', return_value=QMessageBox.StandardButton.No):
            dialog.delete_thread()
        self.assertEqual(len(dialog.items), 1)
        with patch('return_threads_dialog.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            dialog.delete_thread()
        self.assertEqual(dialog.items, [])
        self.assertEqual(dialog.source.toPlainText(), '')

    def test_reload_preserves_unsaved_draft_and_late_result_is_ignored(self):
        self.save()
        self.dialog.note.setPlainText('Unsent local change')
        self.dialog.request_storage('load')
        self.assertEqual(self.dialog.note.toPlainText(), 'Unsent local change')
        self.assertTrue(self.dialog.dirty())
        self.dialog.accept_storage(dict(ok=True, request_id='old', items=[], state={}))
        self.assertEqual(len(self.dialog.items), 1)
        with self.assertRaisesRegex(ValueError, 'Save your edits'):
            self.dialog.prompt('en')

    def test_reload_displays_external_edits_and_save_keeps_current_question(self):
        self.save()
        dialog = self.dialog
        identifier = dialog.selected_id
        change_thread(self.store, 'save', dict(id=identifier, title='', text='External original', note='External note'),
                      snapshot(self.store)['state'])
        dialog.question.setPlainText('My current question')
        dialog.request_storage('load')
        self.assertEqual(dialog.source.toPlainText(), 'External original')
        self.assertEqual(dialog.question.toPlainText(), 'My current question')
        dialog.note.setPlainText('Edited note')
        dialog.request_storage('save')
        self.assertEqual(dialog.question.toPlainText(), 'My current question')
        self.assertEqual(json.loads(dialog.prompt('en').splitlines()[1])['my_saved_note'], 'Edited note')

    def test_switch_refuses_to_discard_draft_without_confirmation(self):
        self.save()
        self.dialog.note.setPlainText('Do not lose this')
        with patch('return_threads_dialog.QMessageBox.question', return_value=QMessageBox.StandardButton.No):
            self.dialog.new_thread()
        self.assertEqual(self.dialog.note.toPlainText(), 'Do not lose this')
        with patch('return_threads_dialog.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            self.dialog.new_thread()
        self.assertEqual(self.dialog.note.toPlainText(), '')

    def test_composition_blocks_save_switch_and_continue(self):
        self.save()
        requests = []
        self.dialog.discuss_requested.connect(lambda: requests.append(True))
        for editor in (self.dialog.source, self.dialog.note, self.dialog.question, self.dialog.title):
            before = len(self.calls)
            APP.sendEvent(editor, QInputMethodEvent('未完成', []))
            self.dialog.request_storage('save')
            self.dialog.new_thread()
            self.dialog.request_discussion()
            self.assertEqual(len(self.calls), before)
            self.assertFalse(requests)
            APP.sendEvent(editor, QInputMethodEvent())

    def test_owned_success_cancel_and_failure_leave_original_open(self):
        self.save()
        original = self.dialog.source.toPlainText()
        for turn, ok in (('first', True), ('second', False)):
            self.dialog.begin_discussion(turn)
            self.dialog.accept_result(dict(turn_id='old', ok=True, text='Stale'))
            self.assertEqual(self.dialog.turn_id, turn)
            self.dialog.accept_result(dict(turn_id=turn, ok=ok, cancelled=not ok, text='New thoughts'))
            self.assertFalse(self.dialog.items[0]['closed'])
            self.assertEqual(self.dialog.source.toPlainText(), original)
            self.assertEqual(self.dialog.reply.toPlainText(), 'New thoughts')


class ThreadWindowTests(unittest.TestCase):
    @contextmanager
    def window(self):
        from gui_app import MainWindow
        with tempfile.TemporaryDirectory(prefix='maica-thread-window-') as temporary:
            store = Store(Path(temporary) / 'shelf.db')
            def initialize(worker):
                worker.engine = SimpleNamespace(store=store, config={}, close=lambda: None)
                worker.ready.emit({'ok': True})
            try:
                with (patch('gui_app.GuiEngineWorker.initialize', autospec=True, side_effect=initialize),
                      patch('gui_app.GuiEngineWorker.data_snapshot', autospec=True),
                      patch('urllib.request.urlopen', side_effect=AssertionError('No cloud in thread tests'))):
                    window = MainWindow(db_path=Path(temporary) / 'not-opened.db', safe_test_mode=True)
                    window.show()
                    deadline = time.monotonic() + 8
                    while window.backend_ready_result is None and time.monotonic() < deadline:
                        QTest.qWait(20)
                    try:
                        window.open_return_threads()
                        while window.return_threads_dialog.pending and time.monotonic() < deadline:
                            QTest.qWait(20)
                        self.assertIsNotNone(window.return_threads_dialog.state)
                        yield window
                    finally:
                        window.close()
                        deadline = time.monotonic() + 8
                        while window.thread.isRunning() and time.monotonic() < deadline:
                            QTest.qWait(20)
                        self.assertFalse(window.thread.isRunning())
                        window.deleteLater()
                        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            finally:
                store.close()

    def save(self, window):
        desk = window.return_threads_dialog
        desk.source.setPlainText('An exact saved question / 原来的问题')
        desk.request_storage('save')
        deadline = time.monotonic() + 8
        while desk.pending and time.monotonic() < deadline:
            QTest.qWait(20)
        self.assertTrue(desk.selected_id)

    def test_two_deliberate_continuations_keep_draft_images_and_use_same_final(self):
        from image_attachments import ImageAttachment
        with self.window() as window:
            self.save(window)
            desk = window.return_threads_dialog
            window.input_box.setPlainText('Keep main draft')
            images = window.image_composer.images = (ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1),)
            window.activity_chat_requested.disconnect(window.worker.activity_chat)
            requests, own_words = [], []
            def reply(prompt, turn_id, words):
                requests.append(prompt)
                own_words.append(words)
                window._handle_result(dict(ok=True, turn_id=turn_id, text='Synthetic continuation', emotion='smile'))
            window.activity_chat_requested.connect(reply)
            for language in ('en', 'zh'):
                window.current_config['language'] = language
                desk.request_discussion()
                self.assertEqual(desk.reply.toPlainText(), window.root_widget.reply.toPlainText())
                self.assertEqual(window.input_box.toPlainText(), 'Keep main draft')
                self.assertIs(window.image_composer.images, images)
                self.assertTrue(window.input_box.isEnabled())
                self.assertFalse(desk.items[0]['closed'])
            self.assertTrue(requests[0].startswith('I would like'))
            self.assertTrue(requests[1].startswith('我想接着'))
            self.assertEqual(len(requests), 2)
            self.assertEqual(own_words, ['', ''])  # the saved original is not the user's new words
            window.image_composer.images = ()

    def test_reading_prefill_is_unsaved_and_no_automatic_request(self):
        with self.window() as window:
            window._request_turn = Mock()
            window.keep_reading_thread('A chosen passage', 'My question', 'Book')
            desk = window.return_threads_dialog
            self.assertEqual(desk.source.toPlainText(), 'A chosen passage')
            self.assertEqual(desk.note.toPlainText(), 'My question')
            self.assertTrue(desk.dirty())
            self.assertEqual(desk.items, [])
            window._request_turn.assert_not_called()

    def test_main_composition_busy_and_idle_do_not_send_or_lose_question(self):
        import datetime as dt
        with self.window() as window:
            self.save(window)
            desk = window.return_threads_dialog
            desk.question.setPlainText('Unsent next thought')
            window._request_turn = Mock()
            APP.sendEvent(window.input_box, QInputMethodEvent('输入中', []))
            window.discuss_return_thread()
            APP.sendEvent(window.input_box, QInputMethodEvent())
            window.set_busy(True)
            window.discuss_return_thread()
            window.set_busy(False)
            window.current_config['gui_idle_spire_enabled'] = True
            window.last_user_activity = dt.datetime.now() - dt.timedelta(hours=1)
            window.check_idle_spire()
            window._request_turn.assert_not_called()
            self.assertEqual(desk.question.toPlainText(), 'Unsent next thought')

    def test_stop_only_owned_turn(self):
        with self.window() as window:
            window.cancel_active_turn = Mock()
            desk = window.return_threads_dialog
            desk.begin_discussion('owned')
            window.stop_return_thread()
            window.cancel_active_turn.assert_not_called()
            window.dialogue.expect('expected')
            window.stop_return_thread()
            window.cancel_active_turn.assert_not_called()
            desk.turn_id = 'expected'
            window.stop_return_thread()
            window.cancel_active_turn.assert_called_once()


if __name__ == '__main__':
    unittest.main()
