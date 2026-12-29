# -*- coding: utf-8 -*-
"""Embedded Live2D (.p2lrt via MIT p2l-runtime or Cubism 4) avatar driver."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QLabel, QStackedWidget

from avatar_mapping import AvatarMappingError, load_avatar_mapping, resolve_action_name
from avatar_updates import AvatarVisibility, MouthUpdates
from live2d_model import resolve_live2d_model_source, validate_cubism_core, validate_live2d_model
from live2d_access import Live2DResourcePolicy, Live2DRequestInterceptor


from desktop_paths import GUI_DIR
WEB_ROOT = GUI_DIR / 'live2d_web' / 'dist'
WEB_ENTRY = WEB_ROOT / 'index.html'
WASM_ENTRY = WEB_ROOT / 'p2l_runtime.wasm'
StatusCallback = Callable[[str], None]
HitCallback = Callable[[str], None]


class RestrictedLive2DPage(QWebEnginePage):
    """Block top-level navigation away from the packaged local renderer."""

    def acceptNavigationRequest(self, url: QUrl, nav_type: Any, is_main_frame: bool) -> bool:
        if not is_main_frame:
            return False
        return url.toString() == 'about:blank' or (
            url.isLocalFile() and Path(url.toLocalFile()).resolve() == WEB_ENTRY.resolve())

    def createWindow(self, _window_type: Any) -> QWebEnginePage | None:
        return None


class Live2DBridge(QObject):
    command = Signal(str)

    def __init__(self, initial_state: dict[str, Any], owner: 'EmbeddedLive2DDriver') -> None:
        super().__init__(owner.view)
        self.state = dict(initial_state)
        self.owner = owner

    @Slot(result=str)
    def initialState(self) -> str:
        return json.dumps(self.state, ensure_ascii=False)

    @Slot(str)
    def rendererStatus(self, status: str) -> None:
        self.owner._renderer_status(str(status or ''))

    @Slot(str)
    def rendererError(self, error: str) -> None:
        self.owner._renderer_error(str(error or 'Live2D renderer failed'))

    @Slot(str)
    def rendererCapabilities(self, report: str) -> None:
        if self.owner._running and not self.owner._disposed and len(report) <= 262144:
            value = json.loads(report)
            if isinstance(value, dict):
                self.owner.capabilities = value

    @Slot(str)
    def hitArea(self, area: str) -> None:
        self.owner._hit_area(str(area or ''))


class EmbeddedLive2DDriver:
    @staticmethod
    def validate_config(config: dict[str, Any]) -> tuple[bool, str, str]:
        if not WEB_ENTRY.is_file():
            return False, 'Live2D web assets are missing', ''
        source = resolve_live2d_model_source(config.get('live2d_model_path'))
        if not source:
            return False, 'Live2D model path is empty', ''
        report = validate_live2d_model(source)
        if not report.ok:
            error = report.errors[0] if report.errors else 'Live2D model is invalid'
            return False, error, ''
        if report.model_format == 'p2lrt':
            if not WASM_ENTRY.is_file():
                return False, 'p2l_runtime.wasm is missing', ''
        else:
            core_ok, core_error = validate_cubism_core(config.get('live2d_core_path'))
            if not core_ok:
                return False, core_error, ''
        try:
            load_avatar_mapping(config.get('live2d_expression_map_path'), report.entry_point)
        except AvatarMappingError as exc:
            return False, str(exc), ''
        return True, '', report.entry_point

    def __init__(
        self,
        config: dict[str, Any],
        stack: QStackedWidget,
        png_widget: QLabel,
        on_status: StatusCallback | None = None,
        on_hit: HitCallback | None = None,
    ) -> None:
        self.config = dict(config)
        self.stack = stack
        self.png_widget = png_widget
        self.on_status = on_status
        self.on_hit = on_hit
        self.view = QWebEngineView(stack)
        self.view.setObjectName('live2dView')
        self.view.setStyleSheet('background: transparent;')
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.profile = QWebEngineProfile()
        self.view.destroyed.connect(self.profile.deleteLater)
        self.profile.downloadRequested.connect(lambda request: request.cancel())
        self.page = RestrictedLive2DPage(self.profile, self.view)
        self.interceptor = None
        self.page.setBackgroundColor(QColor(0, 0, 0, 0))
        self.page.renderProcessTerminated.connect(self._render_process_terminated)
        self.view.setPage(self.page)
        self.stack.addWidget(self.view)
        self.channel: QWebChannel | None = None
        self.bridge: Live2DBridge | None = None
        self._status = 'stopped'
        self._emotion = 'neutral'
        self._speaking = False
        self._mouth_open = 0.0
        self._validation_error = ''
        self._entry_point = ''
        self._running = False
        self._disposed = False
        self._renderer_restarts = 0
        self.capabilities: dict[str, Any] = {}
        self._mouth_updates = MouthUpdates(lambda value: self._send('mouth', {'value': value}), self.view)
        self._visibility = AvatarVisibility(self.view, lambda value: self._send('visible', {'value': value}))

    def can_start(self) -> bool:
        ready, error, entry_point = self.validate_config(self.config)
        self._validation_error = error
        self._entry_point = entry_point
        if not ready:
            self._status = f'unavailable: {error}'
        return ready

    def start(self) -> None:
        if not self.can_start():
            self._set_status(f'unavailable: {self._validation_error}')
            self.stack.setCurrentWidget(self.png_widget)
            return
        self._running = True
        self._disposed = False
        self._renderer_restarts = 0
        self._load_renderer()

    def _load_renderer(self) -> None:
        if not self._running or self._disposed:
            return
        if self.channel is not None and self.bridge is not None:
            self.channel.deregisterObject(self.bridge)
            self.bridge.deleteLater()
        self.channel = None
        self.bridge = None
        self._set_status('loading')
        self.stack.setCurrentWidget(self.png_widget)
        is_p2lrt = Path(self._entry_point).suffix.lower() == '.p2lrt'
        policy = Live2DResourcePolicy(
            WEB_ROOT,
            self._entry_point,
            None if is_p2lrt else self.config['live2d_core_path'],
        )
        self.interceptor = Live2DRequestInterceptor(policy, self.profile)
        self.profile.setUrlRequestInterceptor(self.interceptor)
        settings = self.page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        mapping, mapping_sources = load_avatar_mapping(
            self.config.get('live2d_expression_map_path'),
            self._entry_point,
        )
        initial_state = {
            'modelFormat': 'p2lrt' if is_p2lrt else 'cubism4',
            'modelUrl': QUrl.fromLocalFile(self._entry_point).toString(),
            'wasmUrl': QUrl.fromLocalFile(str(WASM_ENTRY.resolve())).toString() if is_p2lrt else '',
            'coreUrl': '' if is_p2lrt else QUrl.fromLocalFile(str(Path(self.config['live2d_core_path']).expanduser().resolve())).toString(),
            'renderFps': max(15, min(120, int(self.config.get('live2d_render_fps', 60) or 60))),
            'eyeTracking': bool(self.config.get('live2d_eye_tracking', True)),
            'transparent': bool(self.config.get('live2d_transparent_background', True)),
            'emotion': self._emotion,
            'speaking': self._speaking,
            'mouthOpen': self._mouth_open,
            'visible': self.view.isVisible() and not self.view.window().isMinimized(),
            'stageVisibleRatio': self._stage_visible_ratio(),
            'mouthAttackMs': max(10, min(1000, int(self.config.get('live2d_mouth_attack_ms', 60) or 60))),
            'mouthReleaseMs': max(10, min(1000, int(self.config.get('live2d_mouth_release_ms', 120) or 120))),
            'avatarMapping': mapping,
            'mappingSources': [Path(path).name for path in mapping_sources],
        }
        self.channel = QWebChannel(self.page)
        self.bridge = Live2DBridge(initial_state, self)
        self.channel.registerObject('maicaAvatar', self.bridge)
        self.page.setWebChannel(self.channel)
        self.view.load(QUrl.fromLocalFile(str(WEB_ENTRY)))

    def stop(self) -> None:
        self._running = False
        self._mouth_updates.reset()
        self._set_status('stopped')
        self.stack.setCurrentWidget(self.png_widget)
        self.view.stop()
        self.view.setUrl(QUrl('about:blank'))
        if self.channel is not None and self.bridge is not None:
            self.channel.deregisterObject(self.bridge)
        self.bridge = None
        self.channel = None

    def dispose(self) -> None:
        self._disposed = True
        self._visibility.dispose()
        self.stop()
        self.stack.removeWidget(self.view)
        self.page.deleteLater()
        self.view.deleteLater()

    def set_emotion(self, emotion: str) -> None:
        value = str(emotion or 'neutral')
        if value == self._emotion:
            return
        self._emotion = value
        self._send('emotion', {'value': self._emotion})

    def play_action(self, action: dict[str, Any] | str | None) -> None:
        gesture = resolve_action_name(action)
        if gesture:
            self._send('action', {'value': gesture})

    def set_speaking(self, speaking: bool) -> None:
        value = bool(speaking)
        if value == self._speaking:
            return
        self._speaking = value
        self._send('speaking', {'value': self._speaking})
        if not self._speaking:
            self.set_mouth_open(0.0)

    def set_mouth_open(self, value: float) -> None:
        self._mouth_open = max(0.0, min(1.0, float(value or 0.0)))
        if self.bridge is not None:
            self.bridge.state['mouthOpen'] = self._mouth_open
        self._mouth_updates.push(self._mouth_open)

    def _stage_visible_ratio(self) -> float:
        stage = self.stack.parent()
        getter = getattr(stage, 'dialogue_visible_height_ratio', None)
        if callable(getter):
            try:
                value = float(getter())
                if value == value:  # guard NaN
                    return max(0.25, min(1.0, value))
            except Exception:
                pass
        return 1.0

    def refresh(self) -> None:
        self._send('refresh', {'stageVisibleRatio': self._stage_visible_ratio()})

    def inspect(self) -> None:
        self._send('inspect', {})

    def tick(self) -> None:
        return

    def status_text(self) -> str:
        return self._status

    def _send(self, kind: str, payload: dict[str, Any]) -> None:
        if self.bridge is None:
            return
        state_key = {'emotion': 'emotion', 'speaking': 'speaking', 'mouth': 'mouthOpen', 'visible': 'visible'}.get(kind)
        if state_key:
            self.bridge.state[state_key] = payload.get('value')
        command = {'kind': kind, 'payload': dict(payload)}
        self.bridge.command.emit(json.dumps(command, ensure_ascii=False))

    def _renderer_status(self, status: str) -> None:
        if not self._running or self._disposed:
            return
        normalized = status.strip() or 'ready'
        self._set_status(normalized)
        if normalized == 'model.loaded':
            self.stack.setCurrentWidget(self.view)
            self._visibility.refresh()
            self.refresh()

    def _renderer_error(self, error: str) -> None:
        if not self._running or self._disposed:
            return
        text = ' '.join(error.split())
        if len(text) > 120:
            text = text[:117] + '...'
        self.stack.setCurrentWidget(self.png_widget)
        self._set_status(f'error: {text}')

    def _render_process_terminated(self, status: Any, exit_code: int) -> None:
        if not self._running or self._disposed:
            return
        self.stack.setCurrentWidget(self.png_widget)
        detail = getattr(status, 'name', str(status))
        backend = str(self.config.get('avatar_backend') or 'embedded_live2d').strip().lower()
        if backend == 'embedded_live2d' and self._renderer_restarts < 1:
            self._renderer_restarts += 1
            self._set_status(f'recovering renderer ({detail}, code {int(exit_code)})')
            QTimer.singleShot(750, self._reload_after_crash)
            return
        self._set_status(f'error: renderer process terminated ({detail}, code {int(exit_code)})')

    def _reload_after_crash(self) -> None:
        if not self._running or self._disposed:
            return
        self.view.stop()
        self.view.setUrl(QUrl('about:blank'))
        self._load_renderer()

    def _hit_area(self, area: str) -> None:
        normalized = {'hitareahead': 'Head', 'hitareabody': 'Body'}.get(area.strip().lower(), area.strip())
        if self._running and not self._disposed and self.on_hit and normalized in {'Head', 'Body', 'head', 'body'}:
            self.on_hit(normalized[:80])

    def _set_status(self, status: str) -> None:
        self._status = status
        if self.on_status:
            self.on_status(status)
