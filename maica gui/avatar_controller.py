# -*- coding: utf-8 -*-
"""Avatar backend coordinator for MAICA GUI."""

from __future__ import annotations

from collections import deque
import os
import re
from typing import Any, Callable

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QLabel, QStackedWidget

from assets import AssetManager, normalize_emotion
from avatar_png import PngAvatarDriver
from avatar_vts import VTubeStudioDriver

try:
    from avatar_live2d import EmbeddedLive2DDriver
except Exception:  # pragma: no cover - optional WebEngine installation path
    EmbeddedLive2DDriver = None  # type: ignore


StatusCallback = Callable[[str], None]
TokenCallback = Callable[[str], None]
HitCallback = Callable[[str], None]


_BRACKET_TAG_RE = re.compile(r'\[[^\[\]\n]{1,40}\]')
_STRONG_PAUSE_CHARS = frozenset('.。!！?？\n')
_SOFT_PAUSE_CHARS = frozenset(',，;；:：、…—')
_LATIN_WORD_RE = re.compile(r'[A-Za-z0-9]+')
_CJK_LEVELS = (0.56, 0.42, 0.70, 0.48)
_LATIN_LEVELS = (0.52, 0.68, 0.42)


def text_to_lip_frames(text: str, *, max_frames: int = 36) -> list[float]:
    """Convert streamed dialogue text into gentle syllable mouth-open frames."""
    cleaned = _BRACKET_TAG_RE.sub('', str(text or ''))
    if not cleaned.strip():
        return []
    frames: list[float] = []
    i = 0
    n = len(cleaned)
    cjk_count = 0
    while i < n and len(frames) < max_frames:
        ch = cleaned[i]
        if ch in _STRONG_PAUSE_CHARS:
            frames.extend((0.0, 0.0))
            i += 1
            continue
        if ch in _SOFT_PAUSE_CHARS:
            frames.append(0.0)
            i += 1
            continue
        if '\u4e00' <= ch <= '\u9fff':
            frames.append(_CJK_LEVELS[cjk_count % len(_CJK_LEVELS)])
            cjk_count += 1
            if cjk_count % 2 == 0 and len(frames) < max_frames:
                frames.append(0.18)
            i += 1
            continue
        word_match = _LATIN_WORD_RE.match(cleaned, i)
        if word_match:
            length = word_match.end() - word_match.start()
            pulses = max(1, min(3, (length + 2) // 3))
            for p_idx in range(pulses):
                if len(frames) >= max_frames:
                    break
                frames.append(_LATIN_LEVELS[(p_idx + cjk_count) % len(_LATIN_LEVELS)])
                if p_idx + 1 < pulses and len(frames) < max_frames:
                    frames.append(0.15)
            i = word_match.end()
            continue
        i += 1

    # Collapse redundant consecutive zeros (keeping at most 2 for sentence breaks).
    compact: list[float] = []
    zero_run = 0
    for value in frames[:max_frames]:
        if value <= 0.0:
            zero_run += 1
            if zero_run <= 2:
                compact.append(0.0)
        else:
            zero_run = 0
            compact.append(value)
    return compact


class AvatarController(QObject):
    _driver_event = Signal(int, str, str)

    def __init__(
        self,
        assets: AssetManager,
        label: QLabel,
        stack: QStackedWidget | None = None,
        config: dict[str, Any] | None = None,
        on_status: StatusCallback | None = None,
        on_token: TokenCallback | None = None,
        on_hit: HitCallback | None = None,
    ) -> None:
        super().__init__(label)
        self._generation = 0
        self._driver_event.connect(self._dispatch_driver_event, Qt.ConnectionType.QueuedConnection)
        self.assets = assets
        self.label = label
        self.stack = stack
        self.on_status = on_status
        self.on_token = on_token
        self.on_hit = on_hit
        self.png = PngAvatarDriver(assets, label)
        self.vts: VTubeStudioDriver | None = None
        self.embedded: Any = None
        self.backend = 'png'
        self.current_emotion = 'neutral'
        self.speaking = False
        self._audio_speaking = False
        self._text_speaking = False
        self._text_turn_id = ''
        self._text_lip_queue: deque[float] = deque(maxlen=48)
        self._text_lip_timer = QTimer(self)
        self._text_lip_timer.setInterval(55)
        self._text_lip_timer.timeout.connect(self._tick_text_lip)
        self._status = 'png'
        self._config: dict[str, Any] = {}
        self._signature: tuple[Any, ...] | None = None
        self.configure(config or {})

    def configure(self, config: dict[str, Any], force: bool = False) -> None:
        self._config = dict(config)
        backend = str(config.get('avatar_backend') or 'embedded_live2d').strip().lower()
        if backend not in {'png', 'vtube_studio', 'embedded_live2d', 'auto'}:
            backend = 'embedded_live2d'
        signature = (
            backend,
            str(config.get('vts_url') or ''),
            str(config.get('vts_plugin_name') or 'MAICA CLI GUI'),
            str(config.get('vts_plugin_developer') or 'THwo0t'),
            str(config.get('vts_auth_token') or ''),
            str(config.get('vts_parameter_prefix') or 'Maica'),
            str(config.get('live2d_model_path') or ''),
            str(config.get('live2d_core_path') or ''),
            int(config.get('live2d_render_fps', 60) or 60),
            bool(config.get('live2d_eye_tracking', True)),
            bool(config.get('live2d_transparent_background', True)),
            str(config.get('live2d_expression_map_path') or ''),
            int(config.get('live2d_mouth_attack_ms', 60) or 60),
            int(config.get('live2d_mouth_release_ms', 120) or 120),
        )
        if signature == self._signature and not force:
            return
        self._stop_dynamic_drivers()
        self.backend = backend
        self._signature = signature
        self.png.start()
        self.png.refresh()
        if backend in {'embedded_live2d', 'auto'} and self._start_embedded(config):
            return
        if backend in {'vtube_studio', 'auto'}:
            self._start_vts(config)
        elif backend == 'png':
            self.vts = None
            self._set_status('png')

    def stop(self) -> None:
        self.cancel_text_speech(reset_mouth=False)
        self._stop_dynamic_drivers()
        self.png.stop()

    def stop_vts(self) -> None:
        if self.vts is not None:
            self.vts.stop()
            self.vts = None

    def _stop_dynamic_drivers(self) -> None:
        self.cancel_text_speech(reset_mouth=False)
        self._generation += 1
        self.stop_vts()
        if self.embedded is not None:
            self.embedded.dispose()
            self.embedded = None

    def _start_embedded(self, config: dict[str, Any]) -> bool:
        app = QGuiApplication.instance()
        is_offscreen = (
            os.environ.get('QT_QPA_PLATFORM', '').strip().lower() == 'offscreen'
            or (app is not None and app.platformName().lower() == 'offscreen')
        )
        if is_offscreen and os.environ.get('MAICA_ALLOW_OFFSCREEN_LIVE2D') != '1':
            self._set_status('fallback to png (offscreen display)')
            return False
        if EmbeddedLive2DDriver is None or self.stack is None:
            self._set_status('embedded Live2D unavailable')
            return False
        ready, error, _entry = EmbeddedLive2DDriver.validate_config(config)
        if not ready:
            self._set_status(f'unavailable: {error}')
            return False
        driver = EmbeddedLive2DDriver(
            config,
            self.stack,
            self.label,
            on_status=self._set_live2d_status,
            on_hit=self.on_hit,
        )
        self.embedded = driver
        driver.start()
        driver.set_emotion(self.current_emotion)
        driver.set_speaking(self.speaking)
        return True

    def _start_vts(self, config: dict[str, Any]) -> None:
        generation = self._generation
        def forward(kind, text):
            try:
                self._driver_event.emit(generation, kind, text)
            except RuntimeError:
                pass  # The window has been destroyed; the driver is stopping.
        self.vts = VTubeStudioDriver(config,
            on_status=lambda text: forward('status', text),
            on_token=lambda text: forward('token', text))
        self.vts.start()
        self.vts.set_emotion(self.current_emotion)

    @Slot(int, str, str)
    def _dispatch_driver_event(self, generation, kind, text):
        if generation != self._generation:
            return
        if kind == 'token' and self.on_token:
            self.on_token(text)
        elif kind == 'status':
            self._set_vts_status(text)

    def set_emotion(self, emotion: str) -> None:
        value = normalize_emotion(emotion)
        if value == self.current_emotion:
            return
        self.current_emotion = value
        self.png.set_emotion(self.current_emotion)
        if self.embedded is not None:
            self.embedded.set_emotion(self.current_emotion)
        if self.vts is not None:
            self.vts.set_emotion(self.current_emotion)

    def play_action(self, action: dict[str, Any] | str | None) -> None:
        self.png.play_action(action)
        if self.embedded is not None:
            self.embedded.play_action(action)
        if self.vts is not None:
            self.vts.play_action(action)

    def _apply_driver_speaking(self, speaking: bool) -> None:
        self.speaking = bool(speaking)
        self.png.set_speaking(self.speaking)
        if self.embedded is not None:
            self.embedded.set_speaking(self.speaking)
        if self.vts is not None:
            self.vts.set_speaking(self.speaking)
            if not self.speaking:
                self.vts.set_mouth_open(0.0)
        if not self.speaking:
            self.set_mouth_open(0.0)

    def set_speaking(self, speaking: bool) -> None:
        self._audio_speaking = bool(speaking)
        self.cancel_text_speech(reset_mouth=False)
        self._apply_driver_speaking(self._audio_speaking)

    def feed_text_speech(self, turn_id: str, text: str) -> None:
        if self._audio_speaking:
            return
        frames = text_to_lip_frames(text)
        if not frames:
            return
        normalized_turn = str(turn_id or '')
        if normalized_turn != self._text_turn_id:
            self._text_lip_queue.clear()
            self._text_turn_id = normalized_turn
        self._text_lip_queue.extend(frames)
        if not self._text_speaking:
            self._text_speaking = True
            self._apply_driver_speaking(True)
        if not self._text_lip_timer.isActive():
            self._text_lip_timer.start()

    def cancel_text_speech(self, turn_id: str = '', *, reset_mouth: bool = True) -> None:
        if turn_id and self._text_turn_id and str(turn_id) != self._text_turn_id:
            return
        self._text_lip_timer.stop()
        self._text_lip_queue.clear()
        self._text_turn_id = ''
        if self._text_speaking:
            self._text_speaking = False
            if reset_mouth and not self._audio_speaking:
                self._apply_driver_speaking(False)

    def _tick_text_lip(self) -> None:
        if self._audio_speaking or not self._text_lip_queue:
            self.cancel_text_speech(reset_mouth=not self._audio_speaking)
            return
        self.set_mouth_open(self._text_lip_queue.popleft())

    def set_mouth_open(self, value: float) -> None:
        self.png.set_mouth_open(value)
        if self.embedded is not None:
            self.embedded.set_mouth_open(value)
        if self.vts is not None:
            self.vts.set_mouth_open(value)

    def refresh(self) -> None:
        self.png.refresh()
        if self.embedded is not None:
            self.embedded.refresh()
        if self.vts is not None:
            self.vts.refresh()

    def tick(self) -> None:
        if not self.speaking:
            self.set_mouth_open(0.0)
        if self.embedded is not None:
            self.embedded.tick()
        if self.vts is not None:
            self.vts.tick()

    def status_text(self) -> str:
        if self.backend == 'png':
            return 'png'
        return f'{self.backend}: {self._status}'

    def _set_vts_status(self, text: str) -> None:
        self._set_status(text)

    def _set_live2d_status(self, text: str) -> None:
        self._set_status(text)
        if self.backend == 'auto' and text.startswith('error:') and self.embedded is not None:
            failed = self.embedded
            self.embedded = None
            failed.dispose()
            self._start_vts(self._config)

    def _set_status(self, text: str) -> None:
        self._status = text
        if self.on_status:
            self.on_status(self.status_text())
