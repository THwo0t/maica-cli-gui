"""Production capture/ASR/draft integration, with generated PCM and fake I/O only."""
from contextlib import contextmanager
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtTest import QSignalSpy
from runtime_events import CancellationToken
from streaming_stt import microphone_chunks
from voice_input import VoiceInputController
from test_voice_input import APP, Socket, wait_until
import test_daily_flow as daily_tests
import test_thread_dictation as thread_tests

CONFIG = dict(stt_provider='bailian_paraformer', stt_language='en',
              stt_bailian_api_key='sk-synthetic-not-a-real-credential',
              stt_auto_finish=False, audio_input_device='Synthetic input only')
PCM = b'\x01\x10' * 1600


class FakeInput:
    """Callback input only: a blocking read is never needed or permitted."""

    def __init__(self, devices, **options):
        assert options['samplerate'] == 16000 and options['blocksize'] == 1600
        assert options['channels'] == 1 and options['dtype'] == 'int16'
        assert options['device'] == 'Synthetic input only'
        self.devices, self.options = devices, options
        self.started = threading.Event()
        self.closing = threading.Event()
        self.closed = threading.Event()
        self.close_gate = threading.Event()
        self.close_gate.set()
        devices.inputs.append(self)

    def __enter__(self):
        self.devices.open_count += 1
        self.devices.peak = max(self.devices.peak, self.devices.open_count)
        self.started.set()
        return self

    def feed(self, pcm=PCM, overflow=False):
        assert self.started.is_set() and not self.closed.is_set()
        self.options['callback'](pcm, len(pcm) // 2, None,
                                 SimpleNamespace(input_overflow=overflow))

    def __exit__(self, *_args):
        self.closing.set()
        try:
            assert self.close_gate.wait(2), 'Fake close gate cleanup deadline'
        finally:
            self.devices.open_count -= 1
            self.closed.set()


class RecognitionSocket(Socket):
    def __init__(self, devices):
        super().__init__()
        self.devices = devices
        self.binary = []

    def send_binary(self, raw):
        self.binary.append(raw)
        self.message('result-generated', dict(text=self.devices.text, begin_time=0,
                                              sentence_end=True))


class Devices:
    def __init__(self):
        self.inputs, self.sockets = [], []
        self.open_count = self.peak = 0
        self.text = 'A generated phrase.'

    def input(self, **options):
        return FakeInput(self, **options)

    def connection(self, *_args, **_kwargs):
        socket = RecognitionSocket(self)
        self.sockets.append(socket)
        return socket


@contextmanager
def fake_devices(controller=None):
    devices = Devices()
    with patch.dict(sys.modules, dict(
            sounddevice=SimpleNamespace(RawInputStream=devices.input),
            websocket=SimpleNamespace(create_connection=devices.connection))):
        try:
            yield devices
        finally:
            if controller:
                controller.close()
            for stream in devices.inputs:
                stream.close_gate.set()
            wait_until(lambda: all(stream.closed.is_set() for stream in devices.inputs))
            wait_until(lambda: not any(thread.name in {'maica-voice-input', 'maica-asr-receive'}
                                       for thread in threading.enumerate()))


class CaptureTests(unittest.TestCase):
    def test_device_end_before_finish_fails_partial_but_cancel_still_discards(self):
        for cancel in (False, True):
            with self.subTest(cancel=cancel):
                controller = VoiceInputController(CONFIG)
                results = []
                controller.finished.connect(results.append)
                release = threading.Event()

                def partial_send(socket, raw):
                    socket.binary.append(raw)
                    socket.message('result-generated', dict(text='Unfinished phrase',
                        begin_time=0, sentence_end=False))
                    assert release.wait(2), 'Synthetic send cleanup deadline'

                with fake_devices(controller) as devices:
                    try:
                        with patch.object(RecognitionSocket, 'send_binary', partial_send):
                            controller.start()
                            wait_until(lambda: len(devices.inputs) == 1 and devices.inputs[0].started.is_set())
                            stream = devices.inputs[0]
                            stream.feed()
                            wait_until(lambda: controller.transcript == 'Unfinished phrase')
                            # Keep the worker inside send_binary until both events
                            # are set; otherwise this race depends on scheduling.
                            stream.options['finished_callback']()
                            controller.cancel() if cancel else controller.finish()
                            release.set()
                            wait_until(stream.closed.is_set)
                            if cancel:
                                APP.processEvents()
                                self.assertEqual(results, [])
                            else:
                                wait_until(lambda: len(results) == 1)
                                self.assertFalse(results[0]['ok'], results)
                                self.assertEqual(results[0]['text'], '')
                                self.assertIn('input ended', results[0]['error'])
                    finally:
                        release.set()

    def test_callback_copies_pcm_and_finish_discards_queued_input(self):
        token, stop = CancellationToken(), threading.Event()
        with fake_devices() as devices, microphone_chunks(CONFIG, stop, token) as chunks:
            stream = devices.inputs[0]
            buffer = bytearray(PCM)
            stream.feed(buffer)
            buffer[:] = b'\0' * len(buffer)
            self.assertEqual(next(chunks), PCM)
            stream.feed()
            stop.set()
            self.assertEqual(list(chunks), [])
        self.assertTrue(stream.closed.is_set())

    def test_device_and_queue_overrun_fail_without_silent_truncation(self):
        for hardware in (False, True):
            with self.subTest(hardware=hardware), fake_devices() as devices:
                with self.assertRaisesRegex(RuntimeError, 'Microphone overrun'):
                    with microphone_chunks(CONFIG, threading.Event(), CancellationToken()) as chunks:
                        if hardware:
                            devices.inputs[0].feed(overflow=True)
                        else:
                            for _ in range(11):
                                devices.inputs[0].feed()
                        next(chunks)

    def test_finish_cannot_mask_overrun_as_a_complete_phrase(self):
        stop = threading.Event()
        with fake_devices() as devices, self.assertRaisesRegex(RuntimeError, 'Microphone overrun'):
            with microphone_chunks(CONFIG, stop, CancellationToken()) as chunks:
                devices.inputs[0].feed(overflow=True)
                stop.set()
                self.assertEqual(list(chunks), [])

    def test_cancelled_or_finished_request_never_opens_input(self):
        for cancelled in (False, True):
            with self.subTest(cancelled=cancelled), fake_devices() as devices:
                token, stop = CancellationToken(), threading.Event()
                if cancelled:
                    from runtime_events import TurnCancelled
                    token.cancel()
                    with self.assertRaises(TurnCancelled):
                        with microphone_chunks(CONFIG, stop, token):
                            self.fail('Cancelled request entered capture')
                else:
                    stop.set()
                    with microphone_chunks(CONFIG, stop, token) as chunks:
                        self.assertEqual(list(chunks), [])
                self.assertEqual(devices.inputs, [])

    def test_capture_timeout_applies_without_pcm_and_unexpected_end_is_failure(self):
        with fake_devices(), patch('streaming_stt.time.monotonic', side_effect=[0, 3]):
            with microphone_chunks(dict(CONFIG, stt_timeout=2), threading.Event(),
                                   CancellationToken()) as chunks:
                self.assertEqual(list(chunks), [])
        with fake_devices() as devices:
            with self.assertRaisesRegex(RuntimeError, 'input ended'):
                with microphone_chunks(CONFIG, threading.Event(), CancellationToken()) as chunks:
                    devices.inputs[0].options['finished_callback']()
                    next(chunks)

    def test_stt_error_summary_handles_fallback_secrets_and_empty_results(self):
        from stt import compact_stt_error
        key = 'independent-synthetic-synthesis-key'
        error = compact_stt_error('401 Unauthorized ' + key, dict(tts_bailian_api_key=key))
        self.assertIn('tts_bailian_api_key', error)
        self.assertIn('STT', error)
        self.assertNotIn(key, error)
        error = compact_stt_error('plain failure ' + key + '\n' + 'x' * 400,
                                  dict(stt_bailian_api_key=key))
        self.assertNotIn(key, error)
        self.assertNotIn('\n', error)
        self.assertLessEqual(len(error), 220)
        self.assertEqual(compact_stt_error(''), 'Unknown STT error.')

    def test_cancel_without_pcm_closes_capture_and_retry_waits_for_close(self):
        controller = VoiceInputController(CONFIG)
        results = []
        controller.finished.connect(results.append)
        with fake_devices(controller) as devices:
            self.assertTrue(controller.start())
            wait_until(lambda: len(devices.inputs) == 1 and devices.inputs[0].started.is_set())
            old = devices.inputs[0]
            old.close_gate.clear()
            controller.cancel()
            wait_until(old.closing.is_set)
            self.assertTrue(controller.start())
            wait_until(lambda: len(devices.sockets) == 2)
            # The new worker has connected, but cannot open a second input.
            deadline = time.monotonic() + .1
            while time.monotonic() < deadline:
                APP.processEvents()
                time.sleep(.005)
            self.assertEqual(len(devices.inputs), 1)
            old.close_gate.set()
            wait_until(lambda: len(devices.inputs) == 2 and devices.inputs[1].started.is_set())
            self.assertTrue(old.closed.is_set())
            devices.inputs[1].feed()
            wait_until(lambda: controller.transcript == devices.text)
            controller.finish()
            wait_until(lambda: len(results) == 1)
            self.assertEqual(results[0]['text'], devices.text)
            self.assertEqual(devices.peak, 1)
            self.assertTrue(all(socket.closed for socket in devices.sockets))

    def test_cancel_while_waiting_for_capture_never_opens_retired_input(self):
        first, second = VoiceInputController(CONFIG), VoiceInputController(CONFIG)
        with fake_devices(first) as devices:
            try:
                first.start()
                wait_until(lambda: len(devices.inputs) == 1 and devices.inputs[0].started.is_set())
                second.start()
                wait_until(lambda: len(devices.sockets) == 2)
                second.cancel()
                first.cancel()
                wait_until(lambda: not any(t.name == 'maica-voice-input' for t in threading.enumerate()))
                self.assertEqual(len(devices.inputs), 1)
                self.assertEqual(devices.peak, 1)
            finally:
                second.close()

    def test_server_failure_with_no_pcm_closes_capture_and_redacts_credentials(self):
        controller = VoiceInputController(CONFIG)
        results = []
        controller.finished.connect(results.append)
        with fake_devices(controller) as devices:
            controller.start()
            wait_until(lambda: len(devices.inputs) == 1 and devices.inputs[0].started.is_set())
            devices.sockets[0].message('task-failed', error_message=CONFIG['stt_bailian_api_key'])
            wait_until(lambda: len(results) == 1)
            self.assertFalse(results[0]['ok'])
            self.assertNotIn(CONFIG['stt_bailian_api_key'], results[0]['error'])
            self.assertTrue(devices.inputs[0].closed.is_set())


class DraftPipelineTests(unittest.TestCase):
    window = daily_tests.DailyFlowTests.window
    wait = daily_tests.DailyFlowTests.wait

    def start_capture(self, window, devices, start):
        count = len(devices.inputs)
        start()
        wait_until(lambda: len(devices.inputs) == count + 1 and devices.inputs[-1].started.is_set())
        wait_until(lambda: window.voice_input.phase == 'listening')
        return devices.inputs[-1]

    def test_activity_disabled_and_provider_errors_are_actionable_and_redacted(self):
        with self.window() as (window, engine, *_):
            desk, _unused = thread_tests.ThreadDictationTests.prepare(self, window, engine)
            from stt import create_stt
            window.voice_input.provider_factory = create_stt
            saved = tuple(engine.store.conn.iterdump())
            desk.question.setPlainText('Keep this question.')
            with fake_devices(window.voice_input) as devices:
                window.voice_input.configure(dict(CONFIG, stt_provider='off'))
                desk.dictate_button.click()
                self.wait(lambda: not window.voice_input.busy)
                self.assertIn('STT provider is disabled', desk.status.text())
                self.assertEqual(devices.inputs, [])
                self.assertEqual(devices.sockets, [])
                custom = 'private-synthetic-tts-fixture'
                window.voice_input.configure(dict(CONFIG, tts_bailian_api_key=custom))
                stream = self.start_capture(window, devices, desk.dictate_button.click)
                devices.sockets[0].message('task-failed', error_message=(
                    'Try again ' + custom + ' ' + CONFIG['stt_bailian_api_key']))
                self.wait(lambda: not window.voice_input.busy)
                self.assertIn('STT failed:', desk.status.text())
                self.assertIn('Try again', desk.status.text())
                self.assertNotIn(custom, desk.status.text())
                self.assertNotIn(CONFIG['stt_bailian_api_key'], desk.status.text())
                self.assertTrue(stream.closed.is_set())
                self.assertEqual(desk.question.canonicalText(), 'Keep this question.')
            self.assertEqual(tuple(engine.store.conn.iterdump()), saved)
            engine.client.chat_with_usage.assert_not_called()

    def test_activity_auth_and_dependency_errors_point_to_stt_not_tts(self):
        with self.window() as (window, engine, *_):
            desk, _unused = thread_tests.ThreadDictationTests.prepare(self, window, engine)
            from stt import create_stt
            window.voice_input.provider_factory = create_stt
            key, other = 'independent-synthetic-recognition-key', 'independent-synthetic-synthesis-key'
            window.voice_input.configure(dict(CONFIG, stt_bailian_api_key=key, tts_bailian_api_key=other))
            desk.question.setPlainText('Keep this question.')
            saved = tuple(engine.store.conn.iterdump())
            with fake_devices(window.voice_input) as devices:
                for error, expected in (
                    ('Handshake status 401 Unauthorized InvalidApiKey ' + key + ' ' + other,
                     'stt_bailian_api_key'),
                    ('websocket-client is required ' + key + ' ' + other, 'Paraformer STT'),
                ):
                    with self.subTest(error=expected), patch.object(
                            sys.modules['websocket'], 'create_connection', side_effect=RuntimeError(error)):
                        desk.dictate_button.click()
                        self.wait(lambda: not window.voice_input.busy)
                        self.assertIn(expected, desk.status.text())
                        self.assertNotIn('tts_bailian_api_key', desk.status.text())
                        self.assertNotIn('CosyVoice', desk.status.text())
                        self.assertNotIn(key, desk.status.text())
                        self.assertNotIn(other, desk.status.text())
                        self.assertEqual(desk.question.canonicalText(), 'Keep this question.')
                self.assertEqual(devices.inputs, [])
                self.assertEqual(devices.sockets, [])
            self.assertEqual(tuple(engine.store.conn.iterdump()), saved)
            engine.client.chat_with_usage.assert_not_called()

    def test_main_draft_success_overrun_cancel_and_retry_never_send_or_save(self):
        for language, words in (('en', 'A generated phrase.'), ('zh', '\u7a97\u5916\u7684\u96e8\u505c\u4e86\u3002')):
            with self.subTest(language=language), self.window() as (window, engine, *_):
                window.voice_input.configure(dict(CONFIG, stt_language=language))
                saved = tuple(engine.store.conn.iterdump())
                original = 'Keep my main draft / \u8349\u7a3f'
                window.input_box.setPlainText(original)
                sent = QSignalSpy(window.chat_requested)
                with fake_devices(window.voice_input) as devices:
                    devices.text = words
                    stream = self.start_capture(window, devices, window.listen_button.click)
                    stream.feed(overflow=True)
                    self.wait(lambda: not window.voice_input.busy)
                    self.assertEqual(window.input_box.toPlainText(), original)
                    stream = self.start_capture(window, devices, window.listen_button.click)
                    window.cancel_voice_input()
                    wait_until(stream.closed.is_set)
                    self.assertEqual(window.input_box.toPlainText(), original)
                    stream = self.start_capture(window, devices, window.listen_button.click)
                    stream.feed()
                    self.wait(lambda: window.voice_input.transcript == words)
                    window.listen_button.click()
                    self.wait(lambda: not window.voice_input.busy)
                    self.assertEqual(window.input_box.toPlainText(), original + '\n' + words)
                    self.assertTrue(stream.closed.is_set())
                    self.assertEqual(devices.peak, 1)
                self.assertEqual(sent.count(), 0)
                self.assertEqual(tuple(engine.store.conn.iterdump()), saved)
                engine.client.chat_with_usage.assert_not_called()

    def test_saved_thread_success_overrun_cancel_and_retry_preserve_both_drafts(self):
        for language, words in (('en', 'Why does the lamp stay?'), ('zh', '\u4e3a\u4ec0\u4e48\u8fd9\u76cf\u706f\u8fd8\u4eae\u7740\uff1f')):
            with self.subTest(language=language), self.window() as (window, engine, *_):
                desk, _unused = thread_tests.ThreadDictationTests.prepare(self, window, engine, creative=True)
                # Replace the convenience SyntheticSTT before starting anything.
                from stt import create_stt
                window.voice_input.provider_factory = create_stt
                window.voice_input.configure(dict(CONFIG, stt_language=language))
                window.input_box.setPlainText('Keep the main draft / \u8349\u7a3f')
                original = 'Typed\u00a0question\r\nnext\u2028end\u2029.'
                desk.question.setPlainText(original)
                saved = tuple(engine.store.conn.iterdump())
                requests = QSignalSpy(window.thread_storage_requested)
                with fake_devices(window.voice_input) as devices:
                    devices.text = words
                    stream = self.start_capture(window, devices, desk.dictate_button.click)
                    stream.feed(overflow=True)
                    self.wait(lambda: not window.voice_input.busy)
                    self.assertEqual(desk.question.canonicalText(), original)
                    self.assertIn('Microphone overrun', desk.status.text())
                    stream = self.start_capture(window, devices, desk.dictate_button.click)
                    window.cancel_voice_input()
                    wait_until(stream.closed.is_set)
                    self.assertEqual(desk.question.canonicalText(), original)
                    stream = self.start_capture(window, devices, desk.dictate_button.click)
                    stream.feed()
                    self.wait(lambda: window.voice_input.transcript == words)
                    desk.dictate_button.click()
                    self.wait(lambda: not window.voice_input.busy)
                    self.assertEqual(desk.question.canonicalText(), original + '\n' + words)
                    self.assertEqual(devices.peak, 1)
                self.assertEqual(requests.count(), 0)
                self.assertEqual(window.input_box.toPlainText(), 'Keep the main draft / \u8349\u7a3f')
                self.assertEqual(tuple(engine.store.conn.iterdump()), saved)
                engine.client.chat_with_usage.assert_not_called()


if __name__ == '__main__':
    unittest.main()
