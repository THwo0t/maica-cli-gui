"""Deterministic duplex recognition and voice turn-taking, with no microphone/API."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from PySide6.QtCore import QTimer
from PySide6.QtGui import QInputMethodEvent, QTextCursor
from PySide6.QtWidgets import QApplication, QPushButton, QTextEdit
from runtime_events import CancellationToken
from stt import DashScopeParaformerSTT, WindowsSpeechSTT
from streaming_stt import ParaformerStream, RecognitionTranscript, pcm_level
from voice_input import InputSession, VoiceInputController
from runtime_settings import RuntimeSettingsController

APP = QApplication.instance() or QApplication([])


def wait_until(predicate):
    deadline = time.monotonic() + 3
    while not predicate() and time.monotonic() < deadline:
        APP.processEvents()
        time.sleep(.005)
    assert predicate(), 'Worker did not complete'


class Socket:
    def __init__(self, failure=False, incomplete=False):
        self.frames = queue.Queue()
        self.sent = []
        self.failure = failure
        self.incomplete = incomplete
        self.closed = False
        self.task = ''

    def settimeout(self, _value):
        pass

    def message(self, event, sentence=None, task=None, **header):
        self.frames.put(json.dumps({'header': {'event': event, 'task_id': task or self.task, **header},
                                    'payload': {'output': {'sentence': sentence or {}}}}))

    def send(self, raw):
        self.sent.append(raw)
        data = json.loads(raw)
        self.task = data['header']['task_id']
        if data['header']['action'] == 'run-task':
            self.message('task-started')
        else:
            self.message('task-finished')

    def send_binary(self, raw):
        self.sent.append(raw)
        if self.failure:
            self.message('task-failed', error_message='Bad credential sk-test-credential-123456789')
        elif self.incomplete:
            self.frames.put('')
        else:
            self.message('result-generated', {'text': 'Ignore me', 'sentence_end': True}, task='another-task')
            self.message('result-generated', {'text': 'Hello', 'begin_time': 0, 'sentence_end': False})
            self.message('result-generated', {'text': 'Hello there.', 'begin_time': 0, 'sentence_end': True})

    def recv(self):
        try:
            return self.frames.get(timeout=.1)
        except queue.Empty:
            raise TimeoutError

    def shutdown(self):
        self.closed = True
        self.frames.put('')


class RecognitionTests(unittest.TestCase):
    def run_recognition(self, socket, on_update=None, token=None):
        updates = []
        received = threading.Event()
        def update(event):
            updates.append(event)
            if event['kind'] == 'transcript':
                received.set()
            if on_update:
                on_update(event)

        @contextmanager
        def capture(_config, _stop, _token):
            def chunks():
                yield b'\0\0' * 1600
                # A transcript must arrive while the microphone is still open.
                if not socket.failure and not socket.incomplete:
                    assert received.wait(2), 'Recognition was not duplex'
            yield chunks()

        provider = DashScopeParaformerSTT({'stt_bailian_api_key': 'sk-test-credential-123456789'})
        result = ParaformerStream(provider, socket_factory=lambda *_a, **_k: socket,
                                  capture_factory=capture).listen(update, cancel_token=token)
        return result, updates

    def test_duplex_and_final_completion(self):
        socket = Socket()
        result, updates = self.run_recognition(socket)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['text'], 'Hello there.')
        self.assertIsNotNone(result['first_transcript_ms'])
        self.assertTrue(any(e.get('text') == 'Hello' for e in updates))
        self.assertEqual(json.loads(socket.sent[-1])['header']['action'], 'finish-task')
        self.assertTrue(socket.closed)

    def test_cancel_discards_transcript_and_closes_transport(self):
        token = CancellationToken()
        result, _ = self.run_recognition(Socket(),
            lambda e: token.cancel() if e['kind'] == 'transcript' else None, token)
        self.assertTrue(result['cancelled'])
        self.assertEqual(result['text'], '')

    def test_disconnect_is_not_success_and_credentials_are_redacted(self):
        result, _ = self.run_recognition(Socket(incomplete=True))
        self.assertFalse(result['ok'])
        result, _ = self.run_recognition(Socket(failure=True))
        self.assertFalse(result['ok'])
        self.assertNotIn('sk-test-credential-123456789', result['error'])

    def test_no_key_does_not_capture_or_connect(self):
        capture, connection = Mock(), Mock()
        result = ParaformerStream(DashScopeParaformerSTT({}), connection, capture).listen()
        self.assertFalse(result['ok'])
        connection.assert_not_called()
        capture.assert_not_called()

    def test_partial_replacement_deduplication_and_chinese_join(self):
        transcript = RecognitionTranscript('zh')
        for text in ('你', '你好'):
            transcript.update({'text': text, 'begin_time': 0})
        self.assertEqual(transcript.text, '你好')
        for _ in range(2):
            transcript.update({'text': '你好。', 'begin_time': 0, 'sentence_end': True})
        transcript.update({'text': '今天好吗？', 'begin_time': 100, 'sentence_end': True})
        self.assertEqual(transcript.text, '你好。今天好吗？')
        self.assertEqual(pcm_level(b'\0' * 100), 0)


class OwnershipTests(unittest.TestCase):
    def test_finish_retains_phase_and_accepts_final_transcript(self):
        controller = VoiceInputController()
        controller.session = InputSession(1)
        events = []
        controller.event.connect(events.append)
        controller._receive(1, {'kind': 'listening'})
        controller._receive(1, {'kind': 'transcript', 'text': '你好'})
        controller.finish()
        controller.finish()
        controller._receive(1, {'kind': 'listening'})
        controller._receive(1, {'kind': 'connecting'})
        controller._receive(1, {'kind': 'transcript', 'text': '你好。'})
        self.assertEqual(controller.phase, 'finalizing')
        self.assertEqual(controller.transcript, '你好。')
        self.assertTrue(controller.session.stop.is_set())
        self.assertEqual([e['kind'] for e in events],
                         ['listening', 'transcript', 'finalizing', 'transcript'])
        controller._complete(1, {'ok': True, 'text': '你好。'})
        self.assertEqual(controller.phase, 'idle')
        self.assertEqual(controller.transcript, '')
        controller.close()

    def test_phase_and_hypothesis_belong_to_owned_session(self):
        controller = VoiceInputController()
        controller.session = InputSession(1)
        controller._receive(1, {'kind': 'listening'})
        controller._receive(1, {'kind': 'connecting'})
        self.assertEqual(controller.phase, 'listening')
        controller.cancel()
        controller.session = InputSession(2)
        controller._receive(1, {'kind': 'transcript', 'text': 'Late old text'})
        controller._receive(1, {'kind': 'finalizing'})
        self.assertEqual(controller.phase, 'connecting')
        self.assertEqual(controller.transcript, '')
        controller.close()
        controller._receive(2, {'kind': 'transcript', 'text': 'Late shutdown text'})
        self.assertEqual(controller.transcript, '')

    def test_late_result_cannot_overwrite_next_session(self):
        gate = threading.Event()
        started = threading.Event()
        calls = []
        class Provider:
            def listen_stream(self, update, stop, token):
                call = len(calls)
                calls.append(call)
                if call == 0:
                    started.set()
                    gate.wait(3)
                update({'kind': 'transcript', 'text': str(call)})
                return {'ok': True, 'text': str(call)}
        controller = VoiceInputController(provider_factory=lambda _: Provider())
        results, events = [], []
        controller.finished.connect(results.append)
        controller.event.connect(events.append)
        controller.start()
        self.assertTrue(started.wait(2))
        controller.cancel()
        controller.start()
        wait_until(lambda: len(results) == 1)
        gate.set()
        time.sleep(.05)
        APP.processEvents()
        self.assertEqual(results, [{'ok': True, 'text': '1'}])
        self.assertFalse(any(e.get('text') == '0' for e in events))
        controller.close()

    def test_microphone_settings_apply_without_restarting_speech(self):
        routing = RuntimeSettingsController()
        speech, stt = Mock(), Mock()
        routing.speech_changed.connect(speech)
        routing.stt_changed.connect(stt)
        routing.apply({'audio_input_device': 'Test mic', 'stt_silence_ms': 1200})
        speech.assert_not_called()
        self.assertEqual(stt.call_count, 1)

    def harness(self):
        from gui_app import MainWindow
        target = SimpleNamespace(voice_conversation=True, _voice_turn='turn',
            _voice_result_ready=False, _voice_audio_done=False, _voice_pending_text='',
            _voice_draft='', _held_dictation='', _shutdown_started=False, voice_resume_timer=QTimer(),
            listening_dialog=None,
            table_dialog=None,
            _voice_output_turn='', _voice_output_phase='',
            root_widget=Mock(), presentation=Mock(), avatar_controller=Mock(), hold_to_talk=SimpleNamespace(
                held=False, button_mode=False, retire=Mock()),
            voice_input=SimpleNamespace(busy=False, phase='idle', transcript='', cancel=Mock(), start=Mock(), finish=Mock()),
            dialogue=Mock(), speech=Mock(paused=False), tts_enabled=True, tts_button=Mock(),
            _reading_speech_turn='', reading_dialog=None,
            chat_requested=Mock(), image_chat_requested=Mock(), spire_requested=Mock(),
            listen_button=QPushButton(), input_box=QTextEdit(),
            image_composer=SimpleNamespace(images=[], loading=False),
            last_tts_error='', add_system_message=Mock(), send_chat=Mock(), _stop_avatar_speaking=Mock())
        target.voice_resume_timer.setSingleShot(True)
        for name in ('_maybe_resume_voice', '_end_voice_conversation', '_send_voice_pending',
                     '_handle_stt_finished', '_handle_speech_event', '_request_turn',
                     '_handle_voice_input_event', '_refresh_voice_status',
                     'cancel_voice_input', 'stop_tts', '_apply_speech_settings', '_composer_is_composing',
                     '_append_dictation', 'insert_recognized_text', 'discard_recognized_text',
                     '_resume_voice_input', 'toggle_voice_conversation', 'listen_once'):
            setattr(target, name, getattr(MainWindow, name).__get__(target))
        return target

    def test_every_request_stops_single_shot_capture_before_engine_submission(self):
        for source, images in (('chat', ()), ('chat', ('synthetic image',)), ('spire', ())):
            with self.subTest(source=source, images=images):
                h = self.harness()
                h.voice_conversation = False
                calls = []
                h.voice_input.cancel.side_effect = lambda: calls.append('stop microphone')
                for signal in (h.chat_requested, h.image_chat_requested, h.spire_requested):
                    signal.emit.side_effect = lambda *_a: calls.append('engine request')
                h.voice_resume_timer.start(1000)
                h._request_turn(source, 'Synthetic input', images)
                self.assertEqual(calls, ['stop microphone', 'engine request'])
                self.assertFalse(h.voice_resume_timer.isActive())

    def test_pending_recognition_is_sent_once_only_if_unchanged(self):
        h = self.harness()
        h.input_box.setEnabled(False)
        h._handle_stt_finished({'ok': True, 'text': 'Recognized phrase'})
        h.send_chat.assert_not_called()
        self.assertEqual(h._voice_pending_text, 'Recognized phrase')
        h.input_box.setEnabled(True)
        h._send_voice_pending()
        h._send_voice_pending()
        h.send_chat.assert_called_once()

    def test_pending_recognition_preserves_new_draft_and_pauses(self):
        for text, images, loading in (('Edited draft', [], False),
                                      ('Recognized phrase', ['image'], False),
                                      ('Recognized phrase', [], True), ('', [], False)):
            with self.subTest(text=text, images=images, loading=loading):
                h = self.harness()
                h._voice_pending_text = 'Recognized phrase'
                h.input_box.setPlainText(text)
                h.image_composer.images = images
                h.image_composer.loading = loading
                h._send_voice_pending()
                h.send_chat.assert_not_called()
                self.assertEqual(h.input_box.toPlainText(), text)
                self.assertFalse(h.voice_conversation)
                self.assertEqual(h._voice_pending_text, '')

    def test_queued_send_cannot_start_request_after_shutdown(self):
        h = self.harness()
        h._shutdown_started = True
        h._voice_pending_text = 'Recognized phrase'
        h.input_box.setPlainText('Recognized phrase')
        h._send_voice_pending()
        h.send_chat.assert_not_called()

    def test_pending_dictation_does_not_send_during_ime_composition(self):
        h = self.harness()
        h._voice_pending_text = 'Recognized phrase'
        h.input_box.setPlainText('Recognized phrase')
        APP.sendEvent(h.input_box, QInputMethodEvent('尚未完成', []))
        self.assertTrue(h._composer_is_composing())
        h._send_voice_pending()
        h.send_chat.assert_not_called()
        self.assertFalse(h.voice_conversation)
        self.assertEqual(h.input_box.toPlainText(), 'Recognized phrase')
        self.assertTrue(h._composer_is_composing())

    def test_partial_or_changed_draft_is_never_auto_sent(self):
        h = self.harness()
        h._voice_draft = 'Typed earlier'
        h.input_box.setPlainText('Edited while listening')
        h._handle_stt_finished({'ok': True, 'text': 'Recognized phrase'})
        self.assertEqual(h.input_box.toPlainText(), 'Edited while listening\nRecognized phrase')
        h.send_chat.assert_not_called()
        self.assertFalse(h.voice_conversation)

    def test_completed_dictation_preserves_preedit_cursor_and_draft(self):
        h = self.harness()
        h.input_box.setPlainText('  Synthetic draft  ')
        APP.sendEvent(h.input_box, QInputMethodEvent('正在选字', []))
        cursor = h.input_box.textCursor()
        position, anchor = cursor.position(), cursor.anchor()
        h.voice_resume_timer.start(10_000)
        h._handle_stt_finished({'ok': True, 'text': 'Completed dictation / 识别完成'})
        self.assertEqual(h.input_box.toPlainText(), '  Synthetic draft  ')
        self.assertEqual(h.input_box.textCursor().block().layout().preeditAreaText(), '正在选字')
        self.assertEqual((h.input_box.textCursor().position(), h.input_box.textCursor().anchor()), (position, anchor))
        self.assertEqual(h._held_dictation, 'Completed dictation / 识别完成')
        self.assertFalse(h.voice_conversation)
        self.assertFalse(h.voice_resume_timer.isActive())
        self.assertEqual(h._voice_pending_text, '')
        h.root_widget.set_dictation_pending.assert_called_with(True)
        self.assertIn('waiting for review', h.root_widget.set_voice_status.call_args.args[0])
        h.send_chat.assert_not_called()
        h.voice_input.start.assert_not_called()

    def test_empty_committed_draft_does_not_erase_composition_or_auto_send(self):
        h = self.harness()
        APP.sendEvent(h.input_box, QInputMethodEvent('未提交', []))
        h._handle_stt_finished({'ok': True, 'text': 'Recognized phrase'})
        self.assertEqual(h.input_box.toPlainText(), '')
        self.assertTrue(h._composer_is_composing())
        h.insert_recognized_text()
        self.assertEqual(h._held_dictation, 'Recognized phrase')
        self.assertTrue(h._composer_is_composing())
        h.send_chat.assert_not_called()

    def test_committing_ime_does_not_insert_or_send_without_manual_action(self):
        h = self.harness()
        h.input_box.setPlainText('  Before  ')
        cursor = h.input_box.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        h.input_box.setTextCursor(cursor)
        APP.sendEvent(h.input_box, QInputMethodEvent('你好', []))
        h._handle_stt_finished({'ok': True, 'text': 'Recognized phrase'})
        commit = QInputMethodEvent()
        commit.setCommitString('你好')
        APP.sendEvent(h.input_box, commit)
        committed = h.input_box.toPlainText()
        self.assertEqual(committed, '  Before  你好')
        self.assertEqual(h._held_dictation, 'Recognized phrase')
        h._send_voice_pending()
        h.send_chat.assert_not_called()
        h.insert_recognized_text()
        h.insert_recognized_text()
        self.assertEqual(h.input_box.toPlainText(), committed + '\nRecognized phrase')
        self.assertEqual(h._held_dictation, '')
        h.root_widget.set_dictation_pending.assert_called_with(False)
        h.input_box.undo()
        self.assertEqual(h.input_box.toPlainText(), committed)
        h.input_box.undo()
        self.assertEqual(h.input_box.toPlainText(), '  Before  ')
        h.send_chat.assert_not_called()
        h.voice_input.start.assert_not_called()

    def test_discard_preserves_active_composition_without_recording_or_sending(self):
        h = self.harness()
        h.input_box.setPlainText('Keep the draft')
        APP.sendEvent(h.input_box, QInputMethodEvent('保留组字', []))
        h._handle_stt_finished({'ok': True, 'text': 'Do not insert'})
        h.discard_recognized_text()
        self.assertEqual(h._held_dictation, '')
        self.assertEqual(h.input_box.toPlainText(), 'Keep the draft')
        self.assertEqual(h.input_box.textCursor().block().layout().preeditAreaText(), '保留组字')
        h.send_chat.assert_not_called()
        h.voice_input.start.assert_not_called()

    def test_manual_insert_waits_for_enabled_editor_and_is_undoable(self):
        h = self.harness()
        h.voice_conversation = False
        h._held_dictation = 'Recognized phrase'
        h.input_box.setPlainText('Keep trailing spaces  \n')
        h.input_box.setEnabled(False)
        h.insert_recognized_text()
        self.assertEqual(h._held_dictation, 'Recognized phrase')
        self.assertEqual(h.input_box.toPlainText(), 'Keep trailing spaces  \n')
        h.input_box.setEnabled(True)
        h.insert_recognized_text()
        self.assertEqual(h.input_box.toPlainText(), 'Keep trailing spaces  \nRecognized phrase')
        h.input_box.undo()
        self.assertEqual(h.input_box.toPlainText(), 'Keep trailing spaces  \n')
        h.send_chat.assert_not_called()

    def test_ordinary_dictation_preserves_whitespace_and_previous_undo(self):
        h = self.harness()
        h.voice_conversation = False
        h.input_box.insertPlainText('  Typed draft  ')
        h._handle_stt_finished({'ok': True, 'text': 'Recognized phrase'})
        self.assertEqual(h.input_box.toPlainText(), '  Typed draft  \nRecognized phrase')
        h.input_box.undo()
        self.assertEqual(h.input_box.toPlainText(), '  Typed draft  ')
        h.input_box.undo()
        self.assertEqual(h.input_box.toPlainText(), '')
        h.send_chat.assert_not_called()

    def test_new_capture_waits_for_held_dictation_to_be_resolved(self):
        h = self.harness()
        h.voice_conversation = False
        h._held_dictation = 'Review me'
        h.listen_once()
        h.voice_input.start.assert_not_called()
        self.assertEqual(h._held_dictation, 'Review me')
        h.discard_recognized_text()
        h.voice_input.start.assert_not_called()
        h.listen_once()  # Explicit gesture, mocked provider; no microphone.
        h.voice_input.start.assert_called_once()

    def test_voice_conversation_and_resume_respect_uncommitted_or_held_text(self):
        for mode in ('preedit', 'held', 'image_loading'):
            with self.subTest(mode=mode):
                h = self.harness()
                h.voice_conversation = False
                h.listen_once = Mock()
                if mode == 'preedit':
                    APP.sendEvent(h.input_box, QInputMethodEvent('尚未完成', []))
                elif mode == 'held':
                    h._held_dictation = 'Waiting text'
                else:
                    h.image_composer.loading = True
                h.toggle_voice_conversation()
                self.assertFalse(h.voice_conversation)
                h.voice_conversation = True
                h._resume_voice_input()
                self.assertFalse(h.voice_conversation)
                h.listen_once.assert_not_called()
                h.send_chat.assert_not_called()

    def test_empty_result_does_not_modify_editor_or_auto_send(self):
        h = self.harness()
        h.input_box.insertPlainText('Keep this')
        h._handle_stt_finished({'ok': True, 'text': '   '})
        self.assertEqual(h.input_box.toPlainText(), 'Keep this')
        self.assertTrue(h.input_box.document().isUndoAvailable())
        self.assertFalse(h.voice_conversation)
        h.send_chat.assert_not_called()

    def test_resume_requires_reply_and_actual_owned_speech_finish(self):
        h = self.harness()
        h._handle_speech_event({'kind': 'speech.finished', 'payload': {'turn_id': 'old'}})
        self.assertFalse(h._voice_audio_done)
        h._handle_speech_event({'kind': 'speech.finished', 'payload': {'turn_id': 'turn'}})
        self.assertTrue(h._voice_audio_done)
        self.assertFalse(h.voice_resume_timer.isActive())
        h._voice_result_ready = True
        h._maybe_resume_voice()
        self.assertTrue(h.voice_resume_timer.isActive())
        h.voice_resume_timer.stop()

    def test_failure_pauses_conversation_instead_of_retrying(self):
        h = self.harness()
        h._handle_speech_event({'kind': 'speech.failed', 'payload': {'turn_id': 'turn', 'error': 'Unavailable'}})
        self.assertFalse(h.voice_conversation)
        self.assertFalse(h.voice_resume_timer.isActive())

    def test_recognition_status_keeps_phase_and_bounded_hypothesis(self):
        h = self.harness()
        h.voice_input.busy = True
        h.voice_input.transcript = '中文测试。' * 80
        for phase, prefix, button, enabled in (
            ('connecting', 'Connecting voice input', 'Finish', True),
            ('listening', 'Listening...', 'Finish', True),
            ('finalizing', 'Finishing recognition', 'Finishing...', False),
        ):
            with self.subTest(phase=phase):
                h.voice_input.phase = phase
                h._handle_voice_input_event({'kind': 'transcript', 'text': 'Not the owned text'})
                text = h.root_widget.set_voice_status.call_args.args[0]
                self.assertTrue(text.startswith(prefix), text)
                self.assertIn('中文测试', text)
                self.assertLess(len(text), 240)
                self.assertNotIn('Not the owned text', text)
                self.assertEqual(h.listen_button.text(), button)
                self.assertEqual(h.listen_button.isEnabled(), enabled)

    def test_voice_status_distinguishes_synthesis_from_real_playback(self):
        h = self.harness()
        h.voice_conversation = False
        h.input_box.setEnabled(False)
        h.tts_enabled = False
        h._refresh_voice_status()
        self.assertEqual(h.root_widget.set_voice_status.call_args.args[0], '')
        h.tts_enabled = True
        h._refresh_voice_status()
        self.assertIn('Thinking', h.root_widget.set_voice_status.call_args.args[0])
        h._handle_speech_event({'kind': 'speech.started', 'payload': {'turn_id': 'one'}})
        self.assertNotIn('Speaking', h.root_widget.set_voice_status.call_args.args[0])
        h.input_box.setEnabled(True)
        h._refresh_voice_status()
        self.assertIn('Preparing voice', h.root_widget.set_voice_status.call_args.args[0])
        h._handle_speech_event({'kind': 'audio.started', 'payload': {'turn_id': 'one'}})
        self.assertIn('Speaking', h.root_widget.set_voice_status.call_args.args[0])
        h._handle_speech_event({'kind': 'audio.finished', 'payload': {'turn_id': 'old'}})
        self.assertIn('Speaking', h.root_widget.set_voice_status.call_args.args[0])
        h._handle_speech_event({'kind': 'audio.finished', 'payload': {'turn_id': 'one'}})
        self.assertIn('Preparing voice', h.root_widget.set_voice_status.call_args.args[0])
        h._handle_speech_event({'kind': 'speech.finished', 'payload': {'turn_id': 'one'}})
        self.assertEqual(h.root_widget.set_voice_status.call_args.args[0], '')
        h._handle_speech_event({'kind': 'audio.started', 'payload': {'turn_id': 'one'}})
        self.assertEqual(h.root_widget.set_voice_status.call_args.args[0], '')

    def test_recording_status_wins_over_interrupted_output(self):
        h = self.harness()
        h._voice_output_turn, h._voice_output_phase = 'turn', 'playing'
        h.voice_input.busy, h.voice_input.phase = True, 'listening'
        h._refresh_voice_status()
        self.assertIn('Listening', h.root_widget.set_voice_status.call_args.args[0])

    def test_cancel_recording_ends_turn_taking_and_preserves_draft(self):
        h = self.harness()
        h.input_box.setPlainText('Keep this draft / 保留草稿')
        h._voice_pending_text = 'Do not send'
        h.voice_resume_timer.start(1000)
        h.cancel_voice_input()
        self.assertFalse(h.voice_conversation)
        self.assertFalse(h.voice_resume_timer.isActive())
        self.assertEqual(h._voice_pending_text, '')
        self.assertEqual(h.root_widget.set_voice_status.call_args.args[0], '')
        self.assertEqual(h.input_box.toPlainText(), 'Keep this draft / 保留草稿')
        h.voice_input.cancel.assert_called_once()
        h.send_chat.assert_not_called()

    def test_stop_playback_clears_status_before_late_audio(self):
        h = self.harness()
        h.voice_conversation = False
        h._voice_output_turn, h._voice_output_phase = 'one', 'playing'
        h.stop_tts()
        h.speech.cancel.assert_called_once_with('stopped by user')
        h._handle_speech_event({'kind': 'audio.started', 'payload': {'turn_id': 'one'}})
        self.assertEqual(h.root_widget.set_voice_status.call_args.args[0], '')

    def test_apply_clears_quiet_cancellation_but_preserves_active_output(self):
        h = self.harness()
        h.voice_conversation = False
        h._voice_output_turn, h._voice_output_phase = 'one', 'playing'
        h.speech.active_turn_id = 'one'
        h._apply_speech_settings({'tts_enabled': True})
        self.assertIn('Speaking', h.root_widget.set_voice_status.call_args.args[0])
        h.voice_conversation = True
        h.voice_resume_timer.start(1000)
        h.speech.active_turn_id = ''
        h._apply_speech_settings({'tts_enabled': True, 'audio_output_device': 'Synthetic speaker'})
        self.assertEqual(h.root_widget.set_voice_status.call_args.args[0], '')
        self.assertEqual(h._voice_output_turn, '')
        self.assertFalse(h.voice_conversation)
        self.assertFalse(h.voice_resume_timer.isActive())

    def test_resume_status_requires_owned_playback_and_never_starts_capture(self):
        h = self.harness()
        h._voice_result_ready = True
        h._handle_speech_event({'kind': 'speech.finished', 'payload': {'turn_id': 'old'}})
        self.assertFalse(h.voice_resume_timer.isActive())
        h._handle_speech_event({'kind': 'speech.finished', 'payload': {'turn_id': 'turn'}})
        self.assertTrue(h.voice_resume_timer.isActive())
        self.assertIn('resumes shortly', h.root_widget.set_voice_status.call_args.args[0])
        h.voice_resume_timer.stop()

    def test_shutdown_ignores_recognition_and_playback_updates(self):
        h = self.harness()
        h._shutdown_started = True
        h.input_box.setPlainText('Keep it')
        h._handle_voice_input_event({'kind': 'listening'})
        h._handle_stt_finished({'ok': True, 'text': 'Do not append'})
        h._handle_speech_event({'kind': 'speech.started', 'payload': {'turn_id': 'turn'}})
        h.root_widget.set_voice_status.assert_not_called()
        self.assertEqual(h.input_box.toPlainText(), 'Keep it')
        self.assertEqual(h._voice_output_turn, '')


class FakeProcess:
    def __init__(self, stdout='Hello.', stderr='', code=0, stubborn=False):
        self.returncode = None
        self.stdout, self.stderr, self.code = stdout, stderr, code
        self.stubborn = stubborn
        self.terminated = self.killed = False
        self.before_result = lambda: None

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        if not self.stubborn:
            self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9

    def communicate(self, timeout=None):
        if self.stubborn and self.returncode is None:
            raise subprocess.TimeoutExpired('synthetic recognizer', timeout)
        if self.returncode is None:
            self.returncode = self.code
            self.before_result()
        return self.stdout, self.stderr


class WindowsRecognitionTests(unittest.TestCase):
    def recognize(self, process, update=None, token=None, stop=None, config=None):
        with patch('stt.platform.system', return_value='Windows'), \
                patch('stt.subprocess.Popen', return_value=process) as launch:
            result = WindowsSpeechSTT(config or {}).listen_stream(update, stop, token)
        return result, launch

    def test_utf8_completed_phrase_and_no_shell(self):
        process = FakeProcess(stdout='你好，今天怎么样？')
        result, launch = self.recognize(process)
        self.assertEqual(result['text'], '你好，今天怎么样？')
        self.assertTrue(result['ok'])
        self.assertEqual(launch.call_args.kwargs['encoding'], 'utf-8')
        self.assertFalse(launch.call_args.kwargs.get('shell', False))
        self.assertFalse(process.terminated)

    def test_pre_cancel_or_finish_does_not_launch_recorder(self):
        token, stop = CancellationToken(), threading.Event()
        token.cancel()
        stop.set()
        for cancelled, finished in ((token, None), (None, stop)):
            result, launch = self.recognize(FakeProcess(), token=cancelled, stop=finished)
            launch.assert_not_called()
            self.assertTrue(result['cancelled'])

    def test_cancel_terminates_owned_recorder_and_discards_text(self):
        token = CancellationToken()
        process = FakeProcess()
        result, _ = self.recognize(process, lambda _event: token.cancel(), token)
        self.assertTrue(process.terminated)
        self.assertTrue(result['cancelled'])
        self.assertEqual(result['text'], '')

    def test_late_cancel_does_not_publish_completed_phrase(self):
        token, process = CancellationToken(), FakeProcess()
        process.before_result = token.cancel
        result, _ = self.recognize(process, token=token)
        self.assertTrue(result['cancelled'])
        self.assertEqual(result['text'], '')

    def test_finish_reaps_recorder_and_does_not_invent_partial_phrase(self):
        stop, process = threading.Event(), FakeProcess()
        result, _ = self.recognize(process, lambda _event: stop.set(), stop=stop)
        self.assertTrue(process.terminated)
        self.assertFalse(result['ok'])
        self.assertEqual(result['text'], '')
        self.assertIn('completed phrase', result['error'])

    def test_timeout_escalates_cleanup_only_for_owned_process(self):
        process = FakeProcess(stubborn=True)
        with patch('stt.time.monotonic', side_effect=[0, 100]):
            result, _ = self.recognize(process)
        self.assertFalse(result['ok'])
        self.assertIn('timed out', result['error'])
        self.assertTrue(process.terminated)
        self.assertTrue(process.killed)

    def test_failed_process_does_not_expose_configured_credential(self):
        key = 'sk-test-credential-123456789'
        result, _ = self.recognize(FakeProcess(stderr='Failure: ' + key, code=1),
                                   config={'stt_bailian_api_key': key})
        self.assertFalse(result['ok'])
        self.assertNotIn(key, result['error'])


if __name__ == '__main__':
    unittest.main()
