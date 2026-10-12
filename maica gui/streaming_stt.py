"""Duplex Paraformer recognition with live microphone input and owned sessions."""
from __future__ import annotations

import array
from contextlib import contextmanager, nullcontext
import json
import math
import queue
import threading
import time
import uuid

from runtime_events import CancellationToken, TurnCancelled
from stt import compact_stt_error


_CAPTURE_OWNER = threading.Lock()


def pcm_level(pcm: bytes) -> float:
    samples = array.array('h')
    samples.frombytes(pcm[:len(pcm) - len(pcm) % 2])
    if not samples:
        return 0.0
    return min(1.0, math.sqrt(sum(value * value for value in samples) / len(samples)) / 32768)


class RecognitionTranscript:
    """Replace interim hypotheses; don't append them as repeated sentences."""

    def __init__(self, language='en'):
        self.separator = '' if language.startswith('zh') else ' '
        self.completed: dict[str, str] = {}
        self.partial = ''

    def update(self, sentence: dict) -> str:
        text = str(sentence.get('text') or '').strip()
        key = str(sentence.get('begin_time', sentence.get('sentence_id', len(self.completed))))
        if sentence.get('sentence_end'):
            if text:
                self.completed[key] = text
            self.partial = ''
        elif key not in self.completed:
            self.partial = text
        return self.text

    @property
    def text(self):
        return self.separator.join(filter(None, [*self.completed.values(), self.partial]))


@contextmanager
def microphone_chunks(config, stop, token):
    token.check()
    if stop.is_set():
        yield iter(())
        return
    # Retry must wait for the previous worker to close its input, not share it.
    while not _CAPTURE_OWNER.acquire(timeout=.05):
        token.check()
        if stop.is_set():
            yield iter(())
            return
    try:
        token.check()
        if stop.is_set():
            yield iter(())
            return
        import sounddevice as sd
        packets = queue.Queue(maxsize=10)  # At most one second of 16 kHz PCM.
        overrun = threading.Event()
        ended = threading.Event()

        def capture(data, _frames, _time, status):
            if stop.is_set() or token.cancelled:
                return
            if status.input_overflow:
                overrun.set()
                return
            try:
                packets.put_nowait(bytes(data))
            except queue.Full:
                overrun.set()

        deadline = time.monotonic() + max(2, min(60, int(config.get('stt_timeout', 15))))

        def chunks():
            while not stop.is_set() and time.monotonic() < deadline:
                token.check()
                if overrun.is_set():
                    raise RuntimeError('Microphone overrun; try another input device')
                if ended.is_set():
                    raise RuntimeError('Microphone input ended before recording finished')
                try:
                    data = packets.get(timeout=.05)
                except queue.Empty:
                    continue
                token.check()
                if stop.is_set():
                    return
                yield data

        with sd.RawInputStream(samplerate=16000, blocksize=1600, channels=1,
                               dtype='int16', device=config.get('audio_input_device') or None,
                               callback=capture, finished_callback=ended.set):
            yield chunks()
            if overrun.is_set() and not token.cancelled:
                raise RuntimeError('Microphone overrun; try another input device')
            if ended.is_set() and not token.cancelled:
                raise RuntimeError('Microphone input ended before recording finished')
    finally:
        _CAPTURE_OWNER.release()


class ParaformerStream:
    def __init__(self, provider, socket_factory=None, capture_factory=microphone_chunks):
        self.provider = provider
        self.config = dict(provider.config)
        self.socket_factory = socket_factory
        self.capture_factory = capture_factory

    def listen(self, on_update=None, stop_event=None, cancel_token=None):
        token = cancel_token or CancellationToken()
        stop = stop_event or threading.Event()
        if token.cancelled or stop.is_set():
            return {'ok': False, 'text': '', 'cancelled': True, 'error': ''}
        update = on_update or (lambda _event: None)
        api_key = self.provider._api_key()
        if not api_key:
            return {'ok': False, 'text': '', 'error': 'Set stt_bailian_api_key or the Bailian TTS key in Settings.'}
        ws = None
        receiver = None
        done = threading.Event()
        aborted = threading.Event()
        lock = threading.Lock()
        result = {'error': '', 'finished': False}
        transcript = RecognitionTranscript(str(self.config.get('stt_language') or self.config.get('language') or 'en'))
        started_at = time.monotonic()
        first_text_ms = None
        timeout = max(2, float(self.config.get('stt_bailian_timeout', 15)))
        task_id = str(uuid.uuid4())

        def receive():
            nonlocal first_text_ms
            try:
                while not token.cancelled and not aborted.is_set():
                    try:
                        frame = ws.recv()
                    except TimeoutError:
                        continue
                    except Exception as exc:
                        if type(exc).__name__ == 'WebSocketTimeoutException':
                            continue
                        raise
                    if not frame:
                        raise RuntimeError('Recognition connection ended before task completion')
                    if isinstance(frame, bytes):
                        continue
                    message = json.loads(frame)
                    header = message.get('header') or {}
                    if header.get('task_id') not in (None, '', task_id):
                        continue
                    name = header.get('event')
                    if name == 'task-failed':
                        raise RuntimeError(self.provider._frame_error(frame))
                    if name == 'task-finished':
                        result['finished'] = True
                        return
                    if name == 'result-generated':
                        sentence = (message.get('payload', {}).get('output') or {}).get('sentence')
                        if isinstance(sentence, dict):
                            with lock:
                                text = transcript.update(sentence)
                            if text and first_text_ms is None:
                                first_text_ms = round((time.monotonic() - started_at) * 1000)
                            update({'kind': 'transcript', 'text': text,
                                    'final': bool(sentence.get('sentence_end'))})
            except Exception as exc:
                if not token.cancelled and not aborted.is_set():
                    result['error'] = compact_stt_error(str(exc), self.config)
            finally:
                done.set()
                stop.set()

        def close_socket():
            if ws is not None:
                # Cancellation may originate on the Qt thread; don't wait for
                # the peer's close handshake there.
                ws.shutdown()

        token.add_cancel_callback(close_socket)
        try:
            token.check()
            if self.socket_factory is None:
                import websocket
                factory = websocket.create_connection
            else:
                factory = self.socket_factory
            update({'kind': 'connecting'})
            endpoint = str(self.config.get('stt_bailian_endpoint') or
                           self.config.get('tts_bailian_endpoint') or
                           'wss://dashscope.aliyuncs.com/api-ws/v1/inference')
            ws = factory(endpoint, header=[f'Authorization: Bearer {api_key}', 'User-Agent: maica-gui'],
                         timeout=timeout)
            token.check()
            model = str(self.config.get('stt_bailian_model') or 'paraformer-realtime-v2')
            ws.send(json.dumps(self.provider._run_task_payload(task_id, model), ensure_ascii=False))
            if not self.provider._wait_for(ws, 'task-started', timeout):
                raise RuntimeError('Recognition task did not start')
            token.check()
            ws.settimeout(.5)
            receiver = threading.Thread(target=receive, name='maica-asr-receive', daemon=True)
            receiver.start()
            maximum = max(2, min(60, int(self.config.get('stt_timeout', 15))))
            recording_at = time.monotonic()
            silence = max(.2, float(self.config.get('stt_silence_ms', 1000)) / 1000)
            threshold = float(self.config.get('stt_energy_threshold', .012))
            last_voice = None
            voiced_seconds = 0.0
            # A quick release during the handshake must not subsequently open input.
            with (self.capture_factory(self.config, stop, token) if not stop.is_set()
                  else nullcontext(iter(()))) as chunks:
                update({'kind': 'listening'})
                for pcm in chunks:
                    token.check()
                    if stop.is_set() or done.is_set():
                        break
                    now = time.monotonic()
                    if now - recording_at >= maximum:
                        break
                    level = pcm_level(pcm)
                    update({'kind': 'level', 'value': level})
                    ws.send_binary(pcm)
                    if level >= threshold:
                        last_voice = now
                        voiced_seconds += len(pcm) / 32000
                    elif (self.config.get('stt_auto_finish', True) and last_voice is not None
                          and voiced_seconds >= .25 and now - last_voice >= silence):
                        break
            token.check()
            if not done.is_set():
                update({'kind': 'finalizing'})
                ws.send(json.dumps(self.provider._finish_task_payload(task_id)))
            deadline = time.monotonic() + timeout
            while not done.wait(.05):
                token.check()
                if time.monotonic() >= deadline:
                    raise RuntimeError('Recognition completion timed out')
            token.check()
            if result['error']:
                raise RuntimeError(result['error'])
            if not result['finished']:
                raise RuntimeError('Recognition returned an incomplete result')
            with lock:
                text = transcript.text.strip()
            return {'ok': bool(text), 'text': text, 'error': '' if text else 'No speech recognized.',
                    'first_transcript_ms': first_text_ms,
                    'duration_ms': round((time.monotonic() - started_at) * 1000)}
        except TurnCancelled:
            return {'ok': False, 'text': '', 'error': '', 'cancelled': True}
        except Exception as exc:
            if token.cancelled:
                return {'ok': False, 'text': '', 'error': '', 'cancelled': True}
            return {'ok': False, 'text': '', 'error': compact_stt_error(str(exc), self.config)}
        finally:
            aborted.set()
            token.remove_cancel_callback(close_socket)
            try:
                close_socket()
            except Exception:
                pass
            if receiver is not None:
                receiver.join(timeout=1)
