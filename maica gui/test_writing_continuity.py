"""Return to the same shared page; real workers, temporary stores, fake providers."""
from copy import deepcopy
from contextlib import contextmanager
import json
import os
import sqlite3
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication, QMessageBox
from creative_writing import format_work
from data_portability import export_user_data, import_user_data
from image_attachments import ImageAttachment
from return_threads import PROFILE_KEY, change_thread, encode_threads, snapshot
import test_writing_revision as revision_tests
import test_canonical_writing as canonical_tests

APP = QApplication.instance() or QApplication([])
NOTE = 'Our note\u00a0stays\r\nhere\u2028and\u2029here.'
ORIGINAL, MIXED = revision_tests.ORIGINAL, revision_tests.MIXED


class ContinuityTests(unittest.TestCase):
    wait = canonical_tests.CanonicalWindowTests.wait
    save = canonical_tests.CanonicalWindowTests.save

    @contextmanager
    def window(self, path):
        with revision_tests.RevisionWindowTests.window(self, path) as resources:
            with patch('return_threads_dialog.QMessageBox.question',
                       side_effect=AssertionError('Unexpected shelf discard confirmation')):
                yield resources

    def seed(self, window, engine):
        window.open_reading_desk()
        writing = window.reading_dialog.writing
        writing.title.setText('Our small page')
        writing.parts = deepcopy(ORIGINAL)
        writing.refresh()
        writing.keep_button.click()
        self.wait(lambda: window.return_threads_dialog is not None and not window.return_threads_dialog.pending)
        shelf = window.return_threads_dialog
        self.assertIsNone(writing.source_thread, 'Prefilling does not save or bind a thread')
        shelf.note.setPlainText(NOTE)
        self.save(window, engine.store, ORIGINAL)
        identifier = shelf.selected_id
        self.assertEqual(writing.source_thread['item']['id'], identifier)
        self.assertEqual(writing.source_thread['item']['note'], NOTE)
        self.assertEqual(writing.keep_button.text(), 'Update saved page')
        self.assertFalse(writing.dirty())
        return writing, shelf, identifier

    def reload_open(self, window, shelf, identifier):
        shelf.request_storage('load')
        self.wait(lambda: not shelf.pending)
        shelf.load_item(identifier)
        shelf.open_shared_page()
        return window.reading_dialog.writing

    def update(self, window, writing, *, ok=True):
        replies = QSignalSpy(window.worker.threads_ready)
        writing.keep_button.click()
        self.wait(lambda: replies.count() > 0 and not window.return_threads_dialog.pending)
        result = replies.at(replies.count() - 1)[0]
        self.assertEqual(result['action'], 'save')
        self.assertEqual(result['ok'], ok, result.get('error'))
        return result

    def identical_saved_pages(self, window, engine):
        writing, shelf, a = self.seed(window, engine)
        writing.keep(save_as_new=True)
        shelf.note.setPlainText('Personal note B / B 的备注')
        self.save(window, engine.store, ORIGINAL)
        b = shelf.selected_id
        self.assertNotEqual(a, b)
        items = snapshot(engine.store)['items']
        # Old dates make a later Save deterministically change the shelf token.
        for index, item in enumerate(items):
            item['created_at'] = item['updated_at'] = f'2020-01-0{index + 1}T00:00:00Z'
        items[0]['closed'] = True
        engine.store.set_profile_value(PROFILE_KEY, encode_threads(items))
        writing = self.reload_open(window, shelf, a)
        shelf.load_item(b)
        self.assertEqual(items[0]['title'], items[1]['title'])
        self.assertEqual(items[0]['work'], items[1]['work'])
        self.assertNotEqual(items[0]['note'], items[1]['note'])
        return writing, shelf, deepcopy(items), a, b

    def locked_save(self, window, engine, button):
        replies = QSignalSpy(window.worker.threads_ready)
        requests = QSignalSpy(window.thread_storage_requested)
        before = snapshot(engine.store)
        writing = window.reading_dialog.writing
        binding = deepcopy(writing.source_thread)
        # The second real connection owns the write lock. Only this temporary
        # Store's existing connections get a shorter timeout; no worker is mocked.
        with engine.store._write_lock:
            timeouts = [(conn, conn.execute('PRAGMA busy_timeout').fetchone()[0])
                        for conn in engine.store._connections]
            for conn, _ in timeouts:
                conn.execute('PRAGMA busy_timeout=50')
        blocker = sqlite3.connect(engine.store.path, timeout=0.05)
        try:
            blocker.execute('BEGIN IMMEDIATE')
            button.click()
            self.wait(lambda: replies.count() > 0 and not window.return_threads_dialog.pending)
        finally:
            blocker.rollback()
            blocker.close()
            with engine.store._write_lock:
                for conn, timeout in timeouts:
                    conn.execute(f'PRAGMA busy_timeout={timeout}')
        self.assertEqual(requests.count(), 1)
        result = deepcopy(replies.at(0)[0])
        self.assertEqual(result['action'], 'save')
        self.assertEqual(result['request_id'], requests.at(0)[1]['request_id'])
        self.assertFalse(result['ok'])
        self.assertIn('locked', result['error'].lower())
        self.assertEqual(snapshot(engine.store), before)
        self.assertEqual(writing.source_thread, binding)
        return result

    def successful_save(self, window, button):
        replies = QSignalSpy(window.worker.threads_ready)
        button.click()
        request_id = window.return_threads_dialog.pending
        self.assertTrue(request_id, 'The button must reach the real worker')
        self.wait(lambda: replies.count() > 0 and not window.return_threads_dialog.pending)
        result = deepcopy(replies.at(0)[0])
        self.assertEqual(result['action'], 'save')
        self.assertEqual(result['request_id'], request_id)
        self.assertTrue(result['ok'], result.get('error'))
        return result

    def test_real_locked_update_then_save_identical_other_page_keeps_original_identity(self):
        with tempfile.TemporaryDirectory(prefix='maica-page-ownership-') as tmp, self.window(Path(tmp) / 'page.db') as (window, engine):
            writing, shelf, before, a, b = self.identical_saved_pages(window, engine)
            original_binding = deepcopy(writing.source_thread)
            self.locked_save(window, engine, writing.keep_button)
            self.assertEqual(shelf.selected_id, b)
            self.successful_save(window, shelf.save_button)
            self.assertEqual(writing.source_thread, original_binding,
                             'Saving a same-title/same-work B must not rebind the open A page')
            after_b = snapshot(engine.store)['items']
            self.assertEqual(after_b[0], before[0])
            for key in ('id', 'title', 'text', 'work', 'note', 'created_at', 'closed'):
                self.assertEqual(after_b[1][key], before[1][key])
            writing.draft.setPlainText('A continuation belongs only to A / A 的后续')
            writing.add_button.click()
            continued = deepcopy(writing.parts)
            requests = QSignalSpy(window.thread_storage_requested)
            writing.keep_button.click()
            APP.processEvents()
            self.assertEqual(requests.count(), 0, 'A stale shelf token must refuse before saving')
            self.assertEqual(snapshot(engine.store)['items'], after_b)
            self.assertEqual(writing.parts, continued)
            self.assertEqual(writing.source_thread['item']['id'], a)
            self.assertTrue(writing.dirty())
            # Reopen explicitly before continuing A against the newer shelf token.
            shelf.load_item(a)
            with patch('writing_desk.QMessageBox.question', return_value=QMessageBox.StandardButton.No):
                shelf.open_shared_page()
            self.assertEqual(writing.parts, continued)
            with patch('writing_desk.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
                shelf.open_shared_page()
            writing.draft.setPlainText(continued[-1]['text'])
            writing.add_button.click()
            self.successful_save(window, writing.keep_button)
            after_a = snapshot(engine.store)['items']
            self.assertEqual(after_a[0]['work'], continued)
            for key in ('id', 'note', 'created_at', 'closed'):
                self.assertEqual(after_a[0][key], before[0][key])
            self.assertEqual(after_a[1], after_b[1], 'A Update must never edit B')
            self.assertEqual(writing.source_thread['item']['id'], a)
            self.assertFalse(writing.dirty())
            engine.client.chat_with_usage.assert_not_called()

    def test_real_locked_update_retry_owns_new_request_despite_late_failure(self):
        with tempfile.TemporaryDirectory(prefix='maica-page-retry-') as tmp, self.window(Path(tmp) / 'page.db') as (window, engine):
            writing, shelf, before, a, b = self.identical_saved_pages(window, engine)
            failed = self.locked_save(window, engine, writing.keep_button)
            writing.draft.setPlainText('Explicit A retry / 再保存 A')
            writing.add_button.click()
            approved = deepcopy(writing.parts)
            held = []
            capture = lambda action, request: held.append((action, deepcopy(request)))
            window.thread_storage_requested.disconnect(window.worker.thread_action)
            window.thread_storage_requested.connect(capture)
            try:
                writing.keep_button.click()
                self.assertEqual(len(held), 1)
                pending, receipt = shelf.pending, deepcopy(shelf.pending_writing_receipt)
                self.assertNotEqual(pending, failed['request_id'])
                self.assertEqual(held[0][1]['fields']['id'], a)
                for _ in range(2):
                    window.worker.threads_ready.emit(deepcopy(failed))
                    APP.processEvents()
                    self.assertEqual(shelf.pending, pending)
                    self.assertEqual(shelf.pending_writing_receipt, receipt)
                    self.assertEqual(writing.source_thread['item']['id'], a)
                    self.assertTrue(writing.dirty())
            finally:
                window.thread_storage_requested.disconnect(capture)
                window.thread_storage_requested.connect(window.worker.thread_action)
            # Deliver the captured request through the normal queued Qt signal.
            replies = QSignalSpy(window.worker.threads_ready)
            window.thread_storage_requested.emit(*held[0])
            self.wait(lambda: replies.count() > 0 and not shelf.pending)
            successful = deepcopy(replies.at(0)[0])
            self.assertTrue(successful['ok'], successful.get('error'))
            self.assertEqual(successful['request_id'], pending)
            after = snapshot(engine.store)['items']
            self.assertEqual(after[0]['work'], approved)
            for key in ('id', 'note', 'created_at', 'closed'):
                self.assertEqual(after[0][key], before[0][key])
            self.assertEqual(after[1], before[1])
            self.assertEqual(writing.source_thread['item']['id'], a)
            self.assertFalse(writing.dirty())
            binding, saved, status = deepcopy(writing.source_thread), deepcopy(writing.saved), writing.status.text()
            for late in (failed, successful, failed, successful):
                window.worker.threads_ready.emit(deepcopy(late))
                APP.processEvents()
                self.assertEqual(writing.source_thread, binding)
                self.assertEqual(writing.saved, saved)
                self.assertEqual(writing.status.text(), status)
            engine.client.chat_with_usage.assert_not_called()

    def test_first_save_real_lock_failure_then_retry_binds_only_new_uuid(self):
        with tempfile.TemporaryDirectory(prefix='maica-page-first-retry-') as tmp, self.window(Path(tmp) / 'page.db') as (window, engine):
            writing, shelf, before, a, b = self.identical_saved_pages(window, engine)
            writing.reset()
            writing.title.setText(before[0]['title'])
            writing.parts = deepcopy(before[0]['work'])
            writing.refresh()
            writing.keep_button.click()
            shelf.note.setPlainText('First save note / 新作品备注')
            approved = deepcopy(writing.parts)
            self.assertIsNone(writing.source_thread)
            failed = self.locked_save(window, engine, shelf.save_button)
            self.assertEqual(shelf.selected_id, '')
            self.assertIsNone(writing.source_thread)
            self.assertEqual(writing.parts, approved)
            self.assertTrue(writing.dirty())
            result = self.successful_save(window, shelf.save_button)
            identifier = result['selected_id']
            self.assertNotIn(identifier, (a, b))
            after = snapshot(engine.store)['items']
            self.assertEqual(after[:-1], before)
            self.assertEqual(after[-1]['work'], approved)
            self.assertEqual(after[-1]['note'], 'First save note / 新作品备注')
            self.assertEqual(writing.source_thread['item']['id'], identifier)
            self.assertFalse(writing.dirty())
            binding = deepcopy(writing.source_thread)
            window.worker.threads_ready.emit(failed)
            APP.processEvents()
            self.assertEqual(writing.source_thread, binding)
            self.assertFalse(writing.dirty())
            engine.client.chat_with_usage.assert_not_called()


    def test_restart_two_creative_requests_edit_and_update_the_same_closed_page(self):
        with tempfile.TemporaryDirectory(prefix='maica-page-continuity-') as tmp:
            path = Path(tmp) / 'page.db'
            with self.window(path) as (window, engine):
                writing, shelf, identifier = self.seed(window, engine)
                change_thread(engine.store, 'close', dict(id=identifier), snapshot(engine.store)['state'])
                for text in ('Left neighbor', 'Right neighbor'):
                    change_thread(engine.store, 'save', dict(title=text, text=text, note=text), snapshot(engine.store)['state'])
                self.assertEqual(engine.client.chat_with_usage.call_count, 0)
            with self.window(path) as (window, engine):
                window.open_return_threads()
                self.wait(lambda: not window.return_threads_dialog.pending)
                shelf = window.return_threads_dialog
                writing = self.reload_open(window, shelf, identifier)
                original = deepcopy(snapshot(engine.store)['items'])
                window.input_box.setPlainText('Unsent draft / 草稿')
                marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
                window.image_composer.images = [marker]
                window.speech.begin, window.speech.finish = Mock(), Mock()
                normal = QSignalSpy(window.chat_requested)
                for language, text in (('en', MIXED + ' again'), ('zh', '窗边\u00a0一盏灯\r\n等雨停\u2028。\u2029')):
                    window.current_config['language'] = engine.config['language'] = language
                    mode = 'revise' if language == 'zh' else 'contribute'
                    if mode == 'revise':
                        writing.select_fragment(writing.fragments.item(len(writing.parts) - 1))
                    writing.mode.setCurrentIndex(writing.mode.findData(mode))
                    before_work = deepcopy(writing.parts)
                    writing.direction.setPlainText('A temporary direction, not the saved note.')
                    engine.client.chat_with_usage.return_value = dict(content=text, complete=True, usage={})
                    writing.ask_button.click()
                    self.wait(lambda: not writing.turn_id and writing.original_proposal == text)
                    sent = json.loads(engine.client.chat_with_usage.call_args.args[0][1]['content'].split('\n', 1)[1])
                    self.assertEqual(sent['mode'], mode)
                    self.assertEqual(sent['approved_work'], format_work(before_work))
                    writing.adopt_button.click()
                    writing.select_fragment(writing.fragments.item(len(writing.parts) - 1))
                    writing.draft.insertPlainText('Edited ')
                    writing.add_button.click()
                    self.update(window, writing)
                    saved = snapshot(engine.store)['items']
                    self.assertEqual(len(saved), 3)
                    self.assertEqual(saved[1:], original[1:])
                    for key in ('id', 'created_at', 'note', 'closed'):
                        self.assertEqual(saved[0][key], original[0][key])
                    self.assertEqual(saved[0]['work'], writing.parts)
                    self.assertEqual(saved[0]['work'][:3], ORIGINAL)
                    self.assertTrue(saved[0]['work'][-1]['edited'])
                    self.assertEqual(saved[0]['work'][-1]['author'], 'monika')
                    self.assertFalse(writing.dirty())
                    self.assertEqual(writing.source_thread['state'], snapshot(engine.store)['state'])
                self.assertEqual(engine.client.chat_with_usage.call_count, 2)
                self.assertEqual(normal.count(), 0)
                self.assertEqual(window.input_box.toPlainText(), 'Unsent draft / 草稿')
                self.assertIs(window.image_composer.images[0], marker)
                self.assertEqual(engine.store.all_memories(), [])
                self.assertEqual(engine.store.recent_messages(), [])
                self.assertEqual(engine.store.get_profile_value('total_chat_turns'), '0')
                window.speech.begin.assert_not_called()
                # The saved identity and Unicode survive portable export/import.
                export_user_data(engine.store, Path(tmp) / 'page.zip')
            with self.window(Path(tmp) / 'imported.db') as (window, engine):
                import_user_data(engine.store, Path(tmp) / 'page.zip')
                import_user_data(engine.store, Path(tmp) / 'page.zip')
                window.open_return_threads()
                self.wait(lambda: not window.return_threads_dialog.pending)
                shelf = window.return_threads_dialog
                writing = self.reload_open(window, shelf, identifier)
                self.assertEqual(writing.parts[:3], ORIGINAL)
                writing.title.setText('Continued after import')
                self.update(window, writing)
                self.assertEqual(len(snapshot(engine.store)['items']), 3)
                self.assertEqual(writing.source_thread['item']['id'], identifier)

    def test_save_as_new_is_explicit_and_keeps_both_works_independent(self):
        with tempfile.TemporaryDirectory(prefix='maica-page-copy-') as tmp, self.window(Path(tmp) / 'page.db') as (window, engine):
            writing, shelf, original_id = self.seed(window, engine)
            before = deepcopy(snapshot(engine.store)['items'][0])
            writing.title.setText('A separate work')
            writing.save_menu.actions()[0].trigger()
            self.assertEqual(shelf.selected_id, '')
            self.assertEqual(snapshot(engine.store)['items'], [before])
            self.save(window, engine.store, writing.parts)
            self.assertNotEqual(shelf.selected_id, original_id)
            self.assertEqual(writing.source_thread['item']['id'], shelf.selected_id)
            writing.draft.setPlainText('A new ending.')
            writing.add_button.click()
            self.update(window, writing)
            items = snapshot(engine.store)['items']
            self.assertEqual(items[0], before)
            self.assertEqual(len(items), 2)
            self.assertEqual(items[1]['work'], writing.parts)
            self.assertEqual(engine.client.chat_with_usage.call_count, 0)

    def test_full_shelf_allows_update_but_not_a_fifty_first_copy(self):
        with tempfile.TemporaryDirectory(prefix='maica-page-full-') as tmp, self.window(Path(tmp) / 'page.db') as (window, engine):
            writing, shelf, identifier = self.seed(window, engine)
            items = snapshot(engine.store)['items']
            items.extend(dict(items[0], id=str(uuid.uuid4()), title=f'Neighbor {n}') for n in range(49))
            engine.store.set_profile_value(PROFILE_KEY, encode_threads(items))
            writing = self.reload_open(window, shelf, identifier)
            writing.title.setText('Updated on a full shelf')
            self.update(window, writing)
            self.assertEqual(len(snapshot(engine.store)['items']), 50)
            self.assertEqual(snapshot(engine.store)['items'][1:], items[1:])
            writing.keep(save_as_new=True)
            replies = QSignalSpy(window.worker.threads_ready)
            shelf.save_button.click()
            self.wait(lambda: replies.count() > 0 and not shelf.pending)
            self.assertFalse(replies.at(0)[0]['ok'])
            self.assertIn('50', shelf.status.text())
            self.assertEqual(len(snapshot(engine.store)['items']), 50)
            self.assertEqual(writing.source_thread['item']['id'], identifier)
            self.assertEqual(shelf.fields()['work'], writing.parts)

    def test_deleted_edited_epoch_and_database_replaced_sources_refuse_without_rebasing(self):
        for mutation in ('delete', 'same_id_import', 'epoch', 'database'):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory(prefix='maica-page-stale-') as tmp, self.window(Path(tmp) / 'page.db') as (window, engine):
                writing, shelf, identifier = self.seed(window, engine)
                writing.title.setText('My continued version')
                writing.begin_discussion('proposal')
                writing.accept_result(dict(ok=True, turn_id='proposal', text='Unadopted ' + MIXED))
                work, binding = deepcopy(writing.parts), deepcopy(writing.source_thread)
                if mutation == 'delete':
                    change_thread(engine.store, 'delete', dict(id=identifier), snapshot(engine.store)['state'])
                elif mutation == 'same_id_import':
                    item = deepcopy(snapshot(engine.store)['items'][0])
                    item['note'] = 'Replaced by an import with the same UUID'
                    engine.store.set_profile_value(PROFILE_KEY, encode_threads([item]))
                elif mutation == 'epoch':
                    with engine.store.transaction():
                        engine.store.bump_revision(invalidate=True)
                else:
                    with engine.store.transaction():
                        engine.store.conn.execute('UPDATE runtime_state SET db_id=?', (str(uuid.uuid4()),))
                before = snapshot(engine.store)
                shelf_fields = deepcopy(shelf.fields())
                self.update(window, writing, ok=False)
                self.assertEqual(snapshot(engine.store), before)
                self.assertEqual(writing.parts, work)
                self.assertEqual(writing.title.text(), 'My continued version')
                self.assertEqual(writing.proposal.canonicalText(), 'Unadopted ' + MIXED)
                self.assertEqual(writing.source_thread, binding)
                self.assertEqual(shelf.fields(), shelf_fields)
                self.assertTrue(writing.dirty())
                self.assertEqual(engine.client.chat_with_usage.call_count, 0)
                shelf.request_storage('load')
                self.wait(lambda: not shelf.pending)
                replies = QSignalSpy(window.worker.threads_ready)
                writing.keep()
                self.assertEqual(replies.count(), 0, 'A newer shelf snapshot cannot rebase the opened source')
                self.assertEqual(snapshot(engine.store), before)
                self.assertEqual(writing.parts, work)
                self.assertEqual(writing.source_thread, binding)

    def test_busy_composition_draft_and_unadopted_proposal_boundaries(self):
        with tempfile.TemporaryDirectory(prefix='maica-page-boundaries-') as tmp, self.window(Path(tmp) / 'page.db') as (window, engine):
            writing, shelf, identifier = self.seed(window, engine)
            requests = QSignalSpy(writing.keep_requested)
            writing.draft.setPlainText('An unapplied fragment')
            writing.keep()
            self.assertEqual(requests.count(), 0)
            self.assertEqual(writing.draft.canonicalText(), 'An unapplied fragment')
            writing.draft.clear()
            QApplication.sendEvent(writing.direction, QInputMethodEvent('组合输入', []))
            writing.keep()
            self.assertEqual(requests.count(), 0)
            QApplication.sendEvent(writing.direction, QInputMethodEvent('', []))
            writing.begin_discussion('busy')
            writing.keep()
            self.assertEqual(requests.count(), 0)
            writing.accept_result(dict(ok=True, turn_id='busy', text='A separate proposal'))
            self.update(window, writing)
            self.assertEqual(writing.proposal.canonicalText(), 'A separate proposal')
            self.assertTrue(writing.dirty(), 'Saving approved work does not adopt its pending proposal')
            self.assertEqual(snapshot(engine.store)['items'][0]['work'], ORIGINAL)
            self.assertEqual(engine.client.chat_with_usage.call_count, 0)

    def test_owned_late_receipts_cannot_bind_new_pages_or_newer_edits(self):
        for change in ('reset_same_text', 'edit', 'restore_other', 'wrong_database'):
            with self.subTest(change=change), tempfile.TemporaryDirectory(prefix='maica-page-receipt-') as tmp, self.window(Path(tmp) / 'page.db') as (window, engine):
                writing, shelf, identifier = self.seed(window, engine)
                writing.title.setText('Saving this snapshot')
                window.thread_storage_requested.disconnect(window.worker.thread_action)
                captured = []
                window.thread_storage_requested.connect(lambda action, request: captured.append((action, request)))
                writing.keep()
                action, request = captured[0]
                committed = change_thread(engine.store, action, request['fields'], request['expected'])
                old_binding = deepcopy(writing.source_thread)
                if change == 'reset_same_text':
                    old_work, old_title = deepcopy(writing.parts), writing.title.text()
                    with patch('writing_desk.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
                        writing.reset()
                    writing.parts = old_work
                    writing.title.setText(old_title)
                    writing.refresh()
                elif change == 'edit':
                    writing.draft.setPlainText('Newer unsaved words')
                    writing.add_fragment()
                elif change == 'restore_other':
                    item = dict(committed['items'][0], id=str(uuid.uuid4()))
                    with patch('writing_desk.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
                        writing.restore(item, committed['state'])
                    old_binding = deepcopy(writing.source_thread)
                else:
                    committed['state']['db_id'] = 'another-database'
                work, saved = deepcopy(writing.parts), deepcopy(writing.saved)
                window._handle_threads_ready(dict(committed, ok=True, action=action, request_id=request['request_id']))
                self.assertEqual(writing.parts, work)
                self.assertEqual(writing.saved, saved)
                self.assertEqual(writing.source_thread, None if change == 'reset_same_text' else old_binding)
                window._handle_threads_ready(dict(committed, ok=True, action=action, request_id=request['request_id']))
                self.assertEqual(writing.parts, work)
                self.assertEqual(writing.saved, saved)


if __name__ == '__main__':
    unittest.main()
