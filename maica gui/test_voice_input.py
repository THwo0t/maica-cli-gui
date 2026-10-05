"""Deterministic duplex recognition and voice turn-taking, with no microphone/API."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPushButton, QTextEdit
from runtime_events import CancellationToken
from stt import DashScopeParaformerSTT
from streaming_stt import ParaformerStream, RecognitionTranscript, pcm_level
from voice_input import VoiceInputController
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
            _voice_result_ready=False, _voice_audio_done=False, _voice_pending_send=False,
            _voice_draft='', _shutdown_started=False, voice_resume_timer=QTimer(),
            root_widget=Mock(), presentation=Mock(), avatar_controller=Mock(),
            listen_button=QPushButton(), input_box=QTextEdit(), image_composer=SimpleNamespace(images=[]),
            last_tts_error='', add_system_message=Mock(), send_chat=Mock(), _stop_avatar_speaking=Mock())
        target.voice_resume_timer.setSingleShot(True)
        for name in ('_maybe_resume_voice', '_end_voice_conversation', '_send_voice_pending',
                     '_handle_stt_finished', '_handle_speech_event'):
            setattr(target, name, getattr(MainWindow, name).__get__(target))
        return target

    def test_partial_or_changed_draft_is_never_auto_sent(self):
        h = self.harness()
        h._voice_draft = 'Typed earlier'
        h.input_box.setPlainText('Edited while listening')
        h._handle_stt_finished({'ok': True, 'text': 'Recognized phrase'})
        self.assertEqual(h.input_box.toPlainText(), 'Edited while listening\nRecognized phrase')
        h.send_chat.assert_not_called()
        self.assertFalse(h.voice_conversation)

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


if __name__ == '__main__':
    unittest.main()
