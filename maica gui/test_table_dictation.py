"""Explicit scene dictation with the real controller and a synthetic STT provider."""
import os
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication
from image_attachments import ImageAttachment
import test_reading_desk as reading_tests
import test_writing_revision as revision_tests
import test_listening_desk as listening_tests

APP = QApplication.instance() or QApplication([])


class SyntheticSTT:
    def __init__(self, text='  A spoken thought / 口述想法  ', fail=False):
        self.text, self.fail = text, fail
        self.entered = threading.Event()

    def listen_stream(self, publish, stop, cancel_token):
        publish(dict(kind='listening'))
        publish(dict(kind='transcript', text='Partial / 一半'))
        self.entered.set()
        while not stop.wait(.01) and not cancel_token.cancelled:
            pass
        if cancel_token.cancelled:
            return dict(ok=False, cancelled=True)
        return dict(ok=False, error='Synthetic failure') if self.fail else dict(ok=True, text=self.text)


class TableDictationTests(unittest.TestCase):
    window = reading_tests.ReadingWindowTests.window
    wait = revision_tests.RevisionWindowTests.wait

    def prepare(self, window, provider=None):
        provider = provider or SyntheticSTT()
        window.voice_input.provider_factory = Mock(return_value=provider)
        window._request_turn = Mock()
        window.open_table_desk()
        desk = window.table_dialog
        desk.place()
        desk.back()
        return desk, provider

    def start(self, window, desk, provider):
        desk.dictate_button.click()
        self.wait(provider.entered.is_set)
        self.wait(lambda: window.voice_input.phase == 'listening')
        return window.voice_input.generation

    def finish(self, window, desk):
        desk.dictate_button.click()
        self.wait(lambda: not window.voice_input.busy)

    def test_no_capture_until_click_then_finish_routes_only_to_review_draft(self):
        with self.window() as window:
            desk, provider = self.prepare(window)
            window.voice_input.provider_factory.assert_not_called()
            window.input_box.setPlainText('Main draft / 主草稿')
            marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
            window.image_composer.images = [marker]
            desk.thought.setPlainText('A typed beginning.')
            legacy = QSignalSpy(window.voice_input.finished)
            self.start(window, desk, provider)
            self.assertTrue(desk.thought.isReadOnly())
            self.assertFalse(desk.ask_button.isEnabled())
            desk.ask()
            window.discuss_table()
            window._request_turn.assert_not_called()
            self.assertEqual(window.voice_input.config.get('stt_auto_finish'), None)
            self.assertIs(window.voice_input.provider_factory.call_args.args[0]['stt_auto_finish'], False)
            self.finish(window, desk)
            self.assertEqual(desk.thought.toPlainText(), 'A typed beginning.\n' + provider.text)
            self.assertFalse(desk.thought.isReadOnly())
            self.assertEqual(window.input_box.toPlainText(), 'Main draft / 主草稿')
            self.assertIs(window.image_composer.images[0], marker)
            self.assertEqual(legacy.count(), 0)
            self.assertEqual(window.voice_input.provider_factory.call_count, 1)
            self.assertEqual(desk.turn_id, '')
            self.assertIn('Nothing was sent', desk.status.text())
            window._request_turn.assert_not_called()
            window.image_composer.images = []

    def test_close_escape_and_end_moment_cancel_without_late_insertion(self):
        for action in ('close', 'escape', 'end', 'shutdown'):
            with self.subTest(action=action), self.window() as window:
                desk, provider = self.prepare(window)
                desk.thought.setPlainText('Keep this.')
                old = self.start(window, desk, provider)
                recipient = window.table_dictation.recipient
                if action == 'close':
                    desk.close()
                elif action == 'escape':
                    QTest.keyClick(desk, Qt.Key.Key_Escape)
                elif action == 'shutdown':
                    window.close()
                    self.assertTrue(window.voice_input.closed)
                else:
                    desk.away_button.click()
                self.assertFalse(window.voice_input.busy)
                window.voice_input._complete(old, dict(ok=True, text='Late old phrase'))
                window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Late routed phrase'))
                self.assertEqual(desk.thought.toPlainText(), 'Keep this.')
                self.assertEqual(window.input_box.toPlainText(), '')
                window._request_turn.assert_not_called()

    def test_old_generation_cannot_enter_a_new_capture(self):
        with self.window() as window:
            desk, provider = self.prepare(window)
            old = self.start(window, desk, provider)
            recipient = window.table_dictation.recipient
            window.cancel_voice_input()
            next_provider = SyntheticSTT('Only the new thought.')
            window.voice_input.provider_factory.return_value = next_provider
            self.start(window, desk, next_provider)
            window.voice_input._complete(old, dict(ok=True, text='Old thought'))
            window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Old thought'))
            self.finish(window, desk)
            self.assertEqual(desk.thought.toPlainText(), 'Only the new thought.')
            window._request_turn.assert_not_called()

    def test_ime_guards_both_editors_and_pending_result_needs_explicit_insert(self):
        with self.window() as window:
            desk, provider = self.prepare(window)
            for editor in (desk.thought, window.input_box):
                QApplication.sendEvent(editor, QInputMethodEvent('组合', []))
                desk.dictate_button.click()
                window.voice_input.provider_factory.assert_not_called()
                QApplication.sendEvent(editor, QInputMethodEvent('', []))
            self.start(window, desk, provider)
            QApplication.sendEvent(desk.thought, QInputMethodEvent('组合', []))
            self.finish(window, desk)
            self.assertEqual(desk.thought.toPlainText(), '')
            self.assertEqual(desk.dictate_button.text(), 'Insert dictation')
            desk.dictate_button.click()
            self.assertEqual(desk.thought.toPlainText(), '')
            QApplication.sendEvent(desk.thought, QInputMethodEvent('', []))
            desk.dictate_button.click()
            self.assertEqual(desk.thought.toPlainText(), provider.text)
            desk.dictate_button.click()  # An explicit next click may start another capture, not append twice.
            window.cancel_voice_input()
            self.assertEqual(desk.thought.toPlainText(), provider.text)
            window._request_turn.assert_not_called()

    def test_changed_draft_is_not_overwritten_and_recognition_can_be_reviewed(self):
        with self.window() as window:
            desk, provider = self.prepare(window)
            desk.thought.setPlainText('Original.')
            self.start(window, desk, provider)
            desk.thought.setPlainText('Changed while connecting.')
            self.finish(window, desk)
            self.assertEqual(desk.thought.toPlainText(), 'Changed while connecting.')
            self.assertEqual(desk.dictation_phase, 'pending')
            desk.dictate_button.click()
            self.assertEqual(desk.thought.toPlainText(), 'Changed while connecting.\n' + provider.text)
            window._request_turn.assert_not_called()

    def test_oversized_recognition_is_kept_whole_for_editing_not_sent(self):
        with self.window() as window:
            desk, provider = self.prepare(window, SyntheticSTT('大' * 801))
            self.start(window, desk, provider)
            self.finish(window, desk)
            self.assertEqual(desk.thought.toPlainText(), provider.text)
            self.assertIn('Shorten', desk.status.text())
            with self.assertRaises(ValueError):
                desk.prompt('zh')
            window._request_turn.assert_not_called()

    def test_other_recording_is_not_stolen_and_default_finished_contract_remains(self):
        with self.window() as window:
            desk, provider = self.prepare(window)
            window.listen_once()
            self.wait(provider.entered.is_set)
            old = window.voice_input.generation
            desk.dictate_button.click()
            self.assertEqual(window.voice_input.generation, old)
            self.assertEqual(window.voice_input.provider_factory.call_count, 1)
            window.voice_input.finish()
            self.wait(lambda: not window.voice_input.busy)
            self.assertEqual(desk.thought.toPlainText(), '')
            self.assertEqual(window.input_box.toPlainText(), provider.text.strip())

    def test_settings_failure_and_busy_reply_keep_drafts_and_do_not_autorestart(self):
        with self.window() as window:
            desk, provider = self.prepare(window)
            window.input_box.setEnabled(False)
            desk.dictate_button.click()
            window.voice_input.provider_factory.assert_not_called()
            window.input_box.setEnabled(True)
            self.start(window, desk, provider)
            window.voice_input.configure(dict(language='zh'))
            self.assertFalse(window.voice_input.busy)
            self.assertEqual(desk.dictation_phase, '')
            provider = SyntheticSTT(fail=True)
            window.voice_input.provider_factory.return_value = provider
            self.start(window, desk, provider)
            self.finish(window, desk)
            self.assertEqual(desk.thought.toPlainText(), '')
            self.assertEqual(desk.status.text(), 'No dictated thought was added. Your existing draft stays here.'
                             ' STT failed: Synthetic failure')
            self.assertEqual(window.voice_input.provider_factory.call_count, 2)
            window._request_turn.assert_not_called()

    def test_local_music_yields_and_resumes_without_starting_another_input(self):
        import tempfile
        with self.window() as window, tempfile.TemporaryDirectory(prefix='maica-cup-voice-music-') as tmp:
            desk, provider = self.prepare(window)
            window.open_listening_desk()
            music = window.listening_dialog.music
            music.player_factory = listening_tests.FakePlayer
            music.select(listening_tests.wav_file(tmp))
            music.toggle()
            self.start(window, desk, provider)
            self.assertEqual(music.player.play_count, 1)
            self.assertIn('input', music.focus)
            self.finish(window, desk)
            self.assertEqual(music.player.play_count, 2)
            self.assertNotIn('input', music.focus)
            self.assertEqual(window.voice_input.provider_factory.call_count, 1)


if __name__ == '__main__':
    unittest.main()
