"""Offscreen shared-page interactions; fake requests, never a provider or microphone."""
import os
from contextlib import contextmanager
from pathlib import Path
import sys
import unittest
import time
import tempfile
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from PySide6.QtCore import QEvent
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtTest import QSignalSpy, QTest
from creative_writing import format_work
from image_attachments import ImageAttachment
from writing_desk import WritingDesk
from pressed_page import PressedPage
import test_reading_desk as reading_tests
import test_return_threads as thread_tests

APP = QApplication.instance() or QApplication([])


class WritingDeskTests(unittest.TestCase):
    def setUp(self):
        self.desk = WritingDesk()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.desk.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def opening(self):
        self.desk.title.setText('A window')
        self.desk.draft.setPlainText('  原文。\n\nA player waits.')
        self.desk.add_fragment()

    def test_local_edits_adoption_and_attributed_export_do_not_request(self):
        requests = QSignalSpy(self.desk.discuss_requested)
        self.opening()
        self.desk.begin_discussion('owned')
        self.desk.accept_result({'ok': True, 'turn_id': 'owned', 'text': '  Her line.\n\n[Window]'})
        self.assertEqual(len(self.desk.parts), 1)
        self.desk.proposal.setPlainText('  Her revised line.\n\n[Window]')
        self.desk.adopt()
        self.assertTrue(self.desk.parts[1]['edited'])
        self.assertEqual(self.desk.parts[1]['author'], 'monika')
        pages = QSignalSpy(self.desk.page_requested)
        self.desk.page_button.click()
        self.assertEqual(pages.count(), 1)
        self.assertIn('Monika (edited)', PressedPage(pages.at(0)[0]).to_text())
        self.assertEqual(requests.count(), 0)

    def test_cancel_fail_late_and_duplicate_results_do_not_corrupt_work(self):
        self.opening()
        original = format_work(self.desk.parts)
        for failure in ({'cancelled': True}, {'error': 'Synthetic failure'}):
            self.desk.begin_discussion('owned')
            self.desk.accept_result(dict(failure, turn_id='old', ok=False))
            self.assertEqual(self.desk.turn_id, 'owned')
            self.desk.accept_result(dict(failure, turn_id='owned', ok=False))
            self.assertEqual(format_work(self.desk.parts), original)
        self.desk.begin_discussion('next')
        self.desk.accept_result({'ok': True, 'turn_id': 'next', 'text': 'Final.'})
        self.desk.adopt()
        self.desk.accept_result({'ok': True, 'turn_id': 'next', 'text': 'Duplicate.'})
        self.assertEqual(len(self.desk.parts), 2)

    def test_edit_existing_author_and_discussion_is_not_adoptable(self):
        self.opening()
        self.desk.begin_discussion('one')
        self.desk.accept_result({'ok': True, 'turn_id': 'one', 'text': 'Original proposal.'})
        self.desk.adopt()
        self.desk.select_fragment(self.desk.fragments.item(1))
        self.desk.draft.setPlainText('Revised after adoption.')
        self.desk.add_fragment()
        self.assertEqual(self.desk.parts[1], dict(author='monika', text='Revised after adoption.', edited=True))
        self.desk.mode.setCurrentIndex(1)
        self.desk.begin_discussion('discussion')
        self.desk.accept_result({'ok': True, 'turn_id': 'discussion', 'text': 'A suggestion about rhythm.'})
        self.assertFalse(self.desk.adopt_button.isEnabled())
        self.desk.adopt()
        self.assertEqual(len(self.desk.parts), 2)
        self.desk.mode.setCurrentIndex(0)
        self.desk.begin_discussion('failed-contribution')
        self.desk.accept_result({'ok': False, 'turn_id': 'failed-contribution'})
        self.assertFalse(self.desk.adopt_button.isEnabled())

    def test_limits_composition_and_unapplied_draft_are_not_silently_sent(self):
        self.desk.draft.setPlainText('Unapplied.')
        with self.assertRaisesRegex(ValueError, 'apply'):
            self.desk.prompt('en')
        self.desk.draft.setPlainText('x' * 2401)
        self.desk.add_fragment()
        self.assertEqual(self.desk.parts, [])
        self.assertEqual(len(self.desk.draft.toPlainText()), 2401)
        self.desk.draft.clear()
        QApplication.sendEvent(self.desk.direction, QInputMethodEvent('中文组合', []))
        with self.assertRaises(ValueError):
            self.desk.prompt('zh')

    def test_reset_and_restore_require_unsaved_choice_and_saved_snapshot_is_independent(self):
        self.opening()
        text = format_work(self.desk.parts)
        with patch('writing_desk.QMessageBox.question', return_value=QMessageBox.StandardButton.No):
            self.desk.reset()
            self.assertEqual(format_work(self.desk.parts), text)
        self.desk.mark_saved(text, self.desk.title.text())
        self.assertFalse(self.desk.dirty())
        item = dict(title='Restored', note='', work=[dict(author='you', text='Kept.', edited=False)])
        self.assertTrue(self.desk.restore(item))
        self.desk.parts[0]['text'] = 'Edited locally.'
        self.assertEqual(item['work'][0]['text'], 'Kept.')
        self.assertTrue(self.desk.dirty())


class WritingWindowTests(unittest.TestCase):
    @contextmanager
    def window(self):
        with reading_tests.ReadingWindowTests.window(self) as window:
            try:
                yield window
            finally:
                if window.reading_dialog:
                    window.reading_dialog.writing.confirmed_discard = Mock(return_value=True)

    def test_two_creative_turns_preserve_main_draft_images_and_switching_is_local(self):
        with self.window() as window:
            window.open_reading_desk()
            desk = window.reading_dialog.writing
            window.creative_requested.disconnect(window.worker.creative)
            normal = QSignalSpy(window.chat_requested)
            requests = []
            def reply(prompt, turn_id):
                requests.append((prompt, turn_id))
                window._handle_result(dict(ok=True, purpose='creative', turn_id=turn_id,
                                          text=f'  Contribution {len(requests)}.\n\n[Window]', emotion='gentle'))
            window.creative_requested.connect(reply)
            window.input_box.setPlainText('My unsent main draft.')
            marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
            window.image_composer.images = [marker]
            desk.draft.setPlainText('Original 中文 fragment.')
            desk.add_fragment()
            for language in ('en', 'zh'):
                window.current_config['language'] = language
                window.reading_dialog.tabs.setCurrentWidget(desk)
                desk.ask()
                self.assertEqual(desk.proposal.toPlainText(), f'  Contribution {len(requests)}.\n\n[Window]')
                desk.adopt()
                window.reading_dialog.close()
                window.open_reading_desk()
            self.assertEqual(len(requests), 2)
            self.assertNotEqual(requests[0][1], requests[1][1])
            self.assertEqual(normal.count(), 0)
            self.assertEqual(window.input_box.toPlainText(), 'My unsent main draft.')
            self.assertIs(window.image_composer.images[0], marker)
            self.assertEqual(len(desk.parts), 3)
            self.assertIn('Original 中文 fragment.', format_work(desk.parts))
            window.image_composer.images = []
            desk.mark_saved(format_work(desk.parts), desk.title.text())

    def test_main_composition_and_wrong_turn_stop_do_not_send(self):
        with self.window() as window:
            window.open_reading_desk()
            desk = window.reading_dialog.writing
            window.creative_requested.disconnect(window.worker.creative)
            requests = QSignalSpy(window.creative_requested)
            with patch.object(window, '_composer_is_composing', return_value=True):
                desk.ask()
            self.assertEqual(requests.count(), 0)
            with patch.object(window, 'cancel_active_turn') as stop:
                desk.turn_id = 'old'
                window.stop_writing()
                stop.assert_not_called()
                desk.turn_id = ''

    def test_narration_export_and_exit_are_explicit(self):
        with self.window() as window:
            window.open_reading_desk()
            desk = window.reading_dialog.writing
            desk.draft.setPlainText('An opening.')
            desk.add_fragment()
            window.reading_dialog.tabs.setCurrentWidget(desk)
            with patch.object(window.speech, 'begin') as begin, patch.object(window.speech, 'finish') as finish:
                self.assertEqual(begin.call_count, 0)
                window.tts_enabled = True
                desk.read()
                begin.assert_called_once()
                self.assertEqual(finish.call_args.args[1], format_work(desk.parts))
            with patch('writing_desk.QMessageBox.question', return_value=QMessageBox.StandardButton.No):
                window.close()
                self.assertFalse(window._shutdown_started)
            desk.mark_saved(format_work(desk.parts), desk.title.text())

    def test_saved_work_opens_as_writing_and_continuation_keeps_creative_route(self):
        with thread_tests.ThreadWindowTests.window(self) as window:
            try:
                window.open_reading_desk()
                writing = window.reading_dialog.writing
                writing.title.setText('Shared title')
                writing.draft.setPlainText('Original fragment.')
                writing.add_fragment()
                writing.keep()
                shelf = window.return_threads_dialog
                self.assertTrue(writing.dirty())
                shelf.request_storage('save')
                deadline = time.monotonic() + 8
                while shelf.pending and time.monotonic() < deadline:
                    QTest.qWait(20)
                self.assertFalse(writing.dirty())
                shelf.open_shared_page()
                self.assertIs(window.reading_dialog.tabs.currentWidget(), writing)
                window.creative_requested.disconnect(window.worker.creative)
                window.chat_requested.disconnect(window.worker.chat)
                normal, creative = QSignalSpy(window.chat_requested), QSignalSpy(window.creative_requested)
                shelf.request_discussion()
                self.assertEqual(normal.count(), 0)
                self.assertEqual(creative.count(), 1)
                self.assertIn('fictional', creative.at(0)[0])
                window._handle_result(dict(ok=False, cancelled=True, turn_id=shelf.turn_id))
            finally:
                if window.reading_dialog:
                    window.reading_dialog.writing.confirmed_discard = Mock(return_value=True)

    def test_only_successful_matching_export_marks_approved_page_saved(self):
        with self.window() as window, tempfile.TemporaryDirectory(prefix='maica-writing-export-') as temporary:
            window.open_reading_desk()
            writing = window.reading_dialog.writing
            writing.title.setText('A kept page')
            writing.draft.setPlainText('  A player.\n\n    [Window]')
            writing.add_fragment()
            window.export_writing_page(format_work(writing.parts))
            dialog = window._pressed_pages[-1]
            self.assertTrue(writing.dirty())
            target = Path(temporary) / 'shared page.txt'
            with patch('pressed_page.QFileDialog.getSaveFileName', return_value=(str(target), '')):
                dialog.export('txt')
            self.assertFalse(writing.dirty())
            self.assertIn(format_work(writing.parts), target.read_text(encoding='utf-8'))
            writing.title.setText('New unsaved title')
            with (patch('pressed_page.QFileDialog.getSaveFileName', return_value=(str(target), '')),
                  patch('pressed_page.export_page', side_effect=OSError('Synthetic export failure'))):
                dialog.export('txt')
            self.assertTrue(writing.dirty())
            dialog.close()


if __name__ == '__main__':
    unittest.main()
