"""Bounded streaming PCM and lazy Qt playback, independent of remote synthesis."""
from __future__ import annotations

import array
from collections import deque
import math
import threading

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices, QtAudio
from runtime_events import TurnCancelled


class PCMBuffer:
    def __init__(self, token, capacity=524288):
        self.token = token
        self.capacity = max(2, capacity)
        self.chunks = deque()
        self.size = 0
        self.total = 0
        self.done = False
        self.error = ''
        self.cancelled = False
        self.condition = threading.Condition()
        token.add_cancel_callback(self.cancel)

    def write(self, data):
        view = memoryview(data)
        while view:
            with self.condition:
                while self.size >= self.capacity and not self.cancelled:
                    self.condition.wait(.1)
                    self.token.check()
                if self.cancelled:
                    raise TurnCancelled('Audio stream closed')
                if self.done:
                    raise RuntimeError('Audio arrived after stream completion')
                count = min(len(view), self.capacity - self.size)
                self.chunks.append(bytes(view[:count]))
                self.size += count
                self.total += count
                view = view[count:]

    def read(self, maximum):
        with self.condition:
            remaining = min(maximum, self.size) // 2 * 2
            result = []
            while remaining:
                chunk = self.chunks.popleft()
                count = min(remaining, len(chunk))
                result.append(chunk[:count])
                if count < len(chunk):
                    self.chunks.appendleft(chunk[count:])
                self.size -= count
                remaining -= count
            self.condition.notify_all()
            return b''.join(result)

    def finish(self, error=''):
        with self.condition:
            self.done = True
            self.error = error or ('Incomplete 16-bit audio sample' if self.total % 2 else '')
            if self.error:
                self.chunks.clear()
                self.size = 0
            self.condition.notify_all()

    def snapshot(self):
        with self.condition:
            return self.size, self.done, self.error, self.cancelled

    def cancel(self):
        with self.condition:
            self.cancelled = True
            self.chunks.clear()
            self.size = 0
            self.condition.notify_all()

    def close(self):
        self.token.remove_cancel_callback(self.cancel)
        self.cancel()


def pcm_rms(data):
    samples = array.array('h')
    samples.frombytes(data)
    return math.sqrt(sum(value * value for value in samples) / len(samples)) / 32768 if samples else 0.0


class QtPCMPlayer(QObject):
    started = Signal(str)
    amplitude_for = Signal(str, float)
    finished = Signal(str)
    failed = Signal(str, str)

    def __init__(self, parent=None, sink_factory=None):
        super().__init__(parent)
        self.sink_factory = sink_factory
        self.sink = None
        self.output = None
        self.buffer = None
        self.path = ''
        self.sample_rate = 22050
        self.sensitivity = 1.0
        self.device_name = ''
        self.pending = b''
        self.written = 0
        self.bins = deque()
        self.level = 0.0
        self.playing = False
        self.paused = False
        self._generation = 0
        self.timer = QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self._pump)

    def configure(self, sensitivity, output_device=''):
        self.sensitivity = max(.1, float(sensitivity))
        self.device_name = str(output_device)

    def play(self, path, buffer, sample_rate):
        generation = self._generation + 1
        self.stop()
        if generation != self._generation:
            return  # A stop notification already selected newer output.
        self.path, self.buffer, self.sample_rate = str(path), buffer, sample_rate
        format = QAudioFormat()
        format.setSampleRate(sample_rate)
        format.setChannelCount(1)
        format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        try:
            if self.sink_factory:
                self.sink = self.sink_factory(format)
            else:
                device = QMediaDevices.defaultAudioOutput()
                if self.device_name:
                    device = next((d for d in QMediaDevices.audioOutputs()
                                   if d.description() == self.device_name), device)
                if device.isNull() or not device.isFormatSupported(format):
                    raise RuntimeError('Output device does not support streaming PCM. Disable streaming audio to use file playback.')
                self.sink = QAudioSink(device, format, self)
            self.sink.setBufferSize(sample_rate * 2 * 150 // 1000)
            self.output = self.sink.start()
            if self.output is None:
                raise RuntimeError('Streaming audio device could not start')
            self.timer.start()
            self._pump()
        except Exception as exc:
            self._fail(str(exc))

    def _pump(self):
        if self.paused or self.buffer is None or self.sink is None or self.output is None:
            return
        generation = self._generation
        size, done, error, cancelled = self.buffer.snapshot()
        if cancelled:
            self.stop()
            return
        if error:
            self._fail(error)
            return
        if self.sink.error() not in (QtAudio.Error.NoError, QtAudio.Error.UnderrunError):
            self._fail('Audio output failed: ' + self.sink.error().name)
            return
        space = max(0, self.sink.bytesFree()) // 2 * 2
        if space:
            pcm = self.pending or self.buffer.read(min(space, 16384))
            if pcm:
                accepted = self.output.write(pcm[:space])
                if accepted < 0:
                    self._fail('Audio output rejected PCM data')
                    return
                if accepted % 2:
                    self._fail('Audio output accepted an incomplete 16-bit sample')
                    return
                self.pending = pcm[accepted:]
                if accepted:
                    # A timeline follows processed audio, not network arrival.
                    level = pcm_rms(pcm[:accepted // 2 * 2])
                    self.bins.append((self.written, self.written + accepted, level))
                    self.written += accepted
        processed = self.sink.processedUSecs() * self.sample_rate * 2 // 1_000_000
        if self.written and not self.playing and (processed > 0 or self.sink.state() == QtAudio.State.ActiveState):
            self.playing = True
            self.started.emit(self.path)
            if generation != self._generation or self.paused:
                return
        while self.bins and self.bins[0][1] <= processed:
            self.bins.popleft()
        raw = self.bins[0][2] if self.bins and self.bins[0][0] <= processed else 0.0
        self.level += (raw - self.level) * (.68 if raw > self.level else .32)
        self.amplitude_for.emit(self.path, min(1.0, self.level * self.sensitivity))
        if generation != self._generation or self.paused:
            return
        size, done, error, cancelled = self.buffer.snapshot()
        if cancelled:
            self.stop()
            return
        if error:
            self._fail(error)
            return
        if done and not size and not self.pending:
            if not self.written:
                self._fail('Synthesis returned no PCM audio')
            elif self.playing and self.sink.state() == QtAudio.State.IdleState and processed >= self.written - 2:
                path = self.path
                self.stop()
                self.finished.emit(path)

    def _fail(self, error):
        path = self.path
        self.stop()
        if path:
            self.failed.emit(path, error)

    def pause(self):
        if not self.path or self.sink is None or self.paused:
            return
        self.paused = True
        self.timer.stop()
        self.sink.suspend()
        self.level = 0.0
        self.amplitude_for.emit(self.path, 0.0)

    def resume(self):
        if not self.path or self.sink is None or not self.paused:
            return
        self.paused = False
        generation = self._generation
        self.sink.resume()
        if generation == self._generation and not self.paused:
            self.timer.start()
            self._pump()

    def stop(self):
        self._generation += 1
        path, self.path = self.path, ''
        self.timer.stop()
        self.buffer = None
        self.output = None
        if self.sink is not None:
            self.sink.reset()
            self.sink.deleteLater()
        self.sink = None
        self.pending = b''
        self.written = 0
        self.bins.clear()
        self.level = 0.0
        self.playing = False
        self.paused = False
        if path:
            self.amplitude_for.emit(path, 0.0)
