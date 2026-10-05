"""Small, payload-free voice timing traces; never a transcript or audio store."""
from collections import deque
import math
import time

ORIGINS = {'recognition', 'speech'}
STATUSES = {'finished', 'failed', 'cancelled'}
PHASES = {'listening', 'transcript', 'finalizing', 'input_ready', 'segment_ready', 'audio_started'}


class TimingSession:
    def __init__(self, origin, clock=time.monotonic):
        if origin not in ORIGINS:
            raise ValueError('Unknown voice timing origin')
        self.origin = origin
        self.clock = clock
        self.started = clock()
        self.phases = {}
        self.closed = False
        self.failed = False

    def mark(self, phase):
        if not self.closed and phase in PHASES and phase not in self.phases:
            self.phases[phase] = self.elapsed()

    def elapsed(self):
        return round(max(0, self.clock() - self.started) * 1000, 1)

    def finish(self, status):
        if self.closed:
            return None
        if status not in STATUSES:
            raise ValueError('Unknown voice completion status')
        self.closed = True
        return {'origin': self.origin,
                'status': 'failed' if self.failed and status == 'finished' else status,
                'duration_ms': self.elapsed(), 'phases_ms': dict(self.phases)}


class VoiceMetrics:
    """The last 24 completed sessions, held only in this window's memory."""
    def __init__(self):
        self.records = deque(maxlen=24)

    def record(self, summary):
        if not summary or summary.get('origin') not in ORIGINS or summary.get('status') not in STATUSES:
            return
        def duration(value):
            return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0
        if not duration(summary.get('duration_ms')):
            return
        # An explicit field allowlist keeps texts, errors, paths and IDs out of exports.
        phases = {name: value for name, value in summary.get('phases_ms', {}).items()
                  if name in PHASES and duration(value)}
        self.records.append({'origin': summary['origin'], 'status': summary['status'],
                             'duration_ms': summary['duration_ms'], 'phases_ms': phases})

    def snapshot(self):
        return {'scope': 'current-window timing only; no transcripts or audio',
                'sessions': [{**item, 'phases_ms': dict(item['phases_ms'])} for item in self.records]}

    def describe(self):
        lines = ['Voice timing (this window)']
        for origin in ('recognition', 'speech'):
            last = next((item for item in reversed(self.records) if item['origin'] == origin), None)
            if last is None:
                lines.append(f'{origin.capitalize()}: not measured')
                continue
            phases = last['phases_ms']
            label = 'first transcript' if origin == 'recognition' else 'first playback'
            phase = 'transcript' if origin == 'recognition' else 'audio_started'
            latency = f"{phases[phase]:.1f} ms" if phase in phases else 'not reached'
            lines.append(f"{origin.capitalize()}: {last['status']}; {label} {latency}; total {last['duration_ms']:.1f} ms")
            if origin == 'speech' and {'audio_started', 'input_ready'} <= phases.keys():
                lines.append(f"Text ready to playback: {max(0, phases['audio_started'] - phases['input_ready']):.1f} ms")
        return '\n'.join(lines)
