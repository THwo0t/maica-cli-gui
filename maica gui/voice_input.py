"""Qt ownership for a microphone session; worker results never write widgets."""
from dataclasses import dataclass, field
import threading

from PySide6.QtCore import QObject, Qt, Signal
from runtime_events import CancellationToken
from stt import compact_stt_error, create_stt
from voice_metrics import TimingSession


def available_microphones():
    """Explicit device discovery, without starting capture or network activity."""
    try:
        import sounddevice
        names = list(dict.fromkeys(device['name'] for device in sounddevice.query_devices()
                                   if device['max_input_channels'] > 0))
        return names, '' if names else 'No microphone input devices were reported.'
    except Exception as exc:
        return [], compact_stt_error(str(exc))


@dataclass
class InputSession:
    generation: int
    phase: str = 'connecting'
    transcript: str = ''
    token: CancellationToken = field(default_factory=CancellationToken)
    stop: threading.Event = field(default_factory=threading.Event)
    timings: TimingSession = field(default_factory=lambda: TimingSession('recognition'))
    recipient: str = ''


class VoiceInputController(QObject):
    event = Signal(dict)
    finished = Signal(dict)
    routed_finished = Signal(str, int, dict)
    metrics_ready = Signal(dict)
    _update = Signal(int, dict)
    _done = Signal(int, dict)

    def __init__(self, config=None, parent=None, provider_factory=create_stt):
        super().__init__(parent)
        self.config = dict(config or {})
        self.provider_factory = provider_factory
        self.session = None
        self.generation = 0
        self.closed = False
        self._update.connect(self._receive, Qt.ConnectionType.QueuedConnection)
        self._done.connect(self._complete, Qt.ConnectionType.QueuedConnection)

    @property
    def busy(self):
        return self.session is not None

    @property
    def phase(self):
        return self.session.phase if self.session else 'idle'

    @property
    def transcript(self):
        return self.session.transcript if self.session else ''

    def configure(self, config):
        if dict(config) != self.config:
            self.cancel()
            self.config = dict(config)

    def start(self, *, auto_finish=None, recipient=''):
        if self.closed or self.busy:
            return False
        self.generation += 1
        session = InputSession(self.generation, recipient=recipient)
        self.session = session
        snapshot = dict(self.config)
        if auto_finish is not None:
            snapshot['stt_auto_finish'] = bool(auto_finish)
        self.event.emit({'kind': 'connecting'})

        def run():
            def publish(event):
                if not self.closed and not session.token.cancelled:
                    self._update.emit(session.generation, event)

            try:
                if session.stop.is_set() or session.token.cancelled:
                    result = {'ok': True, 'text': ''}
                else:
                    provider = self.provider_factory(snapshot)
                    if hasattr(provider, 'listen_stream'):
                        result = provider.listen_stream(
                            publish, session.stop, session.token)
                    else:
                        publish({'kind': 'listening'})
                        result = provider.listen()
            except Exception as exc:
                result = {'ok': False, 'text': '', 'error': compact_stt_error(str(exc), snapshot)}
            if result.get('error'):
                result = dict(result, error=compact_stt_error(result['error'], snapshot))
            if not self.closed:
                self._done.emit(session.generation, result)
        threading.Thread(target=run, name='maica-voice-input', daemon=True).start()
        return True

    def finish(self):
        if self.session is not None and self.session.phase != 'finalizing':
            self.session.phase = 'finalizing'
            self.session.timings.mark('finalizing')
            self.session.stop.set()
            self.event.emit({'kind': 'finalizing'})

    def cancel(self):
        session, self.session = self.session, None
        self.generation += 1
        if session:
            self.metrics_ready.emit(session.timings.finish('cancelled'))
            session.stop.set()
            session.token.cancel('microphone session cancelled')
            self.event.emit({'kind': 'cancelled'})

    def close(self):
        self.closed = True
        self.cancel()

    def _receive(self, generation, event):
        if self.session and generation == self.session.generation and not self.closed:
            kind = event.get('kind')
            if kind in {'connecting', 'listening'}:
                if self.session.phase == 'finalizing':
                    return
                if kind == 'connecting' and self.session.phase == 'listening':
                    return
                self.session.phase = kind
            elif kind == 'finalizing':
                self.session.phase = kind
            elif kind == 'transcript':
                self.session.transcript = str(event.get('text') or '')
            if kind != 'transcript' or event.get('text'):
                self.session.timings.mark(kind)
            self.event.emit(event)

    def _complete(self, generation, result):
        if not self.session or generation != self.session.generation or self.closed:
            return
        session, self.session = self.session, None
        status = 'finished' if result.get('ok') else 'cancelled' if result.get('cancelled') else 'failed'
        self.metrics_ready.emit(session.timings.finish(status))
        self.event.emit({'kind': 'idle'})
        if session.recipient:
            self.routed_finished.emit(session.recipient, generation, result)
        else:
            self.finished.emit(result)
