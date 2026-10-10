"""Fixed Unicode fixtures, fake requests and temporary data; never private state."""
from contextlib import contextmanager
from copy import deepcopy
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
from PySide6.QtCore import QEvent, QMimeData, QSignalBlocker, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication
from canonical_text import CanonicalTextEdit
from creative_writing import format_work
from data_portability import export_user_data, import_user_data
from pressed_page import PressedPage, export_page
from return_threads import change_thread, snapshot, validate_fields
from return_threads_dialog import ReturnThreadsDialog
from store import Store
from writing_desk import WritingDesk

APP = QApplication.instance() or QApplication([])
FIXTURES = ('A\u00a0player waits. [window]', 'A player\r\nwaits. [window]',
            'A player\u2028waits. [window]', 'A player\u2029Last line')


class CanonicalWritingTests(unittest.TestCase):
    def editor(self, text):
        editor = CanonicalTextEdit(text)
        self.addCleanup(self.dispose, editor)
        return editor

    def dispose(self, widget):
        widget.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def append(self, editor, text):
        cursor = editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)

    def test_untouched_proposal_and_real_edit_or_undo_keep_source_and_attribution(self):
        for raw in FIXTURES:
            with self.subTest(raw=repr(raw)):
                for edited in (False, True):
                    desk = WritingDesk()
                    self.addCleanup(self.dispose, desk)
                    desk.begin_discussion('owned')
                    desk.accept_result(dict(ok=True, turn_id='owned', text=raw))
                    self.append(desk.proposal, '!')
                    desk.proposal.undo()
                    self.assertEqual(desk.proposal.canonicalText(), raw)
                    if edited:
                        self.append(desk.proposal, '!')
                    desk.adopt()
                    self.assertEqual(desk.parts, [dict(author='monika', text=raw + ('!' if edited else ''), edited=edited)])
                    desk.select_fragment(desk.fragments.item(0))
                    self.assertFalse(desk.pending_draft())
                    desk.add_fragment()
                    self.assertEqual(desk.parts[0]['edited'], edited)

    def test_local_edit_preserves_untouched_unicode_spans_and_partial_undo(self):
        raw = '😀 A\u00a0player\r\nwaits\u2028[window]\u2029Last line\r\n'
        editor = self.editor(raw)
        self.append(editor, '!')
        cursor = editor.textCursor()
        cursor.setPosition(0)
        cursor.insertText('Start ')
        self.assertEqual(editor.canonicalText(), 'Start ' + raw + '!')
        editor.undo()
        self.assertEqual(editor.canonicalText(), raw + '!')
        editor.undo()
        self.assertEqual(editor.canonicalText(), raw)
        editor.redo()
        self.assertEqual(editor.canonicalText(), raw + '!')
        cursor = editor.textCursor()
        cursor.beginEditBlock()
        cursor.setPosition(0)
        cursor.insertText('Before ')
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(' After')
        cursor.endEditBlock()
        self.assertEqual(editor.canonicalText(), 'Before ' + raw + '! After')
        editor.undo()
        self.assertEqual(editor.canonicalText(), raw + '!')
        editor.redo()
        self.assertEqual(editor.canonicalText(), 'Before ' + raw + '! After')

    def test_paste_preserves_raw_line_endings_and_new_edit_drops_only_redo_branch(self):
        editor = self.editor('One\r\nTwo\nThree')
        editor.selectAll()
        mime = QMimeData()
        mime.setText('Paste\u00a0here\r\nNext\u2028line')
        editor.insertFromMimeData(mime)
        self.assertEqual(editor.canonicalText(), mime.text())
        editor.undo()
        self.assertEqual(editor.canonicalText(), 'One\r\nTwo\nThree')
        self.append(editor, '!')
        self.assertEqual(editor.canonicalText(), 'One\r\nTwo\nThree!')
        editor.undo()
        self.assertEqual(editor.canonicalText(), 'One\r\nTwo\nThree')

    def test_text_notifications_never_expose_transient_source_endings(self):
        for raw in (*FIXTURES, '😀\u00a0one\r\ntwo\u2028three\u2029four'):
            with self.subTest(raw=repr(raw)):
                editor = self.editor('Before')
                observations = []
                editor.textChanged.connect(lambda editor=editor: observations.append(editor.canonicalText()))
                editor.setPlainText(raw)
                self.assertEqual(observations, [raw])
                observations.clear()
                editor.selectAll()
                APP.clipboard().setText(raw)
                QTest.keyClick(editor, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
                self.assertEqual(observations, [raw])
                editor.moveCursor(QTextCursor.MoveOperation.End)
                observations.clear()
                QTest.keyClicks(editor, '!')
                self.assertEqual(observations, [raw + '!'])
                observations.clear()
                QTest.keyClick(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
                self.assertEqual(observations, [raw])
                observations.clear()
                QTest.keyClick(editor, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
                self.assertEqual(observations, [raw + '!'])
                observations.clear()
                with QSignalBlocker(editor):
                    editor.setPlainText(raw)
                self.assertEqual(observations, [])
                self.assertEqual(editor.canonicalText(), raw)

    def test_coalesced_edits_keep_repeated_paragraph_provenance_and_insert_once(self):
        editor = self.editor('x\r\nx\n')
        cursor = editor.textCursor()
        cursor.beginEditBlock()
        cursor.deleteChar()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText('x')
        cursor.endEditBlock()
        self.assertEqual(editor.canonicalText(), '\r\nx\nx')
        editor.undo()
        self.assertEqual(editor.canonicalText(), 'x\r\nx\n')
        editor.redo()
        self.assertEqual(editor.canonicalText(), '\r\nx\nx')
        editor = self.editor('AB')
        cursor = editor.textCursor()
        cursor.beginEditBlock()
        editor.insertPlainText('X\r\n')
        cursor.endEditBlock()
        self.assertEqual(editor.canonicalText(), 'X\r\nAB')
        editor.undo()
        self.assertEqual(editor.canonicalText(), 'AB')
        editor.redo()
        self.assertEqual(editor.canonicalText(), 'X\r\nAB')

    def test_deliberate_replacement_does_not_restore_removed_canonical_characters(self):
        editor = self.editor('A\u00a0B\r\nC\u2028D')
        cursor = editor.textCursor()
        cursor.setPosition(1)
        cursor.setPosition(2, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(' ')
        self.assertEqual(editor.canonicalText(), 'A B\r\nC\u2028D')
        cursor.setPosition(3)
        cursor.setPosition(4, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText('\n')
        self.assertEqual(editor.canonicalText(), 'A B\nC\u2028D')
        editor.undo()
        self.assertEqual(editor.canonicalText(), 'A B\r\nC\u2028D')
        editor.redo()
        self.assertEqual(editor.canonicalText(), 'A B\nC\u2028D')

    def test_saved_creative_metadata_edits_do_not_reencode_source_or_relax_validation(self):
        for raw in FIXTURES:
            with self.subTest(raw=repr(raw)):
                work = [dict(author='monika', text=raw, edited=False)]
                desk = ReturnThreadsDialog()
                self.addCleanup(self.dispose, desk)
                desk.items = [dict(id='test', title='Original', text=format_work(work), note='note\u00a0here\r\nend',
                                   purpose='creative', work=work, closed=False)]
                desk.load_item('test')
                self.assertFalse(desk.dirty())
                desk.title.setText('Changed title')
                self.append(desk.note, '!')
                fields = desk.fields()
                self.assertEqual(fields['text'], format_work(work))
                self.assertEqual(fields['note'], 'note\u00a0here\r\nend!')
                validate_fields(fields)
                fields['text'] += 'Not in the attributed work'
                with self.assertRaisesRegex(ValueError, 'disagree'):
                    validate_fields(fields)


class CanonicalWindowTests(unittest.TestCase):
    def wait(self, predicate):
        deadline = time.monotonic() + 8
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(20)
        self.assertTrue(predicate())

    def save(self, window, store, work):
        shelf = window.return_threads_dialog
        replies = QSignalSpy(window.worker.threads_ready)
        shelf.request_storage('save')
        request_id = shelf.pending
        self.assertTrue(request_id, 'Save must reach the actual worker')
        self.wait(lambda: not shelf.pending and replies.count() > 0)
        result = replies.at(replies.count() - 1)[0]
        self.assertEqual(result['request_id'], request_id)
        self.assertEqual(result['action'], 'save')
        self.assertTrue(result['ok'], result.get('error'))
        self.assertFalse(result.get('error'))
        saved = next(item for item in snapshot(store)['items'] if item['id'] == shelf.selected_id)
        self.assertEqual(saved['text'], format_work(work))
        self.assertEqual(saved['work'], work)

    @contextmanager
    def window(self, path):
        from gui_app import MainWindow
        store = Store(path)
        def initialize(worker):
            worker.engine = SimpleNamespace(store=store, config={}, close=lambda: None)
            worker.ready.emit({'ok': True})
        try:
            with (patch('gui_app.GuiEngineWorker.initialize', autospec=True, side_effect=initialize),
                  patch('gui_app.GuiEngineWorker.data_snapshot', autospec=True),
                  patch('urllib.request.urlopen', side_effect=AssertionError('No cloud in canonical tests'))):
                window = MainWindow(db_path=path, safe_test_mode=True)
                window.show()
                self.wait(lambda: window.backend_ready_result is not None)
                window.open_return_threads()
                self.wait(lambda: not window.return_threads_dialog.pending)
                try:
                    yield window, store
                finally:
                    if window.reading_dialog:
                        window.reading_dialog.writing.confirmed_discard = Mock(return_value=True)
                    window.close()
                    self.wait(lambda: not window.thread.isRunning())
                    window.deleteLater()
                    APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        finally:
            store.close()

    def test_save_restart_portable_import_continue_and_exact_utf8_export(self):
        for raw in FIXTURES:
            with self.subTest(raw=repr(raw)), tempfile.TemporaryDirectory(prefix='maica-unicode-') as tmp:
                base = Path(tmp)
                work = [dict(author='you', text=raw, edited=False),
                        dict(author='monika', text='Her ' + raw, edited=False),
                        dict(author='monika', text='Revised ' + raw, edited=True)]
                expected = format_work(work)
                with self.window(base / 'source.db') as (window, store):
                    window.open_reading_desk()
                    writing = window.reading_dialog.writing
                    writing.parts = deepcopy(work)
                    writing.title.setText('Unicode page')
                    writing.refresh()
                    writing.keep()
                    shelf = window.return_threads_dialog
                    self.save(window, store, work)
                    self.assertFalse(writing.dirty())
                    identifier = shelf.selected_id
                    self.assertEqual(snapshot(store)['items'][0]['work'], work)
                # A genuinely new MainWindow and Store, not a recycled editor.
                with self.window(base / 'source.db') as (window, store):
                    shelf = window.return_threads_dialog
                    shelf.load_item(identifier)
                    self.assertFalse(shelf.dirty())
                    self.save(window, store, work)
                    self.assertEqual(shelf.selected_id, identifier)
                    export_user_data(store, base / 'source.zip')
                target = Store(base / 'target.db')
                try:
                    import_user_data(target, base / 'source.zip')
                    import_user_data(target, base / 'source.zip')
                    self.assertEqual(len(snapshot(target)['items']), 1)
                    self.assertEqual(snapshot(target)['items'][0]['work'], work)
                finally:
                    target.close()
                with self.window(base / 'target.db') as (window, store):
                    shelf = window.return_threads_dialog
                    shelf.load_item(identifier)
                    self.assertFalse(shelf.dirty())
                    self.save(window, store, work)
                    self.assertEqual(shelf.selected_id, identifier)
                    self.assertEqual(shelf.fields()['text'], expected)
                    window.creative_requested.disconnect(window.worker.creative)
                    window.chat_requested.disconnect(window.worker.chat)
                    requests = []
                    def reply(prompt, turn_id):
                        requests.append(json.loads(prompt.split('\n', 1)[1]))
                        window._handle_result(dict(ok=True, purpose='creative', turn_id=turn_id,
                                                  text='Next ' + raw, emotion='gentle'))
                    window.creative_requested.connect(reply)
                    shelf.open_shared_page()
                    self.assertEqual(requests, [])
                    writing = window.reading_dialog.writing
                    self.assertEqual(writing.parts, work)
                    shelf.request_discussion()
                    self.assertEqual(len(requests), 1)
                    self.assertEqual(requests[0]['approved_work'], expected)
                    window.export_writing_page(expected)
                    page = window._pressed_pages[-1]
                    page.date = '2026-10-10'
                    output = base / 'original.txt'
                    with patch('pressed_page.QFileDialog.getSaveFileName', return_value=(str(output), '')):
                        page.export('txt')
                    self.assertEqual(output.read_bytes(), PressedPage(expected, 'Unicode page', '', '2026-10-10').to_text().encode('utf-8'))
                    page.close()
                    window.discuss_writing()
                    self.assertEqual(len(requests), 2)
                    writing.adopt()
                    continued = [*work, dict(author='monika', text='Next ' + raw, edited=False)]
                    self.assertEqual(writing.parts, continued)
                    window.export_writing_page(format_work(continued))
                    page = window._pressed_pages[-1]
                    page.date = '2026-10-10'
                    with patch('pressed_page.QFileDialog.getSaveFileName', return_value=(str(output), '')):
                        page.export('txt')
                    self.assertEqual(output.read_bytes(), PressedPage(format_work(continued), 'Unicode page', '', '2026-10-10').to_text().encode('utf-8'))
                    self.assertFalse(writing.dirty())
                    page.close()

    def test_late_save_and_export_acknowledgements_do_not_mark_new_work_saved(self):
        with tempfile.TemporaryDirectory(prefix='maica-late-canonical-') as tmp:
            base = Path(tmp)
            with self.window(base / 'source.db') as (window, store):
                window.open_reading_desk()
                writing = window.reading_dialog.writing
                writing.title.setText('Kept')
                writing.draft.setPlainText('A\u00a0player\r\nwaits\u2028here')
                writing.add_fragment()
                writing.keep()
                shelf = window.return_threads_dialog
                window.thread_storage_requested.disconnect(window.worker.thread_action)
                requests = []
                window.thread_storage_requested.connect(lambda action, request: requests.append((action, request)))
                shelf.request_storage('save')
                action, request = requests[0]
                committed = change_thread(store, action, request['fields'], request['expected'])
                writing.draft.setPlainText('Changed while saving.')
                writing.add_fragment()
                window._handle_threads_ready(dict(committed, ok=True, action=action, request_id=request['request_id']))
                self.assertTrue(writing.dirty())
                old = format_work(writing.parts)
                window.export_writing_page(old)
                page = window._pressed_pages[-1]
                output = base / 'late.txt'
                def delayed_export(snapshot, target, format):
                    export_page(snapshot, target, format)
                    writing.draft.setPlainText('Changed during export.')
                    writing.add_fragment()
                with (patch('pressed_page.QFileDialog.getSaveFileName', return_value=(str(output), '')),
                      patch('pressed_page.export_page', side_effect=delayed_export)):
                    page.export('txt')
                self.assertTrue(writing.dirty())
                self.assertIn(old.encode('utf-8'), output.read_bytes())
                self.assertNotIn(b'Changed during export.', output.read_bytes())
                page.close()


if __name__ == '__main__':
    unittest.main()
