"""Window-local voice gestures with synthetic input only; never open a device."""
import os
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QInputMethodEvent, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog
import test_presentation as presentation_tests
from test_voice_input import Socket, wait_until
from voice_input import InputSession, VoiceInputController
from streaming_stt import ParaformerStream, microphone_chunks
from stt import DashScopeParaformerSTT

APP = presentation_tests.APP


class HoldTests(unittest.TestCase):
    def window(self):
        return presentation_tests.MainWindowTests().keyboard_window()

    def arm(self, window):
        def start(**_options):
            window.voice_input.generation += 1
            window.voice_input.session = InputSession(window.voice_input.generation, phase='listening')
            window.voice_input.event.emit({'kind': 'listening'})
            return True
        window.voice_input.start = Mock(side_effect=start)
        window.activateWindow()
        window.input_box.setFocus()
        APP.processEvents()

    def test_f8_press_release_keeps_draft_and_never_auto_sends(self):
        with self.window() as w:
            self.arm(w)
            w.input_box.setPlainText('Keep this draft / 保留草稿')
            w.speech.begin('previous-playback')
            w._request_turn = Mock()
            w.voice_conversation = True
            QTest.keyPress(w.input_box, Qt.Key.Key_F8)
            self.assertTrue(w.hold_to_talk.held)
            w.voice_input.start.assert_called_once_with(auto_finish=False)
            self.assertFalse(w.voice_conversation)
            self.assertEqual(w.speech.active_turn_id, '')
            self.assertIn('Release', w.root_widget.voice_status.text())
            generation = w.voice_input.generation
            QTest.keyRelease(w.input_box, Qt.Key.Key_F8)
            self.assertFalse(w.hold_to_talk.held)
            self.assertEqual(w.voice_input.phase, 'finalizing')
            w.voice_input._complete(generation, {'ok': True, 'text': 'Recognized phrase.'})
            self.assertEqual(w.input_box.toPlainText(), 'Keep this draft / 保留草稿\nRecognized phrase.')
            w._request_turn.assert_not_called()
            self.assertFalse(w.root_widget.input_level.isVisible())

    def test_pointer_mode_has_no_start_until_pressed_and_no_click_restart(self):
        with self.window() as w:
            self.arm(w)
            w.root_widget.hold_action.trigger()
            w.voice_input.start.assert_not_called()
            self.assertEqual(w.listen_button.text(), 'Hold to talk')
            QTest.mousePress(w.listen_button, Qt.MouseButton.LeftButton)
            self.assertTrue(w.hold_to_talk.held)
            QTest.mouseRelease(w.listen_button, Qt.MouseButton.LeftButton)
            self.assertEqual(w.voice_input.phase, 'finalizing')
            w.voice_input._complete(w.voice_input.generation, {'ok': True, 'text': 'One.'})
            QTest.mouseClick(w.listen_button, Qt.MouseButton.LeftButton)
            self.assertEqual(w.voice_input.start.call_count, 2)
            self.assertEqual(w.voice_input.phase, 'finalizing')

    def test_normal_click_listen_and_finish_still_work(self):
        with self.window() as w:
            self.arm(w)
            QTest.mouseClick(w.listen_button, Qt.MouseButton.LeftButton)
            w.voice_input.start.assert_called_once_with()
            self.assertEqual(w.voice_input.phase, 'listening')
            QTest.mouseClick(w.listen_button, Qt.MouseButton.LeftButton)
            self.assertEqual(w.voice_input.phase, 'finalizing')

    def test_pointer_release_outside_button_finishes_owned_capture(self):
        with self.window() as w:
            self.arm(w)
            w.toggle_hold_to_talk(True)
            QTest.mousePress(w.listen_button, Qt.MouseButton.LeftButton)
            QTest.mouseRelease(w.listen_button, Qt.MouseButton.LeftButton, pos=QPoint(-5, -5))
            self.assertFalse(w.hold_to_talk.held)
            self.assertEqual(w.voice_input.phase, 'finalizing')
            self.assertEqual(w.voice_input.start.call_count, 1)

    def test_button_mode_can_finish_existing_click_recording(self):
        with self.window() as w:
            self.arm(w)
            w.listen_once()
            w.toggle_hold_to_talk(True)
            QTest.mouseClick(w.listen_button, Qt.MouseButton.LeftButton)
            self.assertEqual(w.voice_input.phase, 'finalizing')
            self.assertEqual(w.voice_input.start.call_count, 1)

    def test_escape_then_release_cannot_restart_capture(self):
        with self.window() as w:
            self.arm(w)
            QTest.keyPress(w.input_box, Qt.Key.Key_F8)
            session = w.voice_input.session
            QTest.keyClick(w.input_box, Qt.Key.Key_Escape)
            QTest.keyRelease(w.input_box, Qt.Key.Key_F8)
            self.assertTrue(session.token.cancelled)
            self.assertFalse(w.voice_input.busy)
            self.assertFalse(w.hold_to_talk.held)
            self.assertEqual(w.voice_input.start.call_count, 1)

    def test_finished_gesture_does_not_leave_wide_buttons_clipped(self):
        with self.window() as w:
            self.arm(w)
            QTest.keyPress(w.input_box, Qt.Key.Key_F8)
            for width, height in ((980, 640), (1280, 800), (1920, 1080)):
                w.resize(width, height)
                APP.processEvents()
                self.assertGreaterEqual(w.listen_button.width(), w.listen_button.sizeHint().width())
                self.assertGreater(w.input_box.width(), 100)

    def test_repeat_and_unrelated_release_do_not_start_or_finish_twice(self):
        with self.window() as w:
            self.arm(w)
            QTest.keyPress(w.input_box, Qt.Key.Key_F8)
            for kind in (QEvent.Type.KeyRelease, QEvent.Type.KeyPress):
                APP.sendEvent(w.input_box, QKeyEvent(kind, Qt.Key.Key_F8,
                    Qt.KeyboardModifier.NoModifier, '', True))
            w.hold_to_talk.release('button')
            self.assertEqual(w.voice_input.phase, 'listening')
            self.assertEqual(w.voice_input.start.call_count, 1)
            QTest.keyRelease(w.input_box, Qt.Key.Key_F8)
            self.assertEqual(w.voice_input.phase, 'finalizing')

    def test_focus_loss_and_hide_cancel_without_late_dictation(self):
        for kind in (QEvent.Type.WindowDeactivate, QEvent.Type.Hide):
            with self.subTest(kind=kind), self.window() as w:
                self.arm(w)
                QTest.keyPress(w.input_box, Qt.Key.Key_F8)
                old = w.voice_input.session
                APP.sendEvent(w, QEvent(kind))
                self.assertTrue(old.token.cancelled)
                self.assertFalse(w.hold_to_talk.held)
                self.assertFalse(w.voice_input.busy)
                w.voice_input._complete(old.generation, {'ok': True, 'text': 'Late old words'})
                self.assertEqual(w.input_box.toPlainText(), '')

    def test_ime_dialog_and_backend_not_ready_do_not_start_input(self):
        with self.window() as w:
            self.arm(w)
            APP.sendEvent(w.input_box, QInputMethodEvent('中文组合', []))
            QTest.keyClick(w.input_box, Qt.Key.Key_F8)
            w.voice_input.start.assert_not_called()
            self.assertTrue(w._composer_is_composing())
            APP.sendEvent(w.input_box, QInputMethodEvent())
            dialog = QDialog(w)
            dialog.show()
            dialog.activateWindow()
            APP.processEvents()
            QTest.keyClick(dialog, Qt.Key.Key_F8)
            w.voice_input.start.assert_not_called()
            dialog.close()
            w.activateWindow()
            APP.processEvents()
            w.backend_ready_result = None
            QTest.keyClick(w.input_box, Qt.Key.Key_F8)
            w.voice_input.start.assert_not_called()

    def test_old_key_release_does_not_finish_new_capture(self):
        with self.window() as w:
            self.arm(w)
            QTest.keyPress(w.input_box, Qt.Key.Key_F8)
            w.cancel_voice_input()
            w.listen_once()
            QTest.keyRelease(w.input_box, Qt.Key.Key_F8)
            self.assertEqual(w.voice_input.phase, 'listening')

    def test_level_display_is_local_bounded_and_resets_on_cancel(self):
        with self.window() as w:
            self.arm(w)
            QTest.keyPress(w.input_box, Qt.Key.Key_F8)
            for level, expected in ((.125, 50), (-1, 0), (100, 100), (float('nan'), 0)):
                w.voice_input._receive(w.voice_input.generation, {'kind': 'level', 'value': level})
                self.assertEqual(w.root_widget.input_level.value(), expected)
                self.assertTrue(w.root_widget.input_level.isVisible())
            w.cancel_voice_input()
            self.assertEqual(w.root_widget.input_level.value(), 0)
            self.assertFalse(w.root_widget.input_level.isVisible())

    def test_replacing_reading_voice_retires_the_reading_controls(self):
        with self.window() as w:
            w.open_reading_desk()
            w._reading_speech_turn = 'reading-old'
            w.reading_dialog.set_reading(True)
            w._handle_speech_event({'kind': 'speech.started', 'payload': {'turn_id': 'new-voice'}})
            self.assertEqual(w._reading_speech_turn, '')
            self.assertFalse(w.reading_dialog.reading)


class HeldRecognitionTests(unittest.TestCase):
    def test_auto_finish_override_is_session_local(self):
        captured = []
        gate = threading.Event()
        class Provider:
            def listen_stream(self, _update, stop, _token):
                gate.set()
                stop.wait(2)
                return {'ok': True, 'text': 'Synthetic phrase'}
        def factory(config):
            captured.append(config)
            return Provider()
        controller = VoiceInputController({'stt_auto_finish': True}, provider_factory=factory)
        try:
            controller.start(auto_finish=False)
            self.assertTrue(gate.wait(2))
            self.assertFalse(captured[0]['stt_auto_finish'])
            self.assertTrue(controller.config['stt_auto_finish'])
            controller.finish()
            wait_until(lambda: not controller.busy)
        finally:
            controller.close()

    def test_release_before_handshake_never_opens_capture(self):
        stop, capture = threading.Event(), Mock()
        socket = Socket()
        provider = DashScopeParaformerSTT({'stt_bailian_api_key': 'synthetic-key'})
        wait = provider._wait_for
        def handshake(*args):
            value = wait(*args)
            stop.set()
            return value
        with patch.object(provider, '_wait_for', side_effect=handshake):
            result = ParaformerStream(provider, lambda *_a, **_k: socket, capture).listen(stop_event=stop)
        self.assertEqual(result['text'], '')
        self.assertEqual(result['error'], 'No speech recognized.')
        capture.assert_not_called()
        self.assertFalse(any(isinstance(value, bytes) for value in socket.sent))

    def test_already_released_input_does_not_open_device_or_connect(self):
        stop = threading.Event()
        stop.set()
        capture, connect = Mock(), Mock()
        provider = DashScopeParaformerSTT({'stt_bailian_api_key': 'synthetic-key'})
        result = ParaformerStream(provider, connect, capture).listen(stop_event=stop)
        self.assertTrue(result['cancelled'])
        capture.assert_not_called()
        connect.assert_not_called()
        stream = Mock(side_effect=AssertionError('No device'))
        with patch.dict(sys.modules, sounddevice=SimpleNamespace(RawInputStream=stream)):
            from runtime_events import CancellationToken
            with microphone_chunks({}, stop, CancellationToken()) as chunks:
                self.assertEqual(list(chunks), [])
            stream.assert_not_called()


if __name__ == '__main__':
    unittest.main()
