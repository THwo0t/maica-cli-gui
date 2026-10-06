"""Streaming audio ordering/backpressure tests; no cloud calls or physical output."""
import json
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication
from PySide6.QtMultimedia import QtAudio
from runtime_events import CancellationToken, TurnCancelled
from pcm_audio import PCMBuffer, QtPCMPlayer
from speech import SpeechController
from tts import BailianCosyVoiceTTS

APP = QApplication.instance() or QApplication([])


def wait_until(predicate):
    deadline = time.monotonic() + 3
    while not predicate() and time.monotonic() < deadline:
        APP.processEvents()
        time.sleep(.005)
    assert predicate(), 'Audio worker did not complete'


class BufferTests(unittest.TestCase):
    def test_bounded_producer_unblocks_on_cancel(self):
        token = CancellationToken()
        buffer = PCMBuffer(token, capacity=8)
        result = []
        def producer():
            try:
                buffer.write(b'x' * 100)
            except TurnCancelled:
                result.append('cancelled')
        worker = threading.Thread(target=producer)
        worker.start()
        wait_until(lambda: buffer.snapshot()[0] == 8)
        self.assertTrue(worker.is_alive())
        token.cancel()
        worker.join(1)
        self.assertEqual(result, ['cancelled'])
        self.assertEqual(buffer.snapshot()[0], 0)
        buffer.close()

    def test_odd_network_chunks_are_aligned_and_bad_tail_rejected(self):
        buffer = PCMBuffer(CancellationToken())
        buffer.write(b'a')
        self.assertEqual(buffer.read(20), b'')
        buffer.write(b'bcd')
        self.assertEqual(buffer.read(20), b'abcd')
        buffer.finish()
        self.assertFalse(buffer.snapshot()[2])
        buffer.close()
        buffer = PCMBuffer(CancellationToken())
        buffer.write(b'x')
        buffer.finish()
        self.assertTrue(buffer.snapshot()[2])
        self.assertEqual(buffer.snapshot()[0], 0)
        buffer.close()


class Sink:
    def __init__(self, format):
        self.sample_rate = format.sampleRate()
        self.capacity = 0
        self.queued = 0
        self.processed = 0
        self.payload = bytearray()
        self.closed = False

    def setBufferSize(self, value): self.capacity = value
    def start(self): return self
    def error(self): return QtAudio.Error.NoError
    def bytesFree(self): return self.capacity - self.queued
    def state(self): return QtAudio.State.ActiveState if self.queued else QtAudio.State.IdleState
    def processedUSecs(self): return self.processed * 1_000_000 // (self.sample_rate * 2)
    def write(self, data):
        self.payload.extend(data)
        self.queued += len(data)
        return len(data)
    def advance(self):
        self.processed += self.queued
        self.queued = 0
    def reset(self): self.closed = True
    def deleteLater(self): pass


class PlaybackTests(unittest.TestCase):
    def test_error_between_pump_checks_is_not_successful_completion(self):
        player = QtPCMPlayer(sink_factory=Sink)
        buffer = PCMBuffer(CancellationToken())
        self.addCleanup(buffer.close)
        self.addCleanup(player.stop)
        buffer.write(b'\0\0' * 100)
        buffer.finish()
        failed, finished = [], []
        player.failed.connect(lambda path, error: failed.append((path, error)))
        player.finished.connect(finished.append)
        player.play('interrupted', buffer, 1000)
        player.timer.stop()
        player.sink.advance()
        snapshot = buffer.snapshot
        checks = 0

        def interrupted_snapshot():
            nonlocal checks
            checks += 1
            if checks == 2:
                buffer.finish('Synthesis interrupted')
            return snapshot()

        with patch.object(buffer, 'snapshot', interrupted_snapshot):
            player._pump()
        self.assertEqual(failed, [('interrupted', 'Synthesis interrupted')])
        self.assertEqual(finished, [])
        self.assertIsNone(player.sink)

    def test_cancel_between_pump_checks_does_not_finish(self):
        token = CancellationToken()
        buffer = PCMBuffer(token)
        player = QtPCMPlayer(sink_factory=Sink)
        self.addCleanup(buffer.close)
        self.addCleanup(player.stop)
        buffer.write(b'\0\0' * 100)
        buffer.finish()
        failed, finished = [], []
        player.failed.connect(lambda *_: failed.append(True))
        player.finished.connect(finished.append)
        player.play('cancelled', buffer, 1000)
        player.timer.stop()
        player.sink.advance()
        snapshot = buffer.snapshot
        checks = 0

        def cancelled_snapshot():
            nonlocal checks
            checks += 1
            if checks == 2:
                token.cancel()
            return snapshot()

        with patch.object(buffer, 'snapshot', cancelled_snapshot):
            player._pump()
        self.assertEqual(finished, [])
        self.assertEqual(failed, [])
        self.assertIsNone(player.sink)

    def test_stop_in_started_callback_does_not_resume_pump(self):
        player = QtPCMPlayer(sink_factory=Sink)
        buffer = PCMBuffer(CancellationToken())
        self.addCleanup(buffer.close)
        self.addCleanup(player.stop)
        player.play('one', buffer, 1000)
        player.timer.stop()
        buffer.write(b'\x00\x20' * 100)
        levels = []
        player.amplitude_for.connect(lambda path, value: levels.append((path, value)))
        player.started.connect(lambda _: player.stop())
        player._pump()
        self.assertEqual(levels, [('one', 0.0)])
        self.assertIsNone(player.buffer)

    def test_replace_in_started_callback_does_not_touch_new_timeline(self):
        player = QtPCMPlayer(sink_factory=Sink)
        old, new = PCMBuffer(CancellationToken()), PCMBuffer(CancellationToken())
        self.addCleanup(old.close)
        self.addCleanup(new.close)
        self.addCleanup(player.stop)
        player.play('old', old, 1000)
        player.timer.stop()
        first_sink = player.sink
        old.write(b'\x00\x20' * 100)
        new.write(b'\x00\x20' * 100)
        levels = []
        player.amplitude_for.connect(lambda path, value: levels.append((path, value)))
        player.started.connect(lambda path: player.play('new', new, 1000) if path == 'old' else None)
        player._pump()
        player.timer.stop()
        self.assertTrue(first_sink.closed)
        self.assertEqual(player.path, 'new')
        self.assertEqual([path for path, _ in levels], ['old', 'new'])
        self.assertAlmostEqual(player.level, .25 * .68)

    def test_stop_in_amplitude_callback_does_not_resume_pump(self):
        player = QtPCMPlayer(sink_factory=Sink)
        buffer = PCMBuffer(CancellationToken())
        self.addCleanup(buffer.close)
        self.addCleanup(player.stop)
        player.play('one', buffer, 1000)
        player.timer.stop()
        buffer.write(b'\x00\x20' * 100)
        player.amplitude_for.connect(lambda _, value: player.stop() if value > 0 else None)
        player._pump()
        self.assertIsNone(player.buffer)
        self.assertFalse(player.timer.isActive())

    def test_replacement_during_stop_zero_signal_owns_output(self):
        player = QtPCMPlayer(sink_factory=Sink)
        old, pending, latest = [PCMBuffer(CancellationToken()) for _ in range(3)]
        for buffer in (old, pending, latest):
            self.addCleanup(buffer.close)
            buffer.write(b'\x00\x20' * 100)
        self.addCleanup(player.stop)
        player.play('old', old, 1000)
        player.timer.stop()
        levels = []
        player.amplitude_for.connect(lambda path, value: levels.append((path, value)))
        player.amplitude_for.connect(lambda path, value: player.play('latest', latest, 1000)
                                     if path == 'old' and value == 0 else None)
        player.play('superseded', pending, 1000)
        player.timer.stop()
        self.assertEqual(player.path, 'latest')
        self.assertIs(player.buffer, latest)
        self.assertNotIn('superseded', [path for path, _ in levels])

    def test_finished_callback_can_start_next_output(self):
        player = QtPCMPlayer(sink_factory=Sink)
        first, second = PCMBuffer(CancellationToken()), PCMBuffer(CancellationToken())
        for buffer in (first, second):
            self.addCleanup(buffer.close)
            buffer.write(b'\x00\x20' * 100)
            buffer.finish()
        self.addCleanup(player.stop)
        finished = []
        player.finished.connect(finished.append)
        player.finished.connect(lambda path: player.play('second', second, 1000)
                                if path == 'first' else None)
        player.play('first', first, 1000)
        player.timer.stop()
        player.sink.advance()
        player._pump()
        player.timer.stop()
        self.assertEqual(finished, ['first'])
        self.assertEqual(player.path, 'second')
        player.sink.advance()
        player._pump()
        self.assertEqual(finished, ['first', 'second'])
        self.assertIsNone(player.sink)

    def test_playback_starts_before_eof_and_finish_waits_for_drain(self):
        sinks = []
        def factory(format):
            sink = Sink(format)
            sinks.append(sink)
            return sink
        player = QtPCMPlayer(sink_factory=factory)
        buffer = PCMBuffer(CancellationToken())
        buffer.write(b'\x00\x20' * 200)
        started, finished, levels = [], [], []
        player.started.connect(started.append)
        player.finished.connect(finished.append)
        player.amplitude_for.connect(lambda _, value: levels.append(value))
        player.play('one', buffer, 1000)
        player.timer.stop()
        self.assertEqual(started, ['one'])
        self.assertFalse(buffer.done)
        self.assertTrue(any(value > 0 for value in levels))
        buffer.finish()
        self.assertFalse(finished)
        for _ in range(4):
            sinks[0].advance()
            player._pump()
        self.assertEqual(finished, ['one'])
        self.assertEqual(sinks[0].payload, b'\x00\x20' * 200)
        self.assertEqual(levels[-1], 0)
        buffer.close()

    def test_replacement_and_producer_error_release_output(self):
        player = QtPCMPlayer(sink_factory=Sink)
        old, new = PCMBuffer(CancellationToken()), PCMBuffer(CancellationToken())
        old.write(b'\0\0' * 100)
        new.write(b'\0\0' * 100)
        failed, finished = [], []
        player.failed.connect(lambda path, error: failed.append((path, error)))
        player.finished.connect(finished.append)
        player.play('old', old, 1000)
        first = player.sink
        player.play('new', new, 1000)
        self.assertTrue(first.closed)
        new.finish('Synthesis interrupted')
        player._pump()
        self.assertEqual(failed, [('new', 'Synthesis interrupted')])
        self.assertFalse(finished)
        self.assertFalse(player.timer.isActive())
        old.close()
        new.close()


class StreamPlayer(QObject):
    started = Signal(str)
    amplitude_for = Signal(str, float)
    finished = Signal(str)
    failed = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.artifacts = []
    def configure(self, *_): pass
    def stop(self): pass
    def play_stream(self, artifact):
        self.artifacts.append(artifact)
        self.started.emit(str(artifact.path))


class ControllerTests(unittest.TestCase):
    def test_incoming_audio_is_ready_before_remote_task_finishes(self):
        gate = threading.Event()
        class Provider:
            def synthesize_stream(self, text, on_audio, token):
                on_audio(b'\0\0' * 100)
                gate.wait(2)
                token.check()
        player = StreamPlayer()
        controller = SpeechController({'language': 'en'}, player=player,
                                      provider_factory=lambda _: Provider())
        controller.begin('one')
        controller.finish('one', 'Hello there.')
        wait_until(lambda: bool(player.artifacts))
        self.assertEqual(controller._session.pending, 1)
        self.assertFalse(player.artifacts[0].pcm.done)
        gate.set()
        wait_until(lambda: controller._session.pending == 0)
        player.finished.emit(str(player.artifacts[0].path))
        self.assertIsNone(controller._session)
        self.assertFalse(controller._owned_streams)
        controller.close()
        controller._executor.shutdown(wait=True)

    def test_parallel_arrival_is_ordered_and_late_finish_ignored(self):
        gate = threading.Event()
        class Provider:
            def synthesize_stream(self, text, on_audio, token):
                if text.startswith('First'):
                    gate.wait(2)
                token.check()
                on_audio(b'\0\0' * 100)
        player = StreamPlayer()
        controller = SpeechController({'language': 'en'}, player=player,
                                      provider_factory=lambda _: Provider())
        controller.begin('one')
        controller.finish('one', 'First sentence. Second sentence.')
        wait_until(lambda: 1 in controller._session.ready)
        self.assertFalse(player.artifacts)
        gate.set()
        wait_until(lambda: bool(player.artifacts))
        first = player.artifacts[0]
        self.assertEqual(first.sequence, 0)
        player.finished.emit(str(first.path))
        self.assertEqual(player.artifacts[-1].sequence, 1)
        controller.begin('two')
        controller.finish('two', 'New reply.')
        wait_until(lambda: len(player.artifacts) == 3)
        player.finished.emit(str(first.path))
        self.assertEqual(controller._session.next_play, 0)
        controller.close()
        controller._executor.shutdown(wait=True)
        self.assertFalse(controller._owned_streams)


class ProtocolTests(unittest.TestCase):
    def socket(self, incomplete=False):
        class Socket:
            def __init__(self): self.sent, self.step, self.closed = [], 0, False
            def send(self, raw): self.sent.append(json.loads(raw))
            def recv(self):
                self.step += 1
                if self.step == 1:
                    return json.dumps({'header': {'event': 'task-started', 'task_id': self.sent[0]['header']['task_id']}})
                if self.step == 2:
                    return b'\0\0' * 100
                if incomplete:
                    return ''
                return json.dumps({'header': {'event': 'task-finished', 'task_id': self.sent[0]['header']['task_id']}})
            def close(self): self.closed = True
            def shutdown(self): self.closed = True
        return Socket()

    def provider(self):
        return BailianCosyVoiceTTS({'tts_bailian_api_key': 'synthetic', 'tts_bailian_voice': 'synthetic', 'language': 'zh'})

    def test_pcm_before_finish_and_one_task_identity(self):
        ws = self.socket()
        chunks = []
        with patch('websocket.create_connection', return_value=ws):
            self.provider().synthesize_stream('[smile] 你好。(挥手)',
                lambda pcm: chunks.append((pcm, ws.step)), CancellationToken())
        self.assertEqual(chunks[0][1], 2)
        self.assertEqual(ws.step, 3)
        self.assertTrue(ws.closed)
        self.assertEqual(len({request['header']['task_id'] for request in ws.sent}), 1)
        self.assertEqual(ws.sent[0]['payload']['parameters']['format'], 'pcm')
        self.assertEqual(ws.sent[0]['payload']['parameters']['language_hints'], ['zh'])
        self.assertNotIn('挥手', ws.sent[1]['payload']['input']['text'])

    def test_partial_audio_then_disconnect_is_failure_not_completion(self):
        with patch('websocket.create_connection', return_value=self.socket(incomplete=True)):
            with self.assertRaisesRegex(RuntimeError, 'before task completion'):
                self.provider().synthesize_stream('Hello.', lambda _: None, CancellationToken())


if __name__ == '__main__':
    unittest.main()
