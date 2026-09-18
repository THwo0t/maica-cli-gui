"""Read-only presentation state. No engine, persistence, network or tool access."""
from __future__ import annotations

import datetime as dt
import time

from PySide6.QtCore import QObject, Signal
from assets import normalize_emotion


APPEARANCE_DEFAULTS = {
    'gui_layout_mode': 'stage',
    'gui_visual_theme': 'rose_gold',
    'gui_motion_level': 'subtle',
    'gui_romantic_effects_enabled': True,
    'gui_seasonal_decor_enabled': True,
    'gui_background_mode': 'auto',
}

HOLIDAYS = {
    '09-22': ('Monika\'s Birthday', 'birthday'),
    '02-14': ('Valentine\'s Day', 'valentine'),
    '12-25': ('Christmas', 'christmas'),
    '10-31': ('Halloween', 'halloween'),
    '01-01': ('New Year', 'new_year'),
    '12-31': ('New Year\'s Eve', 'new_year'),
}


def appearance_config(config: dict) -> dict:
    result = {key: config.get(key, value) for key, value in APPEARANCE_DEFAULTS.items()}
    for key, options in {
        'gui_layout_mode': ('stage', 'split'),
        'gui_visual_theme': ('rose_gold', 'classic'),
        'gui_motion_level': ('subtle', 'reduced', 'off'),
        'gui_background_mode': ('auto', 'day', 'night', 'rain'),
    }.items():
        if result[key] not in options:
            result[key] = APPEARANCE_DEFAULTS[key]
    return result


def scene_events(snapshot: dict, date: dt.date) -> list[dict]:
    """Decorate only events the existing event resolver actually returned."""
    if snapshot.get('date') != date.isoformat():
        return []
    result = []
    seen = set()
    for event in snapshot.get('today_events', []):
        if not isinstance(event, dict):
            continue
        identity = str(event.get('id') or event.get('name') or '')[:160]
        if not identity or identity in seen:
            continue
        seen.add(identity)
        name = str(event.get('name') or 'A special day')[:120]
        kind, priority = 'card', 10
        if identity == 'player-birthday':
            name, kind, priority = 'Your Birthday', 'birthday', 0
        elif date.strftime('%m-%d') in HOLIDAYS:
            known_name, known_kind = HOLIDAYS[date.strftime('%m-%d')]
            # Custom events on a holiday must not be renamed as that holiday.
            if name == known_name or event.get('date') == date.strftime('%m-%d') and identity == known_name:
                name, kind = known_name, known_kind
                priority = 1 if kind == 'birthday' else 5
        result.append({'id': identity, 'name': name, 'kind': kind, 'priority': priority})
    return sorted(result, key=lambda event: (event['priority'], event['id']))[:16]


class PresentationController(QObject):
    changed = Signal(dict)
    scene_requested = Signal()

    def __init__(self, parent=None, *, now=None, monotonic=None):
        super().__init__(parent)
        self.now = now or dt.datetime.now
        self.clock = monotonic or time.monotonic
        self.config = appearance_config({})
        self.turn_id = ''
        self.sequence = 0
        self.terminal = False
        self.cancelled = False
        self.closed = False
        self.visible = True
        self.thinking = False
        self.speaking = False
        self.amplitude = 0.0
        self.emotion = 'neutral'
        self.spark_until = 0.0
        self.last_spark = -1000.0
        self.spark_turn = ''
        self.speech_turn = ''
        self.snapshot = {}
        self._date = self.now().date()

    def configure(self, config):
        self.config = appearance_config(config)
        if self.config['gui_motion_level'] != 'subtle' or not self.config['gui_romantic_effects_enabled']:
            self.spark_until = 0
        self.publish()

    def expect(self, turn_id):
        self.turn_id, self.sequence = turn_id, 0
        self.terminal = self.cancelled = False
        self.thinking = True
        self.speech_turn = ''
        self.speaking, self.amplitude, self.spark_until = False, 0.0, 0.0
        self.publish()

    def runtime(self, event):
        if self.closed or event.get('turn_id') != self.turn_id or self.terminal:
            return
        sequence = int(event.get('sequence') or 0)
        if sequence <= self.sequence:
            return
        self.sequence = sequence
        kind, payload = event.get('kind'), event.get('payload', {})
        if kind == 'emotion.changed' and not self.cancelled:
            self.emotion = normalize_emotion(str(payload.get('emotion') or 'neutral'))
            if self.emotion in ('concerned', 'sad'):
                self.spark_until = 0
            elif (self.emotion == 'shy' and self.config['gui_romantic_effects_enabled']
                  and self.config['gui_motion_level'] == 'subtle' and self.visible
                  and self.turn_id != self.spark_turn and self.clock() - self.last_spark >= 60):
                self.last_spark = self.clock()
                self.spark_until = self.last_spark + 1.8
                self.spark_turn = self.turn_id
        if kind in ('dialogue.final', 'turn.finished', 'turn.failed', 'turn.cancelled'):
            self.thinking = False
        if kind in ('turn.finished', 'turn.failed', 'turn.cancelled'):
            self.terminal = True
        if kind in ('turn.failed', 'turn.cancelled'):
            self.cancel()
        self.publish()

    def speech(self, event):
        if self.closed or self.cancelled:
            return
        payload = event.get('payload', {})
        turn_id = str(payload.get('turn_id') or '')
        if not turn_id or turn_id != self.turn_id:
            return
        kind = event.get('kind', '')
        if kind == 'speech.started':
            self.speech_turn = turn_id
        if turn_id != self.speech_turn:
            return
        if kind == 'audio.started':
            self.speaking = True
        elif kind == 'audio.amplitude' and self.speaking:
            self.amplitude = max(0.0, min(1.0, float(payload.get('value') or 0)))
        elif kind in ('audio.finished', 'speech.finished', 'speech.cancelled', 'speech.failed'):
            self.speaking, self.amplitude = False, 0.0
            if kind != 'audio.finished':
                self.speech_turn = ''
        self.publish()

    def cancel(self):
        self.cancelled = True
        self.thinking = self.speaking = False
        self.amplitude = self.spark_until = 0.0
        self.speech_turn = ''
        self.publish()

    def finish_result(self, result):
        if self.closed or str(result.get('turn_id') or '') != self.turn_id:
            return
        self.terminal, self.thinking = True, False
        if result.get('cancelled') or not result.get('ok'):
            self.cancel()
        else:
            self.publish()

    def stop_audio(self):
        self.speaking, self.amplitude, self.speech_turn = False, 0.0, ''
        self.publish()

    def set_visible(self, visible):
        self.visible = visible
        if not visible:
            self.spark_until = 0
        self.publish()

    def set_scene(self, snapshot):
        self.snapshot = dict(snapshot)
        self.publish()

    def check_clock(self):
        if self.closed:
            return
        today = self.now().date()
        if today != self._date:
            self._date = today
            self.snapshot = {}
            self.scene_requested.emit()
        self.publish()

    def publish(self):
        if self.closed:
            return
        now = self.now()
        mode = self.config['gui_background_mode']
        if mode == 'auto':
            mode = 'night' if now.hour >= 18 or now.hour < 6 else 'day'
        self.changed.emit({**self.config, 'background': mode, 'visible': self.visible,
                           'emotion': self.emotion, 'thinking': self.thinking,
                           'speaking': self.speaking, 'amplitude': self.amplitude,
                           'spark_until': self.spark_until, 'date': now.date().isoformat(),
                           'events': scene_events(self.snapshot, now.date())
                           if self.config['gui_seasonal_decor_enabled'] else []})

    def close(self):
        self.cancel()
        self.closed = True
