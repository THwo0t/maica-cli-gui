#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MAICA GUI.

The GUI calls the shared MaicaEngine through a persistent background worker.
The CLI remains a debugger and is not started in the background.
"""

from __future__ import annotations

import argparse
import os
import sys
import datetime as dt
import threading
import uuid
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from desktop_paths import ROOT_DIR, GUI_DIR, STATE_DIR
ASSET_DIR = ROOT_DIR / 'maica gui assets' / 'runtime'
MANIFEST_PATH = ASSET_DIR / 'manifest.json'


if str(GUI_DIR) not in sys.path:
    sys.path.insert(0, str(GUI_DIR))

_PET_DIR = ROOT_DIR / 'monika desktop pet'
if _PET_DIR.exists() and str(_PET_DIR) not in sys.path:
    sys.path.insert(0, str(_PET_DIR))

from data_manager_dialog import DataManagerDialog
from settings_dialog import SettingsDialog
from chat_widgets import MessageBubble, ChatLog
from gui_options import *
from gui_theme import THEME, SHADOW_COLOR, VIGNETTE_CENTER, VIGNETTE_EDGE, _build_style_sheet
from assets import AssetManager, normalize_emotion  # noqa: E402
from avatar_controller import AvatarController  # noqa: E402
from avatar_mapping_dialog import AvatarMappingDialog  # noqa: E402
from diagnostics import collect_report  # noqa: E402
from dialogue_controller import DialogueEventController  # noqa: E402
from engine_worker import GuiEngineWorker  # noqa: E402
from version import VERSION as APP_VERSION
from import_preview_dialog import ImportPreviewDialog
from live2d_model import Live2DModelError, import_live2d_zip, validate_live2d_model  # noqa: E402
from runtime_settings import RuntimeSettingsController, merge_runtime_config  # noqa: E402
from speech import SpeechController, available_audio_output_names  # noqa: E402
from stt import create_stt  # noqa: E402
from tts import redact_secret  # noqa: E402

try:
    from monika_pet import PetWindow  # noqa: E402
except Exception:
    PetWindow = None  # type: ignore


def html_escape(text: str) -> str:
    return (
        text.replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
        .replace('"', '&quot;')
    )


class EvalDialog(QDialog):
    """Run the Monika character-fidelity evaluation and show the scorecard.

    The evaluation runs the real reply path on isolated temporary databases and
    scores each reply with an LLM judge. It never touches the live chat
    database, and uses the user's configured API key (so a real run costs
    tokens). The heavy work runs in a daemon thread; progress and results are
    delivered back to the UI thread through signals.
    """

    progress = Signal(str)
    finished = Signal(dict)
    failed = Signal(str)

    def __init__(self, owner: 'MainWindow') -> None:
        super().__init__(owner)
        self.owner = owner
        self._running = False
        self.setWindowTitle('Character Evaluation')
        self.resize(760, 600)
        self._build_ui()
        self.progress.connect(self._append)
        self.finished.connect(self._on_finished)
        self.failed.connect(self._on_failed)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        intro = QLabel(
            'Measures how close replies feel to the real Monika. Runs a fixed scenario '
            'set on isolated temporary databases and scores each reply with an LLM judge '
            'anchored to real Monika reference lines. A real run uses your API key and '
            'costs tokens; the live chat database is never touched.'
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        controls = QHBoxLayout()
        controls.addWidget(QLabel('Subset:'))
        self.subset_combo = QComboBox()
        self.subset_combo.addItem('all', '')
        for category in EVAL_CATEGORIES:
            self.subset_combo.addItem(category, category)
        controls.addWidget(self.subset_combo)
        self.offline_check = QCheckBox('Offline self-test (no API, fake scores)')
        controls.addWidget(self.offline_check)
        controls.addStretch(1)
        self.run_button = QPushButton('Run evaluation')
        self.run_button.setProperty('btnRole', 'primary')
        self.run_button.clicked.connect(self.start_eval)
        controls.addWidget(self.run_button)
        layout.addLayout(controls)

        self.output = QPlainTextEdit()
        self.output.setObjectName('debugPanel')
        self.output.setReadOnly(True)
        mono = QFont('monospace')
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.output.setFont(mono)
        layout.addWidget(self.output)

        close = QPushButton('Close')
        close.setProperty('btnRole', 'ghost')
        close.clicked.connect(self.hide)
        layout.addWidget(close)

    def start_eval(self) -> None:
        if self._running:
            return
        self._running = True
        self.run_button.setEnabled(False)
        offline = self.offline_check.isChecked()
        subset = self.subset_combo.currentData() or ''
        self.output.setPlainText('Running evaluation... this can take a minute.\n')

        def run() -> None:
            try:
                eval_dir = str(ROOT_DIR / 'maica cli' / 'eval')
                if eval_dir not in sys.path:
                    sys.path.insert(0, eval_dir)
                import run_eval as runner

                outcome = runner.run_evaluation(
                    offline=offline,
                    subset=subset,
                    save=not offline,
                    progress=lambda message: self.progress.emit(message),
                )
                self.finished.emit(outcome)
            except Exception as exc:
                self.failed.emit(redact_secret(str(exc)))

        threading.Thread(target=run, daemon=True).start()

    def _append(self, message: str) -> None:
        self.output.appendPlainText(message)

    def _on_finished(self, outcome: dict[str, Any]) -> None:
        self._running = False
        self.run_button.setEnabled(True)
        self.output.appendPlainText('\n' + str(outcome.get('scorecard', '')))
        saved = outcome.get('saved_path')
        if saved:
            self.output.appendPlainText(f'\nsaved: {saved}')

    def _on_failed(self, message: str) -> None:
        self._running = False
        self.run_button.setEnabled(True)
        self.output.appendPlainText(f'\nevaluation failed: {message}')


class BackgroundWidget(QWidget):
    def __init__(self, background: QPixmap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.background = background

    def set_background(self, background: QPixmap) -> None:
        self.background = background
        self.update()

    def paintEvent(self, event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if not self.background.isNull():
            scaled = self.background.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        # Soft vignette: faint warm glow at center, darkened toward the edges,
        # so panels and the avatar read with more depth than a flat overlay.
        rect = self.rect()
        radius = max(rect.width(), rect.height()) * 0.75
        vignette = QRadialGradient(rect.center(), radius)
        vignette.setColorAt(0.0, QColor(*VIGNETTE_CENTER))
        vignette.setColorAt(0.55, QColor(34, 22, 32, 90))
        vignette.setColorAt(1.0, QColor(*VIGNETTE_EDGE))
        painter.fillRect(rect, vignette)
        painter.end()
        super().paintEvent(event)


class MainWindow(QMainWindow):
    chat_requested = Signal(str, str)
    spire_requested = Signal(str, str)
    cancel_requested = Signal()
    shutdown_requested = Signal()
    data_snapshot_requested = Signal()
    profile_set_requested = Signal(str, str)
    memory_add_requested = Signal(str, str, int)
    memory_delete_requested = Signal(int)
    fact_add_requested = Signal(str, str, int)
    fact_delete_requested = Signal(int)
    debug_export_requested = Signal(str)
    user_data_export_requested = Signal(str)
    user_data_preview_requested = Signal(str)
    user_data_import_requested = Signal(str, dict)
    migration_approved = Signal()
    summarize_memory_requested = Signal()
    config_save_requested = Signal(dict)
    stt_finished = Signal(dict)

    def __init__(
        self,
        config_path: str | Path | None = None,
        db_path: str | Path | None = None,
        safe_test_mode: bool = False,
    ) -> None:
        super().__init__()
        if not MANIFEST_PATH.exists():
            raise FileNotFoundError(f'Missing GUI asset manifest: {MANIFEST_PATH}')

        self.safe_test_mode = safe_test_mode
        self.assets = AssetManager(MANIFEST_PATH)
        self.thread = QThread(self)
        self._shutdown_started = False
        self.worker = GuiEngineWorker(config_path=config_path, db_path=db_path, app_dir=STATE_DIR)
        self.worker.moveToThread(self.thread)
        self.dialogue = DialogueEventController(self)
        self.runtime_settings = RuntimeSettingsController(self)
        self.current_config = self.runtime_settings.config
        self.speech = SpeechController({}, self)
        self.speech.event.connect(self._handle_speech_event)
        self.stt = create_stt({})
        self.tts_enabled = False
        self.last_tts_error = ''
        self.stt_busy = False
        self.data_dialog: DataManagerDialog | None = None
        self.settings_dialog: SettingsDialog | None = None
        self.eval_dialog: EvalDialog | None = None
        self.pet_window: Any = None
        from pet_link import PetLinkServer
        self.pet_link_server = None if self.safe_test_mode else PetLinkServer(self)
        if self.pet_link_server:
            self.pet_link_server.requested.connect(self._on_remote_pet_request)
        self.avatar_controller: AvatarController | None = None
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.idle_timer = QTimer(self)
        self.streaming_active = False
        self.streaming_text = ''
        self._stream_bubble: MessageBubble | None = None
        self.startup_greeting_shown = False
        self.idle_timer.setInterval(30_000)
        self.idle_timer.timeout.connect(self.check_idle_spire)
        self.current_emotion = 'smile'
        self.typing_phase = 0
        self.typing_timer = QTimer(self)
        self.typing_timer.setInterval(420)
        self.typing_timer.timeout.connect(self._tick_typing)
        self.avatar_timer = QTimer(self)
        self.avatar_timer.setInterval(250)
        self.avatar_timer.timeout.connect(self._tick_avatar)

        suffix = ' · SAFE TEST DB' if self.safe_test_mode else ''
        self.setWindowTitle(f'MAICA GUI v{APP_VERSION}{suffix}')
        self.resize(1180, 760)
        self.setMinimumSize(980, 640)
        self._build_ui()
        self.avatar_controller = AvatarController(
            self.assets,
            self.avatar_label,
            stack=self.avatar_stack,
            config=self.current_config,
            on_status=self._handle_avatar_status,
            on_token=self._handle_vts_token,
            on_hit=self._handle_avatar_hit,
        )
        self.runtime_settings.speech_changed.connect(self._apply_speech_settings)
        self.runtime_settings.avatar_changed.connect(self._apply_avatar_settings)
        self.runtime_settings.stt_changed.connect(self._apply_stt_settings)
        self.runtime_settings.appearance_changed.connect(self._apply_appearance_settings)
        self.dialogue.event.connect(self._apply_runtime_event)
        self.avatar_timer.start()
        self._connect_worker()
        self.set_emotion('smile')
        self.add_system_message('MAICA GUI started. CLI is available as a debugger.')
        if self.safe_test_mode:
            self.add_system_message('Safe test DB mode is active. Real memories/profile are not being modified.')
        self.thread.start()
        self.idle_timer.start()

    def _connect_worker(self) -> None:
        self.thread.started.connect(self.worker.initialize)
        self.worker.ready.connect(self._handle_ready)
        self.worker.migration_required.connect(self._confirm_migration)
        self.migration_approved.connect(self.worker.approve_migration)
        self.worker.status.connect(self.add_system_message)
        self.worker.finished.connect(self._handle_result)
        self.worker.runtime_event.connect(self.dialogue.accept)
        self.worker.config_ready.connect(self._handle_config_ready)
        self.worker.data_ready.connect(self._handle_data_ready)
        self.worker.pet_action.connect(self._apply_pet_action)
        self.chat_requested.connect(self.worker.chat)
        self.spire_requested.connect(self.worker.spire)
        self.cancel_requested.connect(self.worker.cancel_active)
        self.shutdown_requested.connect(self.worker.shutdown)
        self.worker.shutdown_done.connect(self.thread.quit)
        self.thread.finished.connect(self.close)
        self.data_snapshot_requested.connect(self.worker.data_snapshot)
        self.profile_set_requested.connect(self.worker.set_profile_value)
        self.memory_add_requested.connect(self.worker.add_memory)
        self.memory_delete_requested.connect(self.worker.delete_memory)
        self.fact_add_requested.connect(self.worker.add_fact)
        self.fact_delete_requested.connect(self.worker.delete_fact)
        self.debug_export_requested.connect(self.worker.export_debug)
        self.user_data_export_requested.connect(self.worker.export_user_data)
        self.user_data_preview_requested.connect(self.worker.preview_import)
        self.user_data_import_requested.connect(self.worker.import_user_data)
        self.summarize_memory_requested.connect(self.worker.summarize_memory)
        self.config_save_requested.connect(self.worker.save_config)
        self.stt_finished.connect(self._handle_stt_finished)

    def _build_ui(self) -> None:
        self.root_widget = BackgroundWidget(self.background_for_now())
        root = self.root_widget
        self.setCentralWidget(root)

        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(28, 24, 28, 24)
        main_layout.setSpacing(22)

        left_panel = QFrame()
        left_panel.setObjectName('leftPanel')
        left_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(10, 10, 10, 10)

        self.avatar_label = QLabel()
        self.avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar_label.setMinimumWidth(440)
        self.avatar_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        avatar_shadow = QGraphicsDropShadowEffect(self)
        avatar_shadow.setBlurRadius(48)
        avatar_shadow.setOffset(0, 10)
        avatar_shadow.setColor(QColor(*SHADOW_COLOR))
        self.avatar_label.setGraphicsEffect(avatar_shadow)
        self.avatar_stack = QStackedWidget()
        self.avatar_stack.setObjectName('avatarStack')
        self.avatar_stack.addWidget(self.avatar_label)
        self.avatar_stack.setCurrentWidget(self.avatar_label)
        left_layout.addWidget(self.avatar_stack, 1)

        self.status_label = QLabel('emotion: smile')
        self.status_label.setObjectName('statusLabel')
        left_layout.addWidget(self.status_label)
        self.context_label = QLabel('loading status...')
        self.context_label.setObjectName('contextLabel')
        self.context_label.setWordWrap(True)
        left_layout.addWidget(self.context_label)
        main_layout.addWidget(left_panel, 5)

        right_panel = QFrame()
        right_panel.setObjectName('rightPanel')
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(18, 18, 18, 18)
        right_layout.setSpacing(12)

        title = QLabel('Monika')
        title.setObjectName('titleLabel')
        right_layout.addWidget(title)

        self.chat_log = ChatLog()
        right_layout.addWidget(self.chat_log, 1)

        self.input_box = QTextEdit()
        self.input_box.setObjectName('inputBox')
        # Note: do NOT set WA_InputMethodEnabled / setInputMethodHints here. Qt
        # enables IME on QTextEdit by default; setting these explicitly broke
        # CJK input method activation (e.g. fcitx5) — keep Qt's defaults.
        self.input_box.setPlaceholderText('Type a message for Monika. Ctrl+Enter to send.')
        self.input_box.setMaximumHeight(92)
        self.input_box.installEventFilter(self)
        right_layout.addWidget(self.input_box)

        button_row = QHBoxLayout()
        self.send_button = QPushButton('Send')
        self.spire_button = QPushButton('/spire')
        self.tts_button = QPushButton('TTS: off')
        self.stop_tts_button = QPushButton('Stop voice')
        self.listen_button = QPushButton('Listen')
        self.data_button = QPushButton('Data')
        self.settings_button = QPushButton('Settings')
        self.diagnostics_button = QPushButton('Diagnostics')
        self.eval_button = QPushButton('Eval')
        self.pet_button = QPushButton('Pet')
        self.debug_button = QPushButton('Debug')
        self.clear_button = QPushButton('Clear')
        # Tier the buttons: accent primaries, tinted secondaries, quiet ghosts.
        for button in (self.send_button, self.spire_button):
            button.setProperty('btnRole', 'primary')
        for button in (self.tts_button, self.stop_tts_button, self.listen_button):
            button.setProperty('btnRole', 'secondary')
        for button in (self.data_button, self.settings_button, self.diagnostics_button,
                       self.eval_button, self.pet_button, self.debug_button, self.clear_button):
            button.setProperty('btnRole', 'ghost')
        self.send_button.clicked.connect(self.send_or_cancel)
        self.spire_button.clicked.connect(self.send_spire)
        self.tts_button.clicked.connect(self.toggle_tts)
        self.stop_tts_button.clicked.connect(self.stop_tts)
        self.listen_button.clicked.connect(self.listen_once)
        self.data_button.clicked.connect(self.open_data_manager)
        self.settings_button.clicked.connect(self.open_settings)
        self.diagnostics_button.clicked.connect(self.export_diagnostics)
        self.eval_button.clicked.connect(self.open_eval)
        self.pet_button.clicked.connect(self.toggle_pet)
        self.debug_button.clicked.connect(self.toggle_debug_panel)
        self.clear_button.clicked.connect(self.chat_log.clear)
        button_row.addWidget(self.send_button)
        button_row.addWidget(self.spire_button)
        button_row.addWidget(self.tts_button)
        button_row.addWidget(self.stop_tts_button)
        button_row.addWidget(self.listen_button)
        right_layout.addLayout(button_row)

        button_row2 = QHBoxLayout()
        button_row2.addWidget(self.data_button)
        button_row2.addWidget(self.settings_button)
        button_row2.addWidget(self.diagnostics_button)
        button_row2.addWidget(self.eval_button)
        button_row2.addWidget(self.pet_button)
        button_row2.addWidget(self.debug_button)
        button_row2.addWidget(self.clear_button)
        right_layout.addLayout(button_row2)

        self.debug_panel = QPlainTextEdit()
        self.debug_panel.setObjectName('debugPanel')
        self.debug_panel.setReadOnly(True)
        self.debug_panel.setMaximumHeight(150)
        self.debug_panel.setVisible(False)
        right_layout.addWidget(self.debug_panel)

        main_layout.addWidget(right_panel, 4)
        self.setStyleSheet(_build_style_sheet(THEME))

    def eventFilter(self, watched: QObject, event: Any) -> bool:
        if watched is self.input_box and event.type() == QEvent.Type.KeyPress:
            if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter} and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.send_chat()
                return True
        return super().eventFilter(watched, event)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self.set_emotion(self.status_label.property('emotion') or 'smile')

    def closeEvent(self, event: Any) -> None:
        if self._shutdown_started:
            if self.thread.isRunning():
                event.ignore()
            else:
                event.accept()
            return
        self._shutdown_started = True
        if self.pet_link_server:
            self.pet_link_server.close()
        self.dialogue.close()
        self.speech.close()
        self.idle_timer.stop()
        self.typing_timer.stop()
        self.avatar_timer.stop()
        if self.avatar_controller is not None:
            self.avatar_controller.stop()
        if self.pet_window is not None:
            self.pet_window.close()
        self.shutdown_requested.emit()
        self.setEnabled(False)
        self.setWindowTitle('MAICA is closing safely...')
        event.ignore()

    def _meta_text(self, emotion: str, response_time: Any) -> str:
        meta = f'♥ {emotion or "neutral"}'
        if response_time != '':
            meta += f' · {response_time}s'
        return meta

    def add_system_message(self, text: str) -> None:
        self.chat_log.add_system(text)

    def add_user_message(self, text: str) -> None:
        self.chat_log.add_user(text)

    def add_monika_message(self, text: str, emotion: str, response_time: Any = '') -> None:
        self.chat_log.add_monika(text, self._meta_text(emotion, response_time))

    def _handle_stream_started(self, payload: dict[str, Any]) -> None:
        self.streaming_active = True
        self.streaming_text = ''
        self._stream_bubble = self.chat_log.start_stream()

    def _handle_stream_chunk(self, chunk: str) -> None:
        if not self.streaming_active:
            self._handle_stream_started({'source': 'chat'})
        text = str(chunk or '')
        if not text:
            return
        self.streaming_text += text
        if self._stream_bubble is not None:
            self._stream_bubble.set_body(self.streaming_text)
            self.chat_log._scroll_to_bottom()

    def _handle_runtime_event(self, event: dict[str, Any]) -> None:
        """Compatibility entrypoint used by tests and external GUI adapters."""
        self.dialogue.accept(event)

    def _apply_runtime_event(self, event: dict[str, Any]) -> None:
        turn_id = str(event.get('turn_id') or '')
        kind = str(event.get('kind') or '')
        payload = event.get('payload') if isinstance(event.get('payload'), dict) else {}
        if kind == 'turn.started':
            if self.tts_enabled and not self.dialogue.cancel_requested:
                self.speech.begin(turn_id)
            return
        if kind == 'text.delta':
            delta = str(payload.get('text') or '')
            self._handle_stream_chunk(delta)
            if self.tts_enabled and not self.dialogue.cancel_requested:
                self.speech.append_text(turn_id, delta)
        elif kind == 'dialogue.final' and self.tts_enabled and not self.dialogue.cancel_requested:
            self.speech.finish(turn_id, str(payload.get('text') or ''))
        elif kind == 'emotion.changed':
            self.set_emotion(str(payload.get('emotion') or 'neutral'))
        elif kind == 'action.requested' and self.avatar_controller is not None:
            self.avatar_controller.play_action(payload.get('action'))
        elif kind == 'tool.started':
            self.status_label.setText(f"Monika is using {payload.get('tool', 'a tool')}...")
        elif kind == 'turn.cancelled':
            self.speech.cancel('turn cancelled')
            self.send_button.setEnabled(False)
            self.send_button.setText('Stopping...')
        elif kind == 'turn.failed':
            self.speech.cancel('turn failed')
            self._stop_avatar_speaking()

    def _handle_speech_event(self, event: dict[str, Any]) -> None:
        kind = str(event.get('kind') or '')
        payload = event.get('payload') if isinstance(event.get('payload'), dict) else {}
        if kind == 'audio.started':
            if self.avatar_controller is not None:
                self.avatar_controller.set_speaking(True)
        elif kind == 'audio.amplitude':
            if self.avatar_controller is not None:
                self.avatar_controller.set_mouth_open(float(payload.get('value') or 0.0))
        elif kind == 'audio.finished':
            if self.avatar_controller is not None:
                self.avatar_controller.set_mouth_open(0.0)
        elif kind in {'speech.finished', 'speech.cancelled'}:
            self._stop_avatar_speaking()
        elif kind == 'speech.failed':
            self._stop_avatar_speaking()
            error = redact_secret(str(payload.get('error') or 'TTS failed'))
            if error and error != self.last_tts_error:
                self.last_tts_error = error
                self.add_system_message(f'TTS error: {error}')

    def _finish_streaming_message(self, emotion: str, response_time: Any = '', final_text: str | None = None) -> None:
        if self._stream_bubble is not None:
            # The streamed text is the raw model output; the engine may have
            # rewritten it (e.g. language enforcement) or cleaned markers, so
            # the authoritative final_text wins when provided.
            body = final_text if final_text is not None else self.streaming_text
            if body:
                self._stream_bubble.set_body(body)
            self._stream_bubble.set_meta(self._meta_text(emotion, response_time))
        self.streaming_active = False
        self.streaming_text = ''
        self._stream_bubble = None

    def set_busy(self, busy: bool) -> None:
        self.send_button.setEnabled(True)
        self.send_button.setText('Stop' if busy else 'Send')
        self.spire_button.setEnabled(not busy)
        self.input_box.setEnabled(not busy)
        if busy:
            self.set_emotion('thinking')
            self.typing_phase = 0
            self._tick_typing()
            self.typing_timer.start()
        else:
            self.typing_timer.stop()

    def _tick_typing(self) -> None:
        self.typing_phase = (self.typing_phase + 1) % 4
        self.status_label.setText('Monika is typing' + '·' * self.typing_phase)

    def background_for_now(self) -> QPixmap:
        mode = str(self.current_config.get('gui_background_mode') or 'auto')
        return self.assets.background_for_mode(mode, dt.datetime.now().hour)

    def refresh_background(self) -> None:
        self.root_widget.set_background(self.background_for_now())

    def set_emotion(self, emotion: str) -> None:
        normalized = normalize_emotion(emotion)
        self.current_emotion = normalized
        self.status_label.setProperty('emotion', normalized)
        self._update_avatar_status_label()
        if self.avatar_controller is not None:
            self.avatar_controller.set_emotion(normalized)
        else:
            avatar = self.assets.compose_avatar(normalized)
            if avatar.isNull():
                return
            scaled = avatar.scaled(
                self.avatar_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.avatar_label.setPixmap(scaled)

    def avatar_status_text(self) -> str:
        if self.avatar_controller is None:
            return 'png'
        return self.avatar_controller.status_text()

    def _update_avatar_status_label(self) -> None:
        suffix = ''
        if self.avatar_controller is not None and self.avatar_controller.backend != 'png':
            suffix = f' · avatar {self.avatar_controller.status_text()}'
        self.status_label.setText(f'♥ {self.current_emotion}{suffix}')

    def _handle_avatar_status(self, _status: str) -> None:
        if not self.typing_timer.isActive():
            self._update_avatar_status_label()
        if self.settings_dialog is not None:
            self.settings_dialog.avatar_status.setText(f'avatar: {self.avatar_status_text()}')

    def _handle_vts_token(self, token: str) -> None:
        token = str(token or '').strip()
        if not token or token == self.current_config.get('vts_auth_token'):
            return
        self.current_config['vts_auth_token'] = token
        self.config_save_requested.emit({'vts_auth_token': token})

    def _handle_avatar_hit(self, area: str) -> None:
        normalized = str(area or '').strip().lower()
        if 'head' in normalized or 'face' in normalized:
            self.set_emotion('playful')
            if self.avatar_controller is not None:
                self.avatar_controller.play_action({'gesture': 'nod'})
        elif 'body' in normalized:
            self.set_emotion('smile')
            if self.avatar_controller is not None:
                self.avatar_controller.play_action({'gesture': 'wave'})

    def reconnect_avatar_backend(self, overrides: dict[str, Any] | None = None, force: bool = False) -> None:
        if overrides:
            self.runtime_settings.apply(overrides, force_avatar=force)
            return
        if self.avatar_controller is None:
            return
        self.avatar_controller.configure(self.current_config, force=force)
        self.avatar_controller.set_emotion(self.current_emotion)
        self._update_avatar_status_label()

    def _apply_speech_settings(self, config: dict[str, Any]) -> None:
        self.speech.configure(config)
        self.tts_enabled = bool(config.get('tts_enabled', False))
        self.tts_button.setText('TTS: on' if self.tts_enabled else 'TTS: off')
        if not self.tts_enabled:
            self.speech.cancel('TTS disabled by settings', quiet=True)
            self._stop_avatar_speaking()

    def _apply_avatar_settings(self, config: dict[str, Any], force: bool = False) -> None:
        if self.avatar_controller is None:
            return
        self.avatar_controller.configure(config, force=force)
        self.avatar_controller.set_emotion(self.current_emotion)
        self._update_avatar_status_label()

    def _apply_stt_settings(self, config: dict[str, Any]) -> None:
        self.stt = create_stt(config)

    def _apply_appearance_settings(self, _config: dict[str, Any]) -> None:
        self.refresh_background()

    def _tick_avatar(self) -> None:
        if self.avatar_controller is not None:
            self.avatar_controller.tick()

    def _stop_avatar_speaking(self) -> None:
        if self.avatar_controller is not None:
            self.avatar_controller.set_speaking(False)
            self.avatar_controller.set_mouth_open(0.0)

    def visual_state_from_result(self, result: dict[str, Any]) -> dict[str, Any]:
        emotion = str(result.get('emotion') or 'neutral')
        action = result.get('action') if isinstance(result.get('action'), dict) else {}
        normalized = normalize_emotion(emotion)
        return {
            'emotion': normalized,
            'raw_emotion': emotion,
            'pose': str(action.get('pose') or 'default'),
            'mouth': str(action.get('mouth') or 'default'),
            'action': action,
        }

    def send_chat(self) -> None:
        text = self.input_box.toPlainText().strip()
        if not text:
            return
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.input_box.clear()
        self.add_user_message(text)
        self.set_busy(True)
        self._request_turn('chat', text)

    def _request_turn(self, source: str, text: str) -> None:
        turn_id = str(uuid.uuid4())
        self.dialogue.expect(turn_id)
        if source == 'spire':
            self.spire_requested.emit(text, turn_id)
        else:
            self.chat_requested.emit(text, turn_id)

    def send_or_cancel(self) -> None:
        if not self.input_box.isEnabled():
            self.cancel_active_turn()
            return
        self.send_chat()

    def cancel_active_turn(self) -> None:
        if not self.dialogue.active_turn_id and self.input_box.isEnabled():
            return
        self.send_button.setEnabled(False)
        self.send_button.setText('Stopping...')
        self.dialogue.mark_cancel_requested()
        self.stop_tts()
        self.cancel_requested.emit()

    def send_spire(self) -> None:
        hint = self.input_box.toPlainText().strip()
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.input_box.clear()
        self.add_system_message('/spire is generating a proactive topic...')
        self.set_busy(True)
        self._request_turn('spire', hint)

    def _handle_ready(self, result: dict[str, Any]) -> None:
        if result.get('ok'):
            self.add_system_message('Backend engine is ready.')
            self.request_data_snapshot()
        else:
            self.add_system_message(f'Backend initialization failed: {result.get("error", "unknown error")}')

    def _handle_config_ready(self, config: dict[str, Any]) -> None:
        self.runtime_settings.apply(config, force_avatar=True, force_all=True)
        provider = str(config.get('tts_provider') or 'auto')
        self.add_system_message(f'TTS provider: {provider} · {"on" if self.tts_enabled else "off"}')
        if self.settings_dialog is not None:
            self.settings_dialog.render(self.current_config)
        if config.get('gui_startup_greeting_enabled', True):
            self.add_system_message('Monika is awake. Recent history will be loaded if available.')

    def toggle_tts(self) -> None:
        self.tts_enabled = not self.tts_enabled
        self.tts_button.setText('TTS: on' if self.tts_enabled else 'TTS: off')
        if not self.tts_enabled:
            self.speech.cancel('TTS disabled')
            self._stop_avatar_speaking()
        self.add_system_message('TTS enabled.' if self.tts_enabled else 'TTS disabled.')

    def stop_tts(self) -> None:
        self.speech.cancel('stopped by user')
        self._stop_avatar_speaking()

    def listen_once(self) -> None:
        if self.stt_busy:
            return
        self.stt_busy = True
        self.listen_button.setEnabled(False)
        self.add_system_message('STT listening...')

        def run() -> None:
            try:
                result = self.stt.listen()
            except Exception as exc:
                result = {'ok': False, 'text': '', 'error': redact_secret(str(exc))}
            self.stt_finished.emit(result)

        threading.Thread(target=run, daemon=True).start()

    def _handle_stt_finished(self, result: dict[str, Any]) -> None:
        self.stt_busy = False
        self.listen_button.setEnabled(True)
        if result.get('ok'):
            text = str(result.get('text') or '').strip()
            self.input_box.setPlainText(text)
            self.add_system_message(f'STT recognized: {text}')
        else:
            self.add_system_message(f'STT failed: {result.get("error", "unknown error")}')

    def open_data_manager(self) -> None:
        if self.data_dialog is None:
            self.data_dialog = DataManagerDialog(self)
        self.data_dialog.show()
        self.data_dialog.raise_()
        self.data_dialog.activateWindow()
        self.request_data_snapshot()

    def open_settings(self) -> None:
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self)
        self.settings_dialog.render(self.current_config)
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    def open_eval(self) -> None:
        if self.eval_dialog is None:
            self.eval_dialog = EvalDialog(self)
        self.eval_dialog.show()
        self.eval_dialog.raise_()
        self.eval_dialog.activateWindow()

    def toggle_pet(self) -> None:
        if PetWindow is None:
            self.add_system_message('Desktop pet is unavailable (monika_pet not importable).')
            return
        if self.pet_window is None:
            # Hosted mode: the pet shares this window's single engine; it does
            # not start its own. Same Monika, two surfaces.
            self.pet_window = PetWindow(host_engine=False)
            self.pet_window.interaction_requested.connect(self._on_pet_interaction)
            self.pet_window.show_normal()
            return
        if self.pet_window.isVisible():
            self.pet_window.hide()
        else:
            self.pet_window.show_normal()

    def _apply_pet_action(self, action: str, arg: str) -> None:
        # A body tool fired during an agent turn; reflect it on the hosted pet.
        pet = self.pet_window
        if pet is None or not pet.isVisible():
            return
        if action == 'expression':
            pet.apply_expression(arg)
        elif action == 'gesture':
            pet.do_gesture(arg)
        elif action == 'pop':
            pet.show_normal()
        elif action == 'nudge':
            pet.do_nudge()

    def _on_pet_interaction(self, _kind: str) -> None:
        # Clicking the pet asks Monika for a proactive line (without touching the
        # chat input); the reply is mirrored to the pet face in _handle_result.
        if not self.input_box.isEnabled():
            return
        self.last_user_activity = dt.datetime.now()
        self.set_busy(True)
        self._request_turn('spire', '')

    def _on_remote_pet_request(self):
        if not self.input_box.isEnabled():
            self.pet_link_server.complete({'ok': False})
            return
        self._on_pet_interaction('click')
        self.pet_link_server.expected_turn = self.dialogue.active_turn_id

    def request_data_snapshot(self) -> None:
        self.data_snapshot_requested.emit()

    def toggle_debug_panel(self) -> None:
        self.debug_panel.setVisible(not self.debug_panel.isVisible())

    def update_debug_panel(self, result: dict[str, Any]) -> None:
        debug = result.get('debug') if isinstance(result.get('debug'), dict) else {}
        plan = debug.get('mfocus_plan') if isinstance(debug.get('mfocus_plan'), dict) else {}
        response_plan = plan.get('response_plan') if isinstance(plan.get('response_plan'), dict) else {}
        style = plan.get('style') if isinstance(plan.get('style'), dict) else {}
        example_bank = response_plan.get('example_bank') if isinstance(response_plan.get('example_bank'), dict) else {}
        summaries = response_plan.get('example_summaries') if isinstance(response_plan.get('example_summaries'), list) else []
        lines = [
            f"source: {result.get('source', 'chat')} | ok: {result.get('ok')}",
            f"emotion: {result.get('emotion', '')} | response_time: {result.get('response_time', '')}s",
            f"category: {response_plan.get('category', '')} | intent: {response_plan.get('intent', '')}",
            f"mode: {response_plan.get('mode', '')} | length: {response_plan.get('length', '')}",
            f"style: {style.get('category', '')} | max_sentences: {style.get('max_sentences', '')}",
            f"examples: {len(summaries)} | retrieval: {example_bank.get('retrieval_mode', '')} | weight: {example_bank.get('weight', '')}",
        ]
        for index, item in enumerate(summaries[:3], start=1):
            if isinstance(item, dict):
                lines.append(
                    f"example {index}: {item.get('source', '')} | {item.get('intent', '')} | "
                    f"score={item.get('score', '')} | vector={item.get('vector_similarity', '')}"
                )
        self.debug_panel.setPlainText('\n'.join(lines))

    def export_diagnostics(self) -> None:
        default_name = f"maica_diagnostics_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        target, _selected = QFileDialog.getSaveFileName(
            self,
            'Export diagnostics',
            str(Path.home() / default_name),
            'JSON files (*.json);;All files (*.*)',
        )
        if not target:
            return
        try:
            import json

            report = collect_report()
            Path(target).write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding='utf-8')
            self.add_system_message(f'Diagnostics exported: {target}')
        except Exception as exc:
            self.add_system_message(f'Diagnostics export failed: {redact_secret(str(exc))}')
            QMessageBox.warning(self, 'Diagnostics export failed', redact_secret(str(exc)))

    def _handle_data_ready(self, payload: dict[str, Any]) -> None:
        if not payload.get('ok', True):
            self.add_system_message(f'Data manager error: {payload.get("error", "unknown error")}')
            QMessageBox.warning(self, 'Data manager error', str(payload.get('error', 'unknown error')))
            return
        notice = str(payload.get('notice') or '').strip()
        if notice:
            self.add_system_message(notice)
        config = payload.get('config')
        if isinstance(config, dict):
            self.runtime_settings.apply(
                config,
                force_avatar=payload.get('action') == 'save_config',
            )
        if payload.get('action') == 'save_config':
            self.add_system_message('Settings applied. New chat requests will use the updated options.')
            if self.settings_dialog is not None:
                self.settings_dialog.render(self.current_config)
        if self.data_dialog is not None:
            self.data_dialog.render(payload)
        if payload.get('action') == 'preview_import':
            self.confirm_import_preview(payload)
        self.update_context_label(payload)
        if payload.get('action') in {'snapshot', ''}:
            self.load_recent_messages_once(payload)
            self.maybe_show_startup_greeting(payload)

    def _confirm_migration(self, payload: dict) -> None:
        message = str(payload.get('message') or 'A database upgrade is required.')
        answer = QMessageBox.question(self, 'Database upgrade approval', message + '\n\nUpgrade this database now?',
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self.migration_approved.emit()
        else:
            self._handle_ready({'ok': False, 'error': 'Database was not upgraded. Close the application or restart to approve.'})

    def confirm_import_preview(self, payload: dict[str, Any]) -> None:
        preview = payload.get('import_preview') if isinstance(payload.get('import_preview'), dict) else {}
        path = str(payload.get('import_path') or '').strip()
        if not preview or not path:
            return
        dialog = ImportPreviewDialog(preview, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            options = dialog.options()
            if options['replace'] and QMessageBox.question(
                self, 'Confirm replacement', 'Replace user data and remove existing chat history? A backup will be created first.',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
            self.user_data_import_requested.emit(path, options)

    def update_context_label(self, payload: dict[str, Any]) -> None:
        status = payload.get('status') if isinstance(payload.get('status'), dict) else {}
        if not status:
            return
        now = dt.datetime.now()
        self.refresh_background()
        events = status.get('today_events') if isinstance(status.get('today_events'), list) else []
        event_names: list[str] = []
        for event in events:
            if isinstance(event, dict):
                name = str(event.get('name') or '').strip()
                if name:
                    event_names.append(name)
        event_text = 'today: ' + ', '.join(event_names) if event_names else 'ordinary day'
        bg_mode = str(self.current_config.get('gui_background_mode') or 'auto')
        self.context_label.setText(
            f"{now.strftime('%Y-%m-%d %H:%M')} | bg {bg_mode} | affection {status.get('affection', '?')} | "
            f"{status.get('relationship_stage', 'relationship')} | {event_text}"
        )

    def _handle_result(self, result: dict[str, Any]) -> None:
        if self.pet_link_server:
            self.pet_link_server.complete(result)
        result_turn_id = str(result.get('turn_id') or '')
        if not self.dialogue.accept_result(result):
            return
        self.set_busy(False)
        self.last_user_activity = dt.datetime.now()
        if result.get('cancelled'):
            if self.streaming_active:
                self._finish_streaming_message('neutral', final_text='')
            self.add_system_message('Request cancelled.')
            self.set_emotion('neutral')
            return
        if not result.get('ok'):
            self.set_emotion('concerned')
            if self.streaming_active:
                self._finish_streaming_message('concerned', final_text='[Interrupted draft; not saved]\n' + self.streaming_text)
            self.add_system_message(f'Request failed: {result.get("error", "unknown error")}')
            return

        visual_state = self.visual_state_from_result(result)
        reply_text = str(result.get('text') or '')
        emotion = str(visual_state.get('raw_emotion') or 'neutral')
        self.set_emotion(str(visual_state.get('emotion') or emotion))
        if self.avatar_controller is not None and not result.get('turn_id'):
            self.avatar_controller.play_action(visual_state.get('action'))
        if result.get('streamed') and self.streaming_active:
            # Replace the live-streamed raw text with the engine's final reply
            # (language-enforced / cleaned), so e.g. a first-turn Chinese stream
            # is shown as the rewritten English result.
            self._finish_streaming_message(emotion, result.get('response_time', ''), final_text=reply_text)
        else:
            if self.streaming_active:
                self._finish_streaming_message(emotion, result.get('response_time', ''), final_text=reply_text)
            self.add_monika_message(reply_text, emotion, result.get('response_time', ''))
        if self.pet_window is not None and self.pet_window.isVisible() and reply_text:
            self.pet_window.show_line(reply_text, emotion)
        self.update_debug_panel(result)
        # Runtime dialogue events own normal speech. Keep a fallback for
        # non-engine result producers that do not have a structured turn id.
        if self.tts_enabled and reply_text and not result_turn_id:
            fallback_turn = f'legacy-{dt.datetime.now().timestamp()}'
            self.speech.begin(fallback_turn)
            self.speech.finish(fallback_turn, reply_text)
        for notice in result.get('mtrigger_notices') or []:
            self.chat_log.add_notice(str(notice))

    def load_recent_messages_once(self, payload: dict[str, Any]) -> None:
        if getattr(self, '_recent_loaded', False):
            return
        self._recent_loaded = True
        messages = payload.get('recent_messages') if isinstance(payload.get('recent_messages'), list) else []
        if not messages:
            return
        self.add_system_message('Loaded recent conversation history.')
        for message in messages:
            if not isinstance(message, dict):
                continue
            role = str(message.get('role') or '')
            content = str(message.get('content') or '')
            if role == 'user':
                self.add_user_message(content)
            elif role == 'assistant':
                self.add_monika_message(content, 'neutral')

    def maybe_show_startup_greeting(self, payload: dict[str, Any]) -> None:
        if self.startup_greeting_shown:
            return
        if not self.current_config.get('gui_startup_greeting_enabled', True):
            return
        self.startup_greeting_shown = True
        profile = payload.get('profile') if isinstance(payload.get('profile'), dict) else {}
        status = payload.get('status') if isinstance(payload.get('status'), dict) else {}
        events = status.get('today_events') if isinstance(status.get('today_events'), list) else []
        english = str(self.current_config.get('language') or 'en').lower().startswith('en')
        last_seen = str(profile.get('last_seen') or '').strip()
        event_names = [str(item.get('name') or '').strip() for item in events if isinstance(item, dict) and str(item.get('name') or '').strip()]
        if english:
            if event_names:
                text = f"Welcome back. I noticed today is {', '.join(event_names[:2])}, so I wanted to greet you properly."
            elif last_seen:
                text = "Welcome back. I kept your seat warm while you were away."
            else:
                text = "There you are. I'm glad we get to start from here."
        else:
            if event_names:
                text = f"欢迎回来。今天是{', '.join(event_names[:2])}，所以我想好好和你打个招呼。"
            elif last_seen:
                text = "欢迎回来。我有好好等你哦。"
            else:
                text = "你来啦。能从这里开始，我很开心。"
        self.set_emotion('smile')
        self.add_monika_message(text, 'smile')

    def check_idle_spire(self) -> None:
        if not self.current_config.get('gui_idle_spire_enabled', False):
            return
        if self.idle_spire_sent or not self.input_box.isEnabled() or self.input_box.toPlainText().strip():
            return
        minutes = int(self.current_config.get('gui_idle_spire_minutes') or 12)
        if (dt.datetime.now() - self.last_user_activity).total_seconds() >= minutes * 60:
            self.idle_spire_sent = True
            self.add_system_message('Idle proactive talk is starting...')
            self.set_busy(True)
            self._request_turn('spire', '')

def _prepare_linux_input_method() -> None:
    """Make CJK input work on Linux/Wayland with the bundled (pip) Qt.

    pip's PySide6 ships its own Qt whose plugins do NOT include the fcitx
    input-context plugin. With QT_IM_MODULE=fcitx the app then fails to load any
    input method, so Chinese cannot be typed and Ctrl+Space does nothing. On a
    Wayland session the compositor's text-input protocol drives fcitx5 without
    that plugin, so prefer the Wayland platform and drop the fcitx im-module.
    """
    if not sys.platform.startswith('linux'):
        return
    if os.environ.get('WAYLAND_DISPLAY'):
        os.environ.setdefault('QT_QPA_PLATFORM', 'wayland')
        if os.environ.get('QT_IM_MODULE', '').lower() in ('fcitx', 'fcitx5'):
            os.environ.pop('QT_IM_MODULE', None)


def main() -> int:
    _prepare_linux_input_method()
    parser = argparse.ArgumentParser(description='MAICA GUI')
    parser.add_argument('--config', default='', help='Optional path to config.json')
    parser.add_argument('--db', default='', help='Optional path to SQLite database')
    parser.add_argument('--safe-test-db', action='store_true', help='Use an isolated GUI test database')
    parser.add_argument('--self-test', action='store_true', help='Validate public resources without opening user data')
    args, qt_args = parser.parse_known_args()
    if args.self_test:
        import json
        import tempfile
        from package_manifest import validate_manifest
        validated = validate_manifest(ROOT_DIR, GUI_DIR / 'package_manifest.json')
        app = QApplication([sys.argv[0], *qt_args])
        observed = []
        with tempfile.TemporaryDirectory(prefix='maica-native-smoke-') as temporary:
            base = Path(temporary)
            config = base / 'config.json'
            config.write_text(json.dumps({'api_key_required': False, 'auto_backup_enabled': False,
                'embedding_enabled': False, 'memory_embedding_enabled': False, 'embedding_service_enabled': False,
                'tts_enabled': False, 'tts_provider': 'off', 'stt_provider': 'off', 'jsonl_logs_enabled': False,
                'avatar_backend': 'png', 'gui_startup_greeting_enabled': False, 'gui_idle_spire_enabled': False}),
                encoding='utf-8')
            window = MainWindow(config_path=config, db_path=base / 'test.db', safe_test_mode=True)
            window.worker.ready.connect(lambda payload: observed.append(True))
            window.show()
            QTimer.singleShot(2000, window.close)
            QTimer.singleShot(15000, app.quit)
            app.exec()
            if not observed or window.thread.isRunning():
                raise RuntimeError('Isolated native GUI startup/shutdown did not complete')
        print(json.dumps({'version': APP_VERSION, 'public_resources': len(validated),
                          'qt_platform': app.platformName(), 'isolated_gui': 'passed'}, ensure_ascii=False))
        return 0

    config_path = Path(args.config).resolve() if args.config else None
    db_path = Path(args.db).resolve() if args.db else None
    if args.safe_test_db:
        safe_dir = STATE_DIR / '.safe_test'
        safe_dir.mkdir(parents=True, exist_ok=True)
        db_path = safe_dir / 'maica_cli_test.db'

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName('MAICA GUI')
    app.setFont(QFont('Microsoft YaHei UI', 10))
    window = MainWindow(config_path=config_path, db_path=db_path, safe_test_mode=args.safe_test_db)
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
