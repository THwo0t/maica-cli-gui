# -*- coding: utf-8 -*-
"""Event-driven speech synthesis, ordered playback, and audio-level tracking."""

from __future__ import annotations

import array
import concurrent.futures
import math
import sys
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtMultimedia import (
    QAudioBuffer,
    QAudioBufferOutput,
    QAudioFormat,
    QAudioOutput,
    QMediaDevices,
    QMediaPlayer,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
CLI_DIR = ROOT_DIR / 'maica cli'
if str(CLI_DIR) not in sys.path:
    sys.path.insert(0, str(CLI_DIR))

from language_runtime import conforms_to_language  # noqa: E402
from runtime_events import CancellationToken, TurnCancelled  # noqa: E402
from tts import clean_tts_text, compact_tts_error, create_tts  # noqa: E402
from pcm_audio import PCMBuffer, QtPCMPlayer
from voice_metrics import TimingSession


def available_audio_output_names() -> list[str]:
    """Return stable user-facing Qt audio output names without raising."""
    try:
        return [device.description() for device in QMediaDevices.audioOutputs() if device.description()]
    except Exception:
        return []


@dataclass(frozen=True)
class AudioArtifact:
    path: Path
    text: str
    sequence: int
    pcm: PCMBuffer | None = None
    sample_rate: int = 22050


from speech_text import SentenceSegmenter, StreamingSpeechFilter


class QtAudioPlayer(QObject):
    started = Signal(str)
    amplitude = Signal(float)
    amplitude_for = Signal(str, float)
    finished = Signal(str)
    failed = Signal(str, str)

    def __init__(
        self,
        sensitivity: float = 1.0,
        parent: QObject | None = None,
        output_device: str = '',
    ) -> None:
        super().__init__(parent)
        # Audio backends can block while probing PipeWire/PulseAudio. Delay all
        # multimedia objects until the first real playback request.
        self.player: QMediaPlayer | None = None
        self.output: QAudioOutput | None = None
        self.buffer_output: QAudioBufferOutput | None = None
        self.sensitivity = max(0.1, float(sensitivity or 1.0))
        self.output_device = str(output_device or '').strip()
        self.current_path = ''
        self._started = False
        self._smooth_level = 0.0
        self._generation = 0
        self._pcm_player = None
        self._paused = False

    def configure(self, sensitivity: float, output_device: str = '') -> None:
        self.sensitivity = max(0.1, float(sensitivity or 1.0))
        selected = str(output_device or '').strip()
        if selected != self.output_device:
            self.output_device = selected
            self.stop()
            self._release_backend()
        if self._pcm_player is not None:
            self._pcm_player.configure(self.sensitivity, selected)

    def play_stream(self, artifact):
        self.stop()
        if self._pcm_player is None:
            self._pcm_player = QtPCMPlayer(self)
            self._pcm_player.started.connect(self.started.emit)
            self._pcm_player.amplitude_for.connect(self._on_pcm_amplitude)
            self._pcm_player.finished.connect(self._on_pcm_finished)
            self._pcm_player.failed.connect(self._on_pcm_failed)
        self.current_path = str(artifact.path)
        self._pcm_player.configure(self.sensitivity, self.output_device)
        self._pcm_player.play(self.current_path, artifact.pcm, artifact.sample_rate)

    def _on_pcm_amplitude(self, path, value):
        if path == self.current_path:
            self.amplitude.emit(value)
            self.amplitude_for.emit(path, value)

    def _on_pcm_finished(self, path):
        if path == self.current_path:
            self.current_path = ''
            self.finished.emit(path)

    def _on_pcm_failed(self, path, error):
        if path == self.current_path:
            self.current_path = ''
            self.failed.emit(path, compact_tts_error(error))

    def play(self, path: str | Path) -> None:
        self.stop(emit_finished=False)
        self._release_backend()
        self._ensure_player()
        if self.player is None:
            self.failed.emit(str(path), 'Qt audio player could not be initialized')
            return
        self.current_path = str(Path(path).resolve())
        self._started = False
        self._smooth_level = 0.0
        self.player.setSource(QUrl.fromLocalFile(self.current_path))
        self.player.play()

    def stop(self, emit_finished: bool = False) -> None:
        path = self.current_path
        self._generation += 1
        self.current_path = ''
        self._paused = False
        if self._pcm_player is not None:
            self._pcm_player.stop()
        if self.player is not None:
            self.player.stop()
        self._release_backend()
        self._started = False
        self._smooth_level = 0.0
        self.amplitude.emit(0.0)
        self.amplitude_for.emit(path, 0.0)
        if emit_finished and path:
            self.finished.emit(path)

    def pause(self) -> None:
        if not self.current_path or self._paused:
            return
        self._paused = True
        if self._pcm_player is not None and self._pcm_player.path == self.current_path:
            self._pcm_player.pause()
        elif self.player is not None:
            self.player.pause()
        self._smooth_level = 0.0
        self.amplitude.emit(0.0)
        self.amplitude_for.emit(self.current_path, 0.0)

    def resume(self) -> None:
        if not self.current_path or not self._paused:
            return
        self._paused = False
        if self._pcm_player is not None and self._pcm_player.path == self.current_path:
            self._pcm_player.resume()
        elif self.player is not None:
            self.player.play()

    def close(self) -> None:
        self.stop()
        self._release_backend()

    def _release_backend(self) -> None:
        if self.player is not None:
            self.player.setSource(QUrl())
            self.player.deleteLater()
        if self.output is not None:
            self.output.deleteLater()
        if self.buffer_output is not None:
            self.buffer_output.deleteLater()
        self.player = None
        self.output = None
        self.buffer_output = None

    def _ensure_player(self) -> None:
        if self.player is not None:
            return
        self.player = QMediaPlayer(self)
        device = self._selected_device()
        self.output = QAudioOutput(device, self) if device is not None else QAudioOutput(self)
        self.buffer_output = QAudioBufferOutput(self)
        self.player.setAudioOutput(self.output)
        self.player.setAudioBufferOutput(self.buffer_output)
        generation = self._generation
        def guarded(callback):
            def receive(*args):
                if generation == self._generation:
                    callback(*args)
            return receive
        self.player.playbackStateChanged.connect(guarded(self._on_playback_state))
        self.player.mediaStatusChanged.connect(guarded(self._on_media_status))
        self.player.errorOccurred.connect(guarded(self._on_error))
        self.buffer_output.audioBufferReceived.connect(guarded(self._on_buffer))

    def _selected_device(self) -> Any | None:
        if not self.output_device:
            return None
        try:
            for device in QMediaDevices.audioOutputs():
                if device.description() == self.output_device:
                    return device
        except Exception:
            return None
        return None

    def _on_playback_state(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState and self.current_path and not self._started and not self._paused:
            self._started = True
            self.started.emit(self.current_path)

    def _on_media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status != QMediaPlayer.MediaStatus.EndOfMedia or not self.current_path:
            return
        path = self.current_path
        self.current_path = ''
        self._started = False
        self._smooth_level = 0.0
        self.amplitude.emit(0.0)
        self.finished.emit(path)

    def _on_error(self, _error: QMediaPlayer.Error, text: str) -> None:
        if not self.current_path:
            return
        path = self.current_path
        self.current_path = ''
        self._started = False
        self.amplitude.emit(0.0)
        self.failed.emit(path, compact_tts_error(text or 'Qt audio playback failed'))

    def _on_buffer(self, buffer: QAudioBuffer) -> None:
        if not self.current_path or self._paused:
            return
        level = self.buffer_rms(buffer)
        # Fast attack and gentler release keep the mouth responsive but stable.
        alpha = 0.68 if level > self._smooth_level else 0.32
        self._smooth_level += (level - self._smooth_level) * alpha
        self.amplitude.emit(max(0.0, min(1.0, self._smooth_level * self.sensitivity)))
        self.amplitude_for.emit(self.current_path, max(0.0, min(1.0, self._smooth_level * self.sensitivity)))

    @staticmethod
    def buffer_rms(buffer: QAudioBuffer) -> float:
        try:
            raw = bytes(buffer.data())
            sample_format = buffer.format().sampleFormat()
        except Exception:
            return 0.0
        if not raw:
            return 0.0
        try:
            if sample_format == QAudioFormat.SampleFormat.UInt8:
                values = ((value - 128) / 128.0 for value in raw[:8192])
            elif sample_format == QAudioFormat.SampleFormat.Int16:
                samples = array.array('h')
                samples.frombytes(raw[:8192 - (len(raw[:8192]) % 2)])
                values = (value / 32768.0 for value in samples)
            elif sample_format == QAudioFormat.SampleFormat.Int32:
                samples = array.array('i')
                samples.frombytes(raw[:8192 - (len(raw[:8192]) % 4)])
                values = (value / 2147483648.0 for value in samples)
            elif sample_format == QAudioFormat.SampleFormat.Float:
                samples = array.array('f')
                samples.frombytes(raw[:8192 - (len(raw[:8192]) % 4)])
                values = (float(value) for value in samples)
            else:
                return 0.0
            total = 0.0
            count = 0
            for value in values:
                if not math.isfinite(value):
                    continue
                total += value * value
                count += 1
            return math.sqrt(total / count) if count else 0.0
        except Exception:
            return 0.0


@dataclass
class SpeechSession:
    turn_id: str
    generation: int
    token: CancellationToken
    segmenter: SentenceSegmenter = field(default_factory=SentenceSegmenter)
    raw_text: str = ''
    queued_text: list[str] = field(default_factory=list)
    ready: dict[int, AudioArtifact] = field(default_factory=dict)
    failed: dict[int, str] = field(default_factory=dict)
    next_sequence: int = 0
    next_play: int = 0
    pending: int = 0
    input_finished: bool = False
    playing: bool = False
    paused: bool = False
    synthesis_allowed: bool = True
    synthesis_condition: threading.Condition = field(default_factory=threading.Condition)
    blocked: bool = False
    filter: StreamingSpeechFilter = field(default_factory=StreamingSpeechFilter)
    config: dict = field(default_factory=dict)
    active: AudioArtifact | None = None
    stream_sequences: set[int] = field(default_factory=set)
    timings: TimingSession = field(default_factory=lambda: TimingSession('speech'))


@dataclass
class DeferredSpeech:
    turn_id: str
    raw_text: str = ''
    final_text: str = ''
    input_finished: bool = False
    config: dict = field(default_factory=dict)


class SpeechController(QObject):
    metrics_ready = Signal(dict)
    event = Signal(dict)
    _synthesis_done = Signal(int, int, str, str, str)
    _pcm_ready = Signal(int, object)
    _pcm_done = Signal(int, int, str, str)

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        parent: QObject | None = None,
        provider_factory: Callable[[dict[str, Any]], Any] = create_tts,
        player: Any | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = dict(config or {})
        self._provider_factory = provider_factory
        self.player = player or QtAudioPlayer(
            float(self.config.get('lip_sync_sensitivity', 1.0)),
            self,
            str(self.config.get('audio_output_device') or ''),
        )
        self.player.started.connect(self._on_audio_started)
        if hasattr(self.player, 'amplitude_for'):
            self.player.amplitude_for.connect(self._on_audio_amplitude_for)
        else:
            self.player.amplitude.connect(self._on_audio_amplitude)
        self.player.finished.connect(self._on_audio_finished)
        self.player.failed.connect(self._on_audio_failed)
        self._synthesis_done.connect(self._on_synthesis_done, Qt.ConnectionType.QueuedConnection)
        self._pcm_ready.connect(self._on_pcm_ready, Qt.ConnectionType.QueuedConnection)
        self._pcm_done.connect(self._on_pcm_done, Qt.ConnectionType.QueuedConnection)
        self._max_workers = self._configured_workers(self.config)
        self._executor = self._new_executor(self._max_workers)
        self._generation = 0
        self._session: SpeechSession | None = None
        self._deferred: dict[str, DeferredSpeech] = {}
        self._lock = threading.Lock()
        self._owned_paths: set[str] = set()
        self._owned_streams: dict[str, PCMBuffer] = {}
        self._closed = False

    @property
    def active_turn_id(self) -> str:
        return self._session.turn_id if self._session else ''

    @property
    def paused(self) -> bool:
        return bool(self._session and self._session.paused)

    def pause(self, turn_id: str) -> bool:
        session = self._current(turn_id)
        if session is None or not session.turn_id.startswith('reading-') or session.paused:
            return False
        with session.synthesis_condition:
            session.paused = True
            session.synthesis_allowed = False
        try:
            if session.playing:
                self.player.pause()
        except Exception:
            if self._session is session:
                self.cancel('Audio could not pause')
            return False
        if self._session is not session or not session.paused:
            return False
        self._emit('audio.amplitude', {'turn_id': session.turn_id, 'value': 0.0})
        if self._session is not session or not session.paused:
            return False
        self._emit('speech.paused', {'turn_id': session.turn_id})
        return True

    def resume(self, turn_id: str) -> bool:
        session = self._current(turn_id)
        if session is None or not session.turn_id.startswith('reading-') or not session.paused:
            return False
        session.paused = False
        self._emit('speech.resumed', {'turn_id': session.turn_id, 'playing': session.playing})
        if self._session is not session or session.paused:
            return False
        with session.synthesis_condition:
            if self._session is not session or session.paused:
                return False
            session.synthesis_allowed = True
            session.synthesis_condition.notify_all()
        try:
            if session.playing:
                self.player.resume()
            else:
                self._play_next(session)
            self._maybe_finish(session)
        except Exception:
            if self._session is session:
                self.cancel('Audio could not continue')
            return False
        return True

    def configure(self, config: dict[str, Any]) -> None:
        next_workers = self._configured_workers(config)
        previous_device = str(self.config.get('audio_output_device') or '')
        next_device = str(config.get('audio_output_device') or '')
        if next_workers != self._max_workers:
            self.cancel('speech concurrency changed', quiet=True)
            previous = self._executor
            self._max_workers = next_workers
            self._executor = self._new_executor(next_workers)
            previous.shutdown(wait=False, cancel_futures=True)
        elif previous_device != next_device:
            self.cancel('audio output changed', quiet=True)
        self.config = dict(config)
        sensitivity = float(self.config.get('lip_sync_sensitivity', 1.0))
        try:
            self.player.configure(sensitivity, next_device)
        except TypeError:
            # Compatibility with existing third-party and deterministic fake players.
            self.player.configure(sensitivity)

    def begin(self, turn_id: str) -> None:
        if self._closed:
            return
        turn_id = str(turn_id)
        behavior = str(self.config.get('speech_queue_behavior') or 'replace').strip().lower()
        session = self._session
        reading_takeover = bool(session and session.paused and session.turn_id.startswith('reading-')
                                and session.turn_id != turn_id)
        if session is not None and behavior == 'queue' and not reading_takeover:
            self._deferred.setdefault(turn_id, DeferredSpeech(turn_id, config=dict(self.config)))
            return
        generation = self._generation
        self.cancel('replaced by a new turn', quiet=True)
        if self._closed or self._generation != generation:
            return
        self._begin_now(turn_id)

    def _begin_now(self, turn_id: str, config=None) -> None:
        if self._closed:
            return
        self._generation += 1
        session = SpeechSession(str(turn_id), self._generation, CancellationToken(), config=dict(self.config if config is None else config))
        def wake_synthesis():
            with session.synthesis_condition:
                session.synthesis_condition.notify_all()
        session.token.add_cancel_callback(wake_synthesis)
        with self._lock:
            self._session = session
        self._emit('speech.started', {'turn_id': session.turn_id})

    def append_text(self, turn_id: str, text: str) -> None:
        session = self._current(turn_id)
        if session is None:
            deferred = self._deferred.get(str(turn_id))
            if deferred is not None:
                deferred.raw_text += str(text or '')
            return
        if not session.config.get('speech_streaming_enabled', True):
            return
        session.raw_text += str(text or '')
        filtered = session.filter.feed(text)
        if session.filter.blocked:
            session.blocked = True
        if session.blocked:
            return
        for segment in session.segmenter.feed(filtered):
            self._queue_if_safe(session, segment)

    def finish(self, turn_id: str, final_text: str) -> None:
        if self._closed:
            return
        session = self._current(turn_id)
        if session is None:
            deferred = self._deferred.get(str(turn_id))
            if deferred is not None:
                deferred.final_text = str(final_text or '')
                deferred.input_finished = True
                return
            self.begin(turn_id)
            session = self._current(turn_id)
        if session is None:
            return
        clean_final = clean_tts_text(final_text)
        clean_stream = clean_tts_text(session.raw_text)
        if session.blocked or (clean_stream and self._normalise(clean_stream) != self._normalise(clean_final)):
            self._restart_with_final(session, clean_final)
            return
        for segment in session.segmenter.feed('', final=True):
            self._queue_if_safe(session, segment)
        queued = self._normalise(' '.join(session.queued_text))
        if not queued and clean_final:
            for segment in SentenceSegmenter().feed(clean_final, final=True):
                self._queue_if_safe(session, segment)
        session.input_finished = True
        self._maybe_finish(session)

    def cancel(self, reason: str = 'cancelled', quiet: bool = False) -> None:
        self._deferred.clear()
        with self._lock:
            session = self._session
            self._session = None
        if session is None:
            self.player.stop()
            return
        session.token.cancel(reason)
        self.player.stop()
        self._delete_artifacts(session)
        summary = session.timings.finish('cancelled')
        if not quiet:
            self._emit('speech.cancelled', {'turn_id': session.turn_id, 'reason': reason})
        if summary is not None:
            self.metrics_ready.emit(summary)

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self.cancel('shutdown', quiet=True)
        self._executor.shutdown(wait=False, cancel_futures=True)
        close = getattr(self.player, 'close', None)
        if callable(close):
            close()
        with self._lock:
            paths = list(self._owned_paths) + list(self._owned_streams)
        for path in paths:
            self._release_path(path)

    def _restart_with_final(self, session: SpeechSession, final_text: str) -> None:
        turn_id = session.turn_id
        deferred = dict(self._deferred)
        config = session.config
        generation = self._generation
        self.cancel('final dialogue replaced the streamed draft', quiet=True)
        if self._closed or self._generation != generation:
            return
        self._begin_now(turn_id, config)
        replacement = self._current(turn_id)
        if replacement is None or replacement.generation != generation + 1:
            return
        self._deferred = deferred
        for segment in SentenceSegmenter().feed(final_text, final=True):
            self._queue_if_safe(replacement, segment)
        replacement.input_finished = True
        self._maybe_finish(replacement)

    def _queue_if_safe(self, session: SpeechSession, segment: str) -> None:
        if self._session is not session or session.token.cancelled:
            return
        clean = clean_tts_text(segment)
        if not clean:
            return
        language = str(session.config.get('language') or 'en')
        if not conforms_to_language(clean, language):
            session.blocked = True
            return
        sequence = session.next_sequence
        session.timings.mark('input_ready')
        session.next_sequence += 1
        session.pending += 1
        session.queued_text.append(clean)
        generation = session.generation
        token = session.token
        config = dict(session.config)

        def synthesize() -> None:
            path = ''
            error = ''
            try:
                # Admission gate: paused queued work has not reached the provider.
                # In-flight requests keep their existing cancellation contract.
                with session.synthesis_condition:
                    session.synthesis_condition.wait_for(lambda: session.synthesis_allowed or token.cancelled)
                    token.check()
                provider = self._provider_factory(config)
                if (config.get('speech_pcm_streaming_enabled', True)
                        and hasattr(provider, 'synthesize_stream') and hasattr(self.player, 'play_stream')):
                    self._produce_pcm(provider, config, generation, sequence, clean, token)
                    return
                path = str(provider.synthesize_file(clean, token))
                with self._lock:
                    self._owned_paths.add(path)
                    discard = self._closed or token.cancelled
                if discard:
                    self._release_path(path)
                    return
            except TurnCancelled:
                error = 'cancelled'
            except Exception as exc:
                error = compact_tts_error(
                    str(exc),
                    config.get('tts_bailian_api_key', ''),
                    config.get('stt_bailian_api_key', ''),
                )
            try:
                self._synthesis_done.emit(generation, sequence, clean, path, error)
            except RuntimeError:
                self._release_path(path)

        self._executor.submit(synthesize)

    def _produce_pcm(self, provider, config, generation, sequence, text, token):
        buffer = PCMBuffer(token)
        path = 'maica-pcm-' + uuid.uuid4().hex
        artifact = AudioArtifact(Path(path), text, sequence, buffer,
                                 int(config.get('tts_bailian_sample_rate', 22050)))
        published = False
        error = ''
        with self._lock:
            self._owned_streams[path] = buffer

        def receive(data):
            nonlocal published
            token.check()
            buffer.write(data)
            if data and not published:
                token.check()
                published = True
                self._pcm_ready.emit(generation, artifact)

        try:
            token.check()
            provider.synthesize_stream(text, receive, token)
            token.check()
        except TurnCancelled:
            error = 'cancelled'
        except Exception as exc:
            error = compact_tts_error(str(exc), config.get('tts_bailian_api_key'),
                                      config.get('stt_bailian_api_key'))
        buffer.finish(error)
        if self._closed or token.cancelled:
            self._release_path(path)
            return
        try:
            self._pcm_done.emit(generation, sequence, path, error)
        except RuntimeError:
            self._release_path(path)

    def _on_pcm_ready(self, generation, artifact):
        session = self._session
        if session is None or generation != session.generation:
            self._release_path(str(artifact.path))
            return
        session.stream_sequences.add(artifact.sequence)
        session.ready[artifact.sequence] = artifact
        self._emit('speech.segment_ready', {'turn_id': session.turn_id,
                                            'sequence': artifact.sequence, 'text': artifact.text})
        self._play_next(session)

    def _on_pcm_done(self, generation, sequence, path, error):
        session = self._session
        if session is None or generation != session.generation:
            self._release_path(path)
            return
        session.pending = max(0, session.pending - 1)
        if sequence not in session.stream_sequences:
            self._release_path(path)
            session.failed[sequence] = error or 'TTS returned no PCM audio'
        self._play_next(session)
        self._maybe_finish(session)

    def _on_synthesis_done(self, generation: int, sequence: int, text: str, path: str, error: str) -> None:
        session = self._session
        if session is None or generation != session.generation:
            if path:
                self._release_path(path)
            return
        session.pending = max(0, session.pending - 1)
        if error:
            self._release_path(path)
            session.failed[sequence] = error
        elif path:
            artifact = AudioArtifact(Path(path), text, sequence)
            session.ready[sequence] = artifact
            self._emit('speech.segment_ready', {'turn_id': session.turn_id, 'sequence': sequence, 'text': text})
        else:
            session.failed[sequence] = 'TTS returned no audio artifact'
        self._play_next(session)
        self._maybe_finish(session)

    def _play_next(self, session: SpeechSession) -> None:
        if self._session is not session or session.token.cancelled or session.playing or session.paused:
            return
        while session.next_play in session.failed:
            error = session.failed.pop(session.next_play)
            session.next_play += 1
            if error != 'cancelled':
                self._emit('speech.failed', {'turn_id': session.turn_id, 'error': error})
                if self._session is not session or session.paused:
                    return
        artifact = session.ready.pop(session.next_play, None)
        if artifact is None:
            return
        session.playing = True
        session.active = artifact
        try:
            if artifact.pcm is not None:
                self.player.play_stream(artifact)
            else:
                self.player.play(artifact.path)
        except Exception:
            self._on_audio_failed(str(artifact.path), 'Audio playback could not start')

    def _on_audio_started(self, path: str) -> None:
        session = self._session
        if self._matches_audio(session, path) and not session.paused:
            self._emit('audio.started', {'turn_id': session.turn_id, 'path': Path(path).name})

    def _on_audio_amplitude_for(self, path: str, value: float) -> None:
        if self._matches_audio(self._session, path):
            self._on_audio_amplitude(value)

    def _on_audio_amplitude(self, value: float) -> None:
        session = self._session
        if session is not None and session.playing and (not session.paused or value == 0):
            self._emit('audio.amplitude', {'turn_id': session.turn_id, 'value': float(value)})

    def _on_audio_finished(self, path: str) -> None:
        session = self._session
        if not self._matches_audio(session, path):
            return
        self._release_path(path)
        session.active = None
        session.playing = False
        session.next_play += 1
        self._emit('audio.finished', {'turn_id': session.turn_id})
        self._play_next(session)
        self._maybe_finish(session)

    def _on_audio_failed(self, path: str, error: str) -> None:
        session = self._session
        if not self._matches_audio(session, path):
            return
        if session.paused:
            self.cancel('Paused reading audio failed', quiet=True)
            self._emit('speech.failed', {'turn_id': session.turn_id, 'error': error})
            return
        self._release_path(path)
        session.active = None
        session.playing = False
        session.next_play += 1
        self._emit('speech.failed', {'turn_id': session.turn_id, 'error': error})
        self._play_next(session)
        self._maybe_finish(session)

    def _maybe_finish(self, session: SpeechSession) -> None:
        if self._session is not session or not session.input_finished or session.paused:
            return
        if session.pending or session.playing or session.ready:
            return
        while session.next_play in session.failed:
            error = session.failed.pop(session.next_play)
            session.next_play += 1
            if error != 'cancelled':
                self._emit('speech.failed', {'turn_id': session.turn_id, 'error': error})
                if self._session is not session or session.paused:
                    return
        if session.next_play < session.next_sequence:
            return
        summary = session.timings.finish('finished')
        # Direct Qt observers may start the next session before emit returns.
        with self._lock:
            if self._session is session:
                self._session = None
        self._emit('speech.finished', {'turn_id': session.turn_id})
        if summary is not None:
            self.metrics_ready.emit(summary)
        self._promote_deferred()

    def _promote_deferred(self) -> None:
        if self._session is not None or not self._deferred:
            return
        first_turn_id = next(iter(self._deferred))
        deferred = self._deferred.pop(first_turn_id)
        self._begin_now(deferred.turn_id, deferred.config)
        if deferred.input_finished:
            self.finish(deferred.turn_id, deferred.final_text)
        elif deferred.raw_text:
            self.append_text(deferred.turn_id, deferred.raw_text)

    def _current(self, turn_id: str) -> SpeechSession | None:
        session = self._session
        return session if session is not None and session.turn_id == str(turn_id) else None

    def _delete_artifacts(self, session: SpeechSession) -> None:
        if session.active is not None:
            self._release_path(str(session.active.path))
            session.active = None
        for artifact in session.ready.values():
            self._release_path(str(artifact.path))
        session.ready.clear()

    def _release_path(self, path: str) -> None:
        with self._lock:
            buffer = self._owned_streams.pop(path, None)
        if buffer is not None:
            buffer.close()
            return
        with self._lock:
            if path not in self._owned_paths:
                return
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            return
        with self._lock:
            self._owned_paths.discard(path)

    @staticmethod
    def _matches_audio(session, path):
        return bool(session and session.active and str(session.active.path) == str(path))

    def _emit(self, kind: str, payload: dict[str, Any]) -> None:
        session = self._session
        if session is not None and payload.get('turn_id') == session.turn_id:
            phase = {'speech.segment_ready': 'segment_ready', 'audio.started': 'audio_started'}.get(kind)
            if phase:
                session.timings.mark(phase)
            if kind == 'speech.failed':
                session.timings.failed = True
        self.event.emit({'kind': kind, 'payload': dict(payload)})

    @staticmethod
    def _configured_workers(config: dict[str, Any]) -> int:
        return max(1, min(2, int(config.get('speech_max_concurrency', 2) or 2)))

    @staticmethod
    def _new_executor(max_workers: int) -> concurrent.futures.ThreadPoolExecutor:
        return concurrent.futures.ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix='maica-tts',
        )

    @staticmethod
    def _normalise(text: str) -> str:
        return ''.join(str(text or '').split())
