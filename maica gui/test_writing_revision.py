"""Explicit single-fragment rewrites; offscreen Qt, fake providers, temporary data."""
from contextlib import closing, contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtCore import QEvent, QItemSelectionModel, QMetaObject, QSignalBlocker, QThread, Qt, Slot
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from config_defaults import DEFAULT_CONFIG
from creative_writing import format_work, writing_prompt
from data_portability import export_user_data, import_user_data
from engine import MaicaEngine
from engine_worker import GuiEngineWorker
from image_attachments import ImageAttachment
from pressed_page import PressedPage
from return_threads import snapshot, validate_fields
from store import Store
from writing_desk import WritingDesk
import test_canonical_writing as canonical_tests

APP = QApplication.instance() or QApplication([])
MIXED = 'A\u00a0player\r\nwaits\u2028[window]\u2029Last line'
ORIGINAL = [dict(author='you', text=MIXED, edited=False),
            dict(author='monika', text='Her ' + MIXED, edited=True),
            dict(author='you', text='Untouched ' + MIXED, edited=False)]


class SyntheticRevisionWorker(GuiEngineWorker):
    @Slot()
    def initialize(self):
        self.initialization_thread = QThread.currentThread()
        try:
            config = dict(DEFAULT_CONFIG, jsonl_logs_enabled=False, auto_backup_enabled=False,
                          metadata_extract_enabled=False, embedding_enabled=False, memory_embedding_enabled=False,
                          embedding_service_enabled=False, style_enabled=False, example_bank_enabled=False,
                          agent_tools_enabled=False, streaming_enabled=False, language='en',
                          auto_memory_summary_enabled=False, special_events=[])
            self.engine = MaicaEngine(config=config, db_path=self.db_path, app_dir=self.app_dir)
            self.engine.client = Mock()
            self.ready.emit(dict(ok=True))
        except Exception as exc:
            self.ready.emit(dict(ok=False, error=f'{type(exc).__name__}: {exc}'))

    @Slot()
    def data_snapshot(self):
        pass


class RevisionTests(unittest.TestCase):
    def desk(self, index=0):
        desk = WritingDesk()
        self.addCleanup(lambda: (desk.deleteLater(), APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)))
        desk.parts = deepcopy(ORIGINAL)
        desk.refresh()
        desk.select_fragment(desk.fragments.item(index))
        desk.mode.setCurrentIndex(desk.mode.findData('revise'))
        desk.direction.setPlainText('Make the image a little quieter.')
        return desk

    def propose(self, desk, text='A quiet replacement.', turn='owned'):
        desk.prompt('en')
        desk.begin_discussion(turn)
        desk.accept_result(dict(ok=True, turn_id=turn, text=text))

    def test_prompt_identifies_only_selected_original_in_both_languages(self):
        for language in ('en', 'zh'):
            desk = self.desk(1)
            payload = json.loads(desk.prompt(language).split('\n', 1)[1])
            self.assertEqual(payload['mode'], 'revise')
            self.assertEqual(payload['approved_work'], format_work(ORIGINAL))
            self.assertEqual(payload['selected_fragment'], dict(index=1, part=ORIGINAL[1]))
            self.assertIn('选中' if language == 'zh' else 'selected fragment', desk.prompt(language))
        with self.assertRaises(ValueError):
            writing_prompt(format_work(ORIGINAL), 'A direction', mode='revise')

    def test_replacement_is_explicit_single_target_and_honestly_attributed(self):
        for index in (0, 1):
            for edited in (False, True):
                with self.subTest(index=index, edited=edited):
                    desk = self.desk(index)
                    self.propose(desk, MIXED)
                    self.assertEqual(desk.parts, ORIGINAL)
                    self.assertEqual(desk.draft.canonicalText(), ORIGINAL[index]['text'])
                    self.assertIn('credits this version to Monika', desk.revision_hint.text())
                    self.assertEqual(desk.adopt_button.text(), 'Replace selected fragment')
                    if edited:
                        desk.proposal.insertPlainText('Changed ')
                    adopted = ('Changed ' if edited else '') + MIXED
                    desk.adopt_button.click()
                    expected = deepcopy(ORIGINAL)
                    expected[index] = dict(author='monika', text=adopted, edited=edited)
                    self.assertEqual(desk.parts, expected)
                    self.assertFalse(desk.pending_draft())
                    self.assertIsNone(desk.revision_target)
                    desk.adopt()
                    self.assertEqual(desk.parts, expected)

    def test_mode_switch_and_unresolved_proposal_never_reinterpret_adoption(self):
        desk = self.desk()
        desk.mark_saved(format_work(desk.parts), desk.title.text())
        self.propose(desk)
        self.assertTrue(desk.dirty())
        requests = QSignalSpy(desk.discuss_requested)
        desk.ask()
        self.assertEqual(requests.count(), 0)
        with patch('writing_desk.QMessageBox.question', return_value=QMessageBox.StandardButton.No):
            self.assertFalse(desk.confirmed_discard())
        desk.mode.setCurrentIndex(desk.mode.findData('contribute'))
        self.assertFalse(desk.adopt_button.isEnabled())
        desk.adopt()
        self.assertEqual(desk.parts, ORIGINAL)
        desk.discard_proposal()
        self.assertFalse(desk.dirty())
        self.assertIsNone(desk.revision_target)
        self.propose(desk, 'A new contribution.')
        desk.adopt()
        self.assertEqual(desk.parts[-1], dict(author='monika', text='A new contribution.', edited=False))
        desk.mode.setCurrentIndex(desk.mode.findData('discuss'))
        self.propose(desk, 'A discussion, not a fragment.')
        desk.mode.setCurrentIndex(desk.mode.findData('revise'))
        desk.adopt()
        self.assertEqual(len(desk.parts), 4)

    def test_changed_target_page_or_selection_refuses_without_losing_proposal(self):
        for blocked in ('pending_edit', 'composing', 'keyboard_edit'):
            with self.subTest(blocked_selection=blocked):
                desk = self.desk(1)
                self.propose(desk)
                desk.resize(980, 640)
                desk.show()
                APP.processEvents()
                if blocked in {'pending_edit', 'keyboard_edit'}:
                    desk.draft.insertPlainText('Unapplied ')
                else:
                    QApplication.sendEvent(desk.draft, QInputMethodEvent('组合输入', []))
                if blocked == 'keyboard_edit':
                    QTest.keyClick(desk.fragments, Qt.Key.Key_Up)
                else:
                    QTest.mouseClick(desk.fragments.viewport(), Qt.MouseButton.LeftButton,
                                     pos=desk.fragments.visualItemRect(desk.fragments.item(0)).center())
                self.assertEqual(desk.fragments.currentRow(), 1)
                self.assertEqual(desk.editing, 1)
                if blocked in {'pending_edit', 'keyboard_edit'}:
                    desk.draft.undo()
                else:
                    QApplication.sendEvent(desk.draft, QInputMethodEvent('', []))
                self.assertFalse(desk.pending_draft())
                self.assertTrue(desk.adopt_button.isEnabled())
                desk.adopt_button.click()
                expected = deepcopy(ORIGINAL)
                expected[1] = dict(author='monika', text='A quiet replacement.', edited=False)
                self.assertEqual(desk.parts, expected)
        desk = self.desk(1)
        self.propose(desk)
        desk.show()
        APP.processEvents()
        QTest.keyClick(desk.fragments, Qt.Key.Key_Down)
        self.assertEqual(desk.fragments.currentRow(), 2)
        self.assertEqual(desk.editing, 2)
        self.assertFalse(desk.adopt_button.isEnabled())
        self.assertEqual(desk.draft.canonicalText(), ORIGINAL[2]['text'])
        desk.new_button.click()
        self.assertEqual(desk.fragments.currentRow(), -1)
        self.assertIsNone(desk.editing)
        for change in ('selection', 'text', 'title', 'remove', 'same_work_new_generation', 'during_request'):
            with self.subTest(change=change):
                desk = self.desk(1)
                if change == 'during_request':
                    desk.prompt('en')
                    desk.begin_discussion('owned')
                    desk.parts[0]['text'] += '!'
                    desk.accept_result(dict(ok=True, turn_id='owned', text='A quiet replacement.'))
                else:
                    self.propose(desk)
                if change == 'selection':
                    desk.select_fragment(desk.fragments.item(0))
                elif change == 'text':
                    desk.parts[0]['text'] += '!'
                elif change == 'title':
                    desk.title.setText('Another page title')
                elif change == 'remove':
                    desk.remove_fragment()
                elif change == 'same_work_new_generation':
                    desk.draft.setPlainText('Local temporary revision.')
                    desk.add_fragment()
                    desk.select_fragment(desk.fragments.item(1))
                    desk.draft.setPlainText(ORIGINAL[1]['text'])
                    desk.add_fragment()
                    desk.parts[1]['edited'] = ORIGINAL[1]['edited']
                    desk.select_fragment(desk.fragments.item(1))
                    self.assertEqual(desk.parts, ORIGINAL)
                changed = deepcopy(desk.parts)
                desk.adopt()
                self.assertEqual(desk.parts, changed)
                self.assertEqual(desk.proposal.canonicalText(), 'A quiet replacement.')
                self.assertIn('changed', desk.status.text())
                self.assertTrue(desk.dirty())

    def test_actual_highlight_current_and_target_agree_after_blocked_mouse_keys(self):
        def selected(desk, index):
            self.assertEqual(desk.fragments.currentRow(), index)
            self.assertEqual([desk.fragments.row(item) for item in desk.fragments.selectedItems()],
                             [] if index == -1 else [index])
            self.assertEqual(desk.editing, None if index == -1 else index)

        def attempt(desk, gesture):
            if gesture == 'mouse':
                QTest.mouseClick(desk.fragments.viewport(), Qt.MouseButton.LeftButton,
                                 pos=desk.fragments.visualItemRect(desk.fragments.item(0)).center())
            else:
                QTest.keyClick(desk.fragments, Qt.Key.Key_Up)

        for gesture in ('mouse', 'keyboard'):
            for block in ('draft', 'ime'):
                for operation in ('replace', 'remove'):
                    with self.subTest(gesture=gesture, block=block, operation=operation):
                        desk = self.desk(1)
                        self.propose(desk, MIXED)
                        desk.show()
                        APP.processEvents()
                        selected(desk, 1)
                        if block == 'draft':
                            QTest.keyClicks(desk.draft, 'unapplied')
                            self.assertFalse(desk.adopt_button.isEnabled())
                        else:
                            QApplication.sendEvent(desk.draft, QInputMethodEvent('组合输入', []))
                            self.assertTrue(desk.composing())
                        attempt(desk, gesture)
                        selected(desk, 1)
                        self.assertTrue(desk.remove_button.isEnabled())
                        desk.adopt()
                        self.assertEqual(desk.parts, ORIGINAL)
                        if block == 'draft':
                            QTest.keyClick(desk.draft, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
                            selected(desk, 1)
                            self.assertFalse(desk.pending_draft())
                            self.assertTrue(desk.adopt_button.isEnabled())
                            QTest.keyClick(desk.draft, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
                            self.assertTrue(desk.pending_draft())
                            self.assertFalse(desk.adopt_button.isEnabled())
                            attempt(desk, gesture)
                            selected(desk, 1)
                            QTest.keyClick(desk.draft, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
                        else:
                            desk.remove_fragment()
                            self.assertEqual(desk.parts, ORIGINAL)
                            QApplication.sendEvent(desk.draft, QInputMethodEvent('', []))
                        selected(desk, 1)
                        self.assertFalse(desk.pending_draft())
                        self.assertFalse(desk.composing())
                        self.assertTrue(desk.adopt_button.isEnabled())
                        expected = deepcopy(ORIGINAL)
                        if operation == 'replace':
                            desk.adopt_button.click()
                            expected[1] = dict(author='monika', text=MIXED, edited=False)
                            selected(desk, 1)
                        else:
                            desk.remove_button.click()
                            del expected[1]
                            selected(desk, -1)
                        self.assertEqual(desk.parts, expected)
            # Valid selection must still change the target and invalidate the
            # previous rewrite, rather than restoring every click/arrow.
            desk = self.desk(1)
            self.propose(desk)
            desk.show()
            APP.processEvents()
            attempt(desk, gesture)
            selected(desk, 0)
            self.assertFalse(desk.adopt_button.isEnabled())
            self.assertTrue(desk.remove_button.isEnabled())
            desk.remove_button.click()
            self.assertEqual(desk.parts, ORIGINAL[1:])
            selected(desk, -1)
            desk = self.desk(1)
            self.propose(desk)
            desk.show()
            APP.processEvents()
            QTest.keyClicks(desk.draft, 'unapplied')
            attempt(desk, gesture)
            selected(desk, 1)
            desk.remove_button.click()
            self.assertEqual(desk.parts, [ORIGINAL[0], ORIGINAL[2]])
            selected(desk, -1)

        for mismatch in ('current', 'selected', 'no_selection', 'role'):
            with self.subTest(inconsistent_selection=mismatch):
                desk = self.desk(1)
                self.propose(desk)
                with QSignalBlocker(desk.fragments):
                    if mismatch == 'current':
                        desk.fragments.setCurrentRow(0, QItemSelectionModel.SelectionFlag.NoUpdate)
                    elif mismatch == 'selected':
                        desk.fragments.selectionModel().select(
                            desk.fragments.model().index(0, 0), QItemSelectionModel.SelectionFlag.ClearAndSelect)
                    elif mismatch == 'no_selection':
                        desk.fragments.clearSelection()
                    else:
                        desk.fragments.item(1).setData(Qt.ItemDataRole.UserRole, 0)
                desk.update_controls()
                self.assertFalse(desk.adopt_button.isEnabled())
                self.assertFalse(desk.remove_button.isEnabled())
                with self.assertRaisesRegex(ValueError, 'Select'):
                    desk.prompt('en')
                desk.adopt()
                desk.remove_fragment()
                self.assertEqual(desk.parts, ORIGINAL)
                self.assertEqual(desk.proposal.canonicalText(), 'A quiet replacement.')

        from reading_desk import ReadingDeskDialog
        dialog = ReadingDeskDialog()
        self.addCleanup(lambda: (dialog.deleteLater(), APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)))
        desk = dialog.writing
        desk.parts = deepcopy(ORIGINAL)
        desk.refresh()
        desk.select_fragment(desk.fragments.item(1))
        desk.mode.setCurrentIndex(desk.mode.findData('revise'))
        desk.direction.setPlainText('Keep the image.')
        self.propose(desk, MIXED)
        requests = QSignalSpy(desk.discuss_requested)
        QTest.keyClicks(desk.draft, 'unapplied')
        with patch('writing_desk.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            desk.new_button.click()
        selected(desk, -1)
        self.assertEqual(desk.fragments.selectedIndexes(), [])
        self.assertEqual(desk.draft.canonicalText(), '')
        self.assertEqual(desk.parts, ORIGINAL)
        self.assertEqual(desk.proposal.canonicalText(), MIXED)
        self.assertFalse(desk.adopt_button.isEnabled())
        self.assertFalse(desk.remove_button.isEnabled())
        dialog.close()
        dialog.show()
        APP.processEvents()
        self.assertEqual(desk.parts, ORIGINAL)
        self.assertEqual(desk.proposal.canonicalText(), MIXED)
        self.assertTrue(desk.dirty())
        self.assertEqual(requests.count(), 0)

    def test_identical_paste_and_length_validation_read_final_canonical_source(self):
        def paste(editor, text):
            editor.selectAll()
            APP.clipboard().setText(text)
            QTest.keyClick(editor, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)

        desk = self.desk(1)
        self.propose(desk, MIXED)
        paste(desk.draft, ORIGINAL[1]['text'])
        self.assertFalse(desk.pending_draft())
        self.assertTrue(desk.revision_matches())
        self.assertTrue(desk.adopt_button.isEnabled())
        paste(desk.draft, ORIGINAL[1]['text'] + '!')
        self.assertTrue(desk.pending_draft())
        self.assertFalse(desk.adopt_button.isEnabled())
        QTest.keyClick(desk.draft, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertTrue(desk.adopt_button.isEnabled())
        QTest.keyClick(desk.draft, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        self.assertFalse(desk.adopt_button.isEnabled())
        QTest.keyClick(desk.draft, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        desk.adopt_button.click()
        expected = deepcopy(ORIGINAL)
        expected[1] = dict(author='monika', text=MIXED, edited=False)
        self.assertEqual(desk.parts, expected)

        prefix = len(format_work([dict(author='monika', text='', edited=False)]))
        for length in (2400, 2401):
            with self.subTest(total_length=length):
                desk = self.desk(0)
                desk.parts = [dict(author='you', text=MIXED, edited=False)]
                desk.editing = None
                desk.draft.clear()
                desk.refresh()
                desk.select_fragment(desk.fragments.item(0))
                raw = 'x' * (length - prefix - 2) + '\r\n'
                self.propose(desk, raw)
                observations = []
                desk.proposal.textChanged.connect(
                    lambda desk=desk: observations.append((desk.proposal.canonicalText(), desk.adopt_button.isEnabled())))
                paste(desk.proposal, raw)
                self.assertEqual(observations, [(raw, length == 2400)])
                self.assertEqual(desk.proposal.canonicalText(), raw)
                self.assertEqual(desk.adopt_button.isEnabled(), length == 2400)
                before = deepcopy(desk.parts)
                desk.adopt()
                if length == 2400:
                    self.assertEqual(desk.parts, [dict(author='monika', text=raw, edited=False)])
                    self.assertEqual(len(format_work(desk.parts)), 2400)
                else:
                    self.assertEqual(desk.parts, before)
                    self.assertIn('exceeds', desk.status.text())

    def test_cancel_failed_late_duplicate_and_busy_changes_never_replace(self):
        desk = self.desk()
        for error in ({'cancelled': True}, {'error': 'Synthetic failure'}):
            desk.begin_discussion('owned')
            self.assertFalse(desk.fragments.isEnabled())
            stopped = QSignalSpy(desk.stop_requested)
            desk.ask()
            self.assertEqual(stopped.count(), 1)
            desk.accept_result(dict(ok=True, turn_id='old', text='Late wrong target.'))
            self.assertEqual(desk.turn_id, 'owned')
            desk.accept_result(dict(error, ok=False, turn_id='owned'))
            self.assertEqual(desk.parts, ORIGINAL)
            self.assertFalse(desk.adopt_button.isEnabled())
        self.propose(desk, turn='next')
        desk.accept_result(dict(ok=True, turn_id='owned', text='Too late.'))
        self.assertEqual(desk.proposal.canonicalText(), 'A quiet replacement.')
        desk.adopt()
        expected = deepcopy(desk.parts)
        desk.accept_result(dict(ok=True, turn_id='next', text='Duplicate.'))
        self.assertEqual(desk.parts, expected)
        desk.mark_saved(format_work(desk.parts), desk.title.text())
        desk.reset()
        self.assertIsNone(desk.revision_target)

    def test_missing_target_direction_composition_and_size_limits_are_explicit(self):
        desk = self.desk()
        desk.new_fragment()
        with self.assertRaisesRegex(ValueError, 'Select'):
            desk.prompt('en')
        desk.select_fragment(desk.fragments.item(0))
        desk.direction.clear()
        with self.assertRaisesRegex(ValueError, 'direction'):
            desk.prompt('en')
        desk.direction.setPlainText('Shorten it.')
        desk.draft.insertPlainText('Unapplied ')
        with self.assertRaisesRegex(ValueError, 'apply'):
            desk.prompt('en')
        desk.draft.setPlainText(ORIGINAL[0]['text'])
        QApplication.sendEvent(desk.direction, QInputMethodEvent('组合输入', []))
        with self.assertRaisesRegex(ValueError, 'composing'):
            desk.prompt('zh')
        QApplication.sendEvent(desk.direction, QInputMethodEvent('', []))
        for invalid in ('', ' ' * 4, 'x' * 2401):
            self.propose(desk, invalid)
            self.assertFalse(desk.adopt_button.isEnabled())
            self.assertEqual(desk.parts, ORIGINAL)
            self.assertIn('Original unchanged', desk.status.text())
            desk.discard_proposal()
        self.propose(desk)
        QApplication.sendEvent(desk.proposal, QInputMethodEvent('组合输入', []))
        desk.adopt()
        self.assertEqual(desk.parts, ORIGINAL)
        QApplication.sendEvent(desk.proposal, QInputMethodEvent('', []))
        desk.draft.insertPlainText('A later unapplied edit ')
        desk.adopt()
        self.assertEqual(desk.parts, ORIGINAL)
        self.assertIn('unapplied', desk.status.text())
        self.assertEqual(desk.proposal.canonicalText(), 'A quiet replacement.')
        with patch('writing_desk.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            self.assertTrue(desk.restore(dict(title='Restored page', note='', work=deepcopy(ORIGINAL))))
        self.assertIsNone(desk.revision_target)


class RevisionWindowTests(unittest.TestCase):
    wait = canonical_tests.CanonicalWindowTests.wait
    save = canonical_tests.CanonicalWindowTests.save

    @contextmanager
    def window(self, path):
        from gui_app import MainWindow
        with (patch('gui_app.GuiEngineWorker', SyntheticRevisionWorker),
              patch('urllib.request.urlopen', side_effect=AssertionError('No actual provider in revision tests'))):
            window = MainWindow(db_path=path, safe_test_mode=True)
            try:
                # Keep synthetic initialization on its QObject's owning thread.
                window.thread.started.disconnect(window.worker.initialize)
                self.assertTrue(QMetaObject.invokeMethod(
                    window.worker, 'initialize', Qt.ConnectionType.QueuedConnection))
                window.show()
                self.wait(lambda: window.backend_ready_result is not None)
                self.assertTrue(window.backend_ready_result.get('ok'), window.backend_ready_result)
                self.assertEqual(window.worker.initialization_thread, window.thread)
                self.assertNotEqual(window.worker.initialization_thread, APP.thread())
                window.tts_enabled = False
                yield window, window.worker.engine
            finally:
                if window.reading_dialog:
                    window.reading_dialog.writing.confirmed_discard = Mock(return_value=True)
                window.image_composer.images = []
                window.close()
                self.wait(lambda: not window.thread.isRunning())
                window.deleteLater()
                APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_failed_fixture_initialization_still_finishes_its_worker_thread(self):
        from gui_app import MainWindow
        finished = []

        def capture_window(*args, **kwargs):
            window = MainWindow(*args, **kwargs)
            finished.append(QSignalSpy(window.thread.finished))
            return window

        with (tempfile.TemporaryDirectory(prefix='maica-fixture-failure-') as tmp,
              patch('gui_app.MainWindow', side_effect=capture_window),
              patch(__name__ + '.MaicaEngine', side_effect=RuntimeError('Synthetic startup failure'))):
            with self.assertRaisesRegex(AssertionError, 'Synthetic startup failure'):
                with self.window(Path(tmp) / 'test.db'):
                    self.fail('Failed initialization must not yield a usable window')
        self.assertEqual(len(finished), 1)
        self.assertEqual(finished[0].count(), 1)

    def test_two_worker_engine_rewrites_roundtrip_and_explicit_continuation(self):
        with tempfile.TemporaryDirectory(prefix='maica-rewrite-') as tmp:
            base = Path(tmp)
            with self.window(base / 'source.db') as (window, engine):
                window.open_reading_desk()
                desk = window.reading_dialog.writing
                desk.parts = deepcopy(ORIGINAL)
                desk.title.setText('Our revised page')
                desk.refresh()
                window.input_box.setPlainText('My untouched main draft / 草稿')
                marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
                window.image_composer.images = [marker]
                normal = QSignalSpy(window.chat_requested)
                for index, language, text in ((0, 'en', 'A quiet lamp\u00a0waits\r\nby the window\u2028again\u2029.'),
                                               (1, 'zh', '一盏灯\u00a0留在\r\n窗边\u2028等雨停\u2029。')):
                    window.current_config['language'] = engine.config['language'] = language
                    desk.select_fragment(desk.fragments.item(index))
                    desk.mode.setCurrentIndex(desk.mode.findData('revise'))
                    desk.direction.setPlainText('更轻一点。' if language == 'zh' else 'A quieter image.')
                    engine.client.chat_with_usage.return_value = dict(content=text, complete=True, usage={})
                    before = deepcopy(desk.parts)
                    with patch.object(window, '_composer_is_composing', return_value=True):
                        desk.ask()
                    self.assertEqual(engine.client.chat_with_usage.call_count, index)
                    desk.ask_button.click()
                    self.wait(lambda: not desk.turn_id and desk.original_proposal == text)
                    self.assertEqual(desk.parts, before)
                    sent = engine.client.chat_with_usage.call_args.args[0]
                    payload = json.loads(sent[1]['content'].split('\n', 1)[1])
                    self.assertEqual(payload['selected_fragment'], dict(index=index, part=before[index]))
                    self.assertEqual(payload['mode'], 'revise')
                    desk.adopt_button.click()
                    expected = deepcopy(before)
                    expected[index] = dict(author='monika', text=text, edited=False)
                    self.assertEqual(desk.parts, expected)
                self.assertEqual(normal.count(), 0)
                self.assertEqual(engine.client.chat_with_usage.call_count, 2)
                self.assertEqual(window.input_box.toPlainText(), 'My untouched main draft / 草稿')
                self.assertIs(window.image_composer.images[0], marker)
                self.assertEqual(engine.store.all_memories(), [])
                self.assertEqual(engine.store.recent_messages(), [])
                self.assertEqual(engine.store.get_profile_value('total_chat_turns'), '0')
                self.assertEqual(engine.store.conn.execute('SELECT COUNT(*) FROM messages WHERE purpose="creative"').fetchone()[0], 4)
                work = deepcopy(desk.parts)
                desk.keep()
                self.wait(lambda: not window.return_threads_dialog.pending)
                self.save(window, engine.store, work)
                identifier = window.return_threads_dialog.selected_id
                export_user_data(engine.store, base / 'page.zip')
            with self.window(base / 'source.db') as (window, engine):
                window.open_return_threads()
                self.wait(lambda: not window.return_threads_dialog.pending)
                shelf = window.return_threads_dialog
                shelf.load_item(identifier)
                self.assertFalse(shelf.dirty())
                self.save(window, engine.store, work)
                shelf.open_shared_page()
                self.assertEqual(window.reading_dialog.writing.parts, work)
                self.assertEqual(engine.client.chat_with_usage.call_count, 0)
            with closing(Store(base / 'target.db')) as target:
                import_user_data(target, base / 'page.zip')
                import_user_data(target, base / 'page.zip')
                self.assertEqual([item['work'] for item in snapshot(target)['items']], [work])
            with self.window(base / 'target.db') as (window, engine):
                window.open_return_threads()
                self.wait(lambda: not window.return_threads_dialog.pending)
                shelf = window.return_threads_dialog
                shelf.load_item(identifier)
                self.assertFalse(shelf.dirty())
                self.save(window, engine.store, work)
                shelf.open_shared_page()
                self.assertEqual(engine.client.chat_with_usage.call_count, 0)
                engine.client.chat_with_usage.return_value = dict(content='A deliberate continuation.', complete=True, usage={})
                shelf.request_discussion()
                self.wait(lambda: engine.client.chat_with_usage.call_count == 1 and not shelf.turn_id)
                payload = json.loads(engine.client.chat_with_usage.call_args.args[0][1]['content'].split('\n', 1)[1])
                self.assertEqual(payload['approved_work'], format_work(work))
                window.export_writing_page(format_work(work))
                page = window._pressed_pages[-1]
                page.date = '2026-10-10'
                output = base / 'revised.txt'
                with patch('pressed_page.QFileDialog.getSaveFileName', return_value=(str(output), '')):
                    page.export('txt')
                self.assertEqual(output.read_bytes(), PressedPage(format_work(work), 'Our revised page', '', '2026-10-10').to_text().encode('utf-8'))
                page.close()
                fields = shelf.fields()
                fields['text'] += '!'
                with self.assertRaisesRegex(ValueError, 'disagree'):
                    validate_fields(fields)


if __name__ == '__main__':
    unittest.main()
