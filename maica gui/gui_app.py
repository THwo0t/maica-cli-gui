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
from PySide6.QtGui import QDesktopServices, QFont, QPixmap, QTextCursor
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
from companion_shell import CompanionShell
from presentation import PresentationController
from gui_options import *
from assets import AssetManager, normalize_emotion  # noqa: E402
from avatar_controller import AvatarController  # noqa: E402
from avatar_mapping_dialog import AvatarMappingDialog  # noqa: E402
from diagnostics import collect_report  # noqa: E402
from dialogue_controller import DialogueEventController  # noqa: E402
from engine_worker import GuiEngineWorker  # noqa: E402
from image_attachments import image_user_text
from version import VERSION as APP_VERSION
from import_preview_dialog import ImportPreviewDialog
from live2d_model import Live2DModelError, import_live2d_zip, validate_live2d_model  # noqa: E402
from runtime_settings import RuntimeSettingsController, merge_runtime_config  # noqa: E402
from speech import SpeechController, available_audio_output_names  # noqa: E402
from voice_input import VoiceInputController  # noqa: E402
from hold_to_talk import HoldToTalk
from tts import redact_secret  # noqa: E402
from product_setup import connection_hint
from pressed_page import PressedPageDialog
from reading_desk import ReadingDeskDialog, reading_prompt
from listening_desk import ListeningDeskDialog
from table_desk import TableDeskDialog
from table_dictation import TableDictationController
from draft_dictation import DraftDictationController
from quiet_company import QuietCompanyDialog
from return_threads_dialog import ReturnThreadsDialog
from language_runtime import conforms_to_language
from voice_metrics import VoiceMetrics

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




class MainWindow(QMainWindow):
    chat_requested = Signal(str, str)
    creative_requested = Signal(str, str)
    table_requested = Signal(str, str)
    image_chat_requested = Signal(str, str, object)
    activity_chat_requested = Signal(str, str, str)  # prompt, turn, the user's own words
    spire_requested = Signal(str, str)
    cancel_requested = Signal()
    shutdown_requested = Signal()
    data_snapshot_requested = Signal()
    scene_snapshot_requested = Signal()
    profile_set_requested = Signal(str, str)
    thread_storage_requested = Signal(str, dict)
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
        self.backend_ready_result: dict[str, Any] | None = None
        app_dir = Path(db_path).resolve().parent if safe_test_mode and db_path else STATE_DIR
        self.worker = GuiEngineWorker(config_path=config_path, db_path=db_path, app_dir=app_dir)
        self.worker.moveToThread(self.thread)
        self.dialogue = DialogueEventController(self)
        self.runtime_settings = RuntimeSettingsController(self)
        self.current_config = self.runtime_settings.config
        self.presentation = PresentationController(self)
        self.voice_metrics = VoiceMetrics()
        self.scene_timer = QTimer(self)
        self.scene_timer.setInterval(30_000)
        self.scene_timer.timeout.connect(self.presentation.check_clock)
        self.presentation.scene_requested.connect(self.scene_snapshot_requested)
        self.speech = SpeechController({}, self)
        self.speech.event.connect(self._handle_speech_event)
        self.speech.metrics_ready.connect(self.voice_metrics.record)
        self.voice_input = VoiceInputController({}, self)
        self.voice_input.event.connect(self._handle_voice_input_event)
        self.voice_input.finished.connect(self._handle_stt_finished)
        self.voice_input.metrics_ready.connect(self.voice_metrics.record)
        self.tts_enabled = False
        self.last_tts_error = ''
        self.voice_conversation = False
        self._voice_turn = ''
        self._voice_result_ready = False
        self._voice_audio_done = False
        self._voice_pending_text = ''
        self._held_dictation = ''
        self._voice_draft = ''
        self._voice_output_turn = ''
        self._voice_output_phase = ''
        self.voice_resume_timer = QTimer(self)
        self.voice_resume_timer.setSingleShot(True)
        self.voice_resume_timer.setInterval(350)
        self.voice_resume_timer.timeout.connect(self._resume_voice_input)
        self.data_dialog: DataManagerDialog | None = None
        self.settings_dialog: SettingsDialog | None = None
        self._pressed_pages = []
        self.reading_dialog: ReadingDeskDialog | None = None
        self.listening_dialog: ListeningDeskDialog | None = None
        self.table_dialog: TableDeskDialog | None = None
        self.table_dictation = TableDictationController(self)
        self.writing_dictation = DraftDictationController(self)
        self.reading_dictation = DraftDictationController(self)
        self.listening_dictation = DraftDictationController(self)
        self.thread_dictation = DraftDictationController(self)
        self._reading_speech_turn = ''
        self.quiet_dialog: QuietCompanyDialog | None = None
        self.return_threads_dialog: ReturnThreadsDialog | None = None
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
        self.current_emotion = 'neutral'
        self.typing_phase = 0
        self.typing_timer = QTimer(self)
        self.typing_timer.setInterval(420)
        self.typing_timer.timeout.connect(self._tick_typing)
        self.avatar_timer = QTimer(self)
        self.avatar_timer.setInterval(250)
        self.avatar_timer.timeout.connect(self._tick_avatar)

        suffix = ' · SAFE TEST DB' if self.safe_test_mode else ''
        self.setWindowTitle(f'MAICA GUI v{APP_VERSION}{suffix}')
        self.resize(1280, 800)
        self.setMinimumSize(980, 640)
        self._build_ui()
        self.presentation.changed.connect(self.root_widget.apply_state)
        self.presentation.configure(self.current_config)
        self.avatar_controller = AvatarController(
            self.assets,
            self.avatar_label,
            stack=self.avatar_stack,
            config={'avatar_backend': 'png'},
            on_status=self._handle_avatar_status,
            on_token=self._handle_vts_token,
            on_hit=self._handle_avatar_hit,
        )
        self.runtime_settings.speech_changed.connect(self._apply_speech_settings)
        self.runtime_settings.avatar_changed.connect(self._apply_avatar_settings)
        self.runtime_settings.stt_changed.connect(self._apply_stt_settings)
        self.runtime_settings.appearance_changed.connect(self._apply_appearance_settings)
        self.runtime_settings.config_changed.connect(
            lambda config, _changed: self.root_widget.set_connection_hint(connection_hint(config)))
        self.dialogue.event.connect(self._apply_runtime_event)
        self.avatar_timer.start()
        self._connect_worker()
        self.set_emotion('neutral')
        self.add_system_message('MAICA GUI started. CLI is available as a debugger.')
        if self.safe_test_mode:
            self.add_system_message('Safe test DB mode is active. Real memories/profile are not being modified.')
        # Let callers finish wiring observers before the worker can report ready.
        QTimer.singleShot(0, self._start_backend)
        self.idle_timer.start()
        self.scene_timer.start()

    def _start_backend(self) -> None:
        if not self._shutdown_started and not self.thread.isRunning():
            self.thread.start()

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
        self.worker.threads_ready.connect(self._handle_threads_ready)
        self.thread_storage_requested.connect(self.worker.thread_action)
        self.worker.scene_ready.connect(self.presentation.set_scene)
        self.scene_snapshot_requested.connect(self.worker.scene_snapshot)
        self.worker.pet_action.connect(self._apply_pet_action)
        self.chat_requested.connect(self.worker.chat)
        self.creative_requested.connect(self.worker.creative)
        self.table_requested.connect(self.worker.table)
        self.image_chat_requested.connect(self.worker.chat_with_images)
        self.activity_chat_requested.connect(self.worker.activity_chat)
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

    def _build_ui(self) -> None:
        self.root_widget = CompanionShell(self, self.assets)
        self.setCentralWidget(self.root_widget)
        for name in (
            'avatar_label', 'avatar_stack', 'status_label', 'context_label', 'chat_log',
            'input_box', 'send_button', 'spire_button', 'tts_button', 'stop_tts_button',
            'listen_button', 'data_button', 'settings_button', 'diagnostics_button',
            'eval_button', 'pet_button', 'debug_button', 'clear_button', 'debug_panel', 'image_composer',
        ):
            setattr(self, name, getattr(self.root_widget, name))
        self.root_widget.stage.avatar_resized.connect(self._refresh_avatar_geometry)
        self.chat_log.cleared.connect(self._on_chat_log_cleared)
        self.image_composer.changed.connect(self._attachments_changed)
        self.hold_to_talk = HoldToTalk(self, self.listen_button, self._begin_hold_to_talk,
                                      self._finish_hold_to_talk, self._cancel_hold_to_talk,
                                      self.listen_once)
        self.hold_to_talk.changed.connect(self._refresh_voice_status)

    def _on_chat_log_cleared(self) -> None:
        self._stream_bubble = None

    def _refresh_avatar_geometry(self):
        if self.avatar_controller is not None and not self._shutdown_started:
            self.avatar_controller.refresh()

    def eventFilter(self, watched: QObject, event: Any) -> bool:
        if watched is getattr(self, 'input_box', None) and event.type() == QEvent.Type.KeyPress:
            if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter} and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                if not self._composer_is_composing():
                    self.send_chat()
                    return True
        return super().eventFilter(watched, event)

    def _composer_is_composing(self) -> bool:
        layout = self.input_box.textCursor().block().layout()
        return bool(layout and layout.preeditAreaText())

    def keyPressEvent(self, event: Any) -> None:
        if (event.key() == Qt.Key.Key_Escape
                and event.modifiers() == Qt.KeyboardModifier.NoModifier
                and not self._composer_is_composing() and self.interrupt_interaction()):
            event.accept()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if hasattr(self, 'avatar_controller'):
            self._refresh_avatar_geometry()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, 'presentation'):
            self.presentation.set_visible(self.isVisible() and not self.isMinimized())

    def hideEvent(self, event):
        self.presentation.set_visible(False)
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.presentation.set_visible(not self.isMinimized())

    def closeEvent(self, event: Any) -> None:
        if self._shutdown_started:
            if self.thread.isRunning():
                event.ignore()
            else:
                event.accept()
            return
        if self.reading_dialog is not None and not self.reading_dialog.writing.confirmed_discard():
            event.ignore()
            return
        self._shutdown_started = True
        self.hold_to_talk.close()
        self._held_dictation = ''
        self._voice_output_turn = self._voice_output_phase = ''
        self._refresh_voice_status()
        self.image_composer.shutdown()
        if self.pet_link_server:
            self.pet_link_server.close()
        self.dialogue.close()
        self.presentation.close()
        self.root_widget.close_effects()
        self.scene_timer.stop()
        self.voice_resume_timer.stop()
        self.voice_input.close()
        if self.listening_dialog is not None:
            self.listening_dialog.music.shutdown()
            self.listening_dialog.close()
        if self.table_dialog is not None:
            self.table_dialog.close()
        self.speech.close()
        if self.reading_dialog is not None:
            self.reading_dialog.set_reading(False)
            self.reading_dialog.close()
        if self.quiet_dialog is not None:
            self.quiet_dialog.finish_interval()
            self.quiet_dialog.close()
        if self.return_threads_dialog is not None:
            self.return_threads_dialog.close()
        self.idle_timer.stop()
        self.typing_timer.stop()
        self.avatar_timer.stop()
        if self.avatar_controller is not None:
            self.avatar_controller.stop()
        if self.pet_window is not None:
            self.pet_window.close()
        if not self.thread.isRunning():
            event.accept()
            return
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
        self.root_widget.notify(redact_secret(str(text)))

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
        if self._stream_bubble is None:
            self._stream_bubble = self.chat_log.start_stream()
        try:
            self._stream_bubble.set_body(self.streaming_text)
        except RuntimeError:
            self._stream_bubble = self.chat_log.start_stream()
            self._stream_bubble.set_body(self.streaming_text)
        self.chat_log._scroll_to_bottom()

    def _handle_runtime_event(self, event: dict[str, Any]) -> None:
        """Compatibility entrypoint used by tests and external GUI adapters."""
        self.dialogue.accept(event)

    def _apply_runtime_event(self, event: dict[str, Any]) -> None:
        self.presentation.runtime(event)
        turn_id = str(event.get('turn_id') or '')
        kind = str(event.get('kind') or '')
        payload = event.get('payload') if isinstance(event.get('payload'), dict) else {}
        if kind == 'turn.started':
            if self.avatar_controller is not None:
                self.avatar_controller.cancel_text_speech()
            if self.tts_enabled and not self.dialogue.cancel_requested:
                self.speech.begin(turn_id)
            return
        if kind == 'text.delta':
            delta = str(payload.get('text') or '')
            self._handle_stream_chunk(delta)
            if self.tts_enabled and not self.dialogue.cancel_requested:
                self.speech.append_text(turn_id, delta)
            elif not self.tts_enabled and not self.dialogue.cancel_requested and self.avatar_controller is not None:
                self.avatar_controller.feed_text_speech(turn_id, delta)
        elif kind == 'dialogue.final':
            final_text = str(payload.get('text') or '')
            if self.tts_enabled and not self.dialogue.cancel_requested:
                self.speech.finish(turn_id, final_text)
            elif (
                not self.tts_enabled
                and not self.dialogue.cancel_requested
                and self.avatar_controller is not None
                and not self.streaming_text
            ):
                self.avatar_controller.feed_text_speech(turn_id, final_text)
        elif kind == 'emotion.changed':
            self.set_emotion(str(payload.get('emotion') or 'neutral'))
        elif kind == 'action.requested' and self.avatar_controller is not None:
            self.avatar_controller.play_action(payload.get('action'))
        elif kind == 'tool.started':
            self.status_label.setText(f"Monika is using {payload.get('tool', 'a tool')}...")
        elif kind == 'turn.cancelled':
            if self.avatar_controller is not None:
                self.avatar_controller.cancel_text_speech()
            self.speech.cancel('turn cancelled')
            self.send_button.setEnabled(False)
            self.send_button.setText('Stopping...')
        elif kind == 'turn.failed':
            self.speech.cancel('turn failed')
            self._stop_avatar_speaking()

    def _handle_speech_event(self, event: dict[str, Any]) -> None:
        if self._shutdown_started:
            return
        self.presentation.speech(event)
        kind = str(event.get('kind') or '')
        payload = event.get('payload') if isinstance(event.get('payload'), dict) else {}
        output_turn = str(payload.get('turn_id') or '')
        if self.listening_dialog is not None:
            self.listening_dialog.music.speech_event(event)
        reading_turn = getattr(self, '_reading_speech_turn', '')
        if reading_turn and output_turn and (
                output_turn == reading_turn and kind in {'speech.finished', 'speech.failed', 'speech.cancelled'}
                or kind == 'speech.started' and output_turn != reading_turn):
            self._reading_speech_turn = ''
            if self.reading_dialog is not None:
                self.reading_dialog.set_reading(False)
        elif reading_turn and output_turn == reading_turn and kind in {'speech.paused', 'speech.resumed'}:
            if self.reading_dialog is not None:
                paused = kind == 'speech.paused'
                self.reading_dialog.set_reading(True, paused)
                source = getattr(self.reading_dialog, 'reading_source', 'Reading')
                text = (f'{source} paused. Continue uses the same submitted text and audio; already started synthesis may continue.'
                        if paused else f'Continuing the same {source}. Edits stay in your draft.')
                self.reading_dialog.status.setText(text)
                self.reading_dialog.writing.status.setText(text)
        if kind == 'speech.started' and output_turn:
            self._voice_output_turn = output_turn
            self._voice_output_phase = 'preparing'
        elif output_turn and output_turn == self._voice_output_turn:
            if kind == 'audio.started':
                self._voice_output_phase = 'playing'
            elif kind == 'speech.paused':
                self._voice_output_phase = 'paused'
            elif kind == 'speech.resumed':
                self._voice_output_phase = 'playing' if payload.get('playing') else 'preparing'
            elif kind == 'audio.finished':
                self._voice_output_phase = 'paused' if self.speech.paused else 'preparing'
            elif kind in {'speech.finished', 'speech.failed', 'speech.cancelled'}:
                self._voice_output_turn = self._voice_output_phase = ''
        if kind == 'audio.started' or kind == 'speech.resumed' and payload.get('playing'):
            if self.avatar_controller is not None:
                self.avatar_controller.set_speaking(True)
        elif kind == 'audio.amplitude':
            if self.avatar_controller is not None:
                self.avatar_controller.set_mouth_open(float(payload.get('value') or 0.0))
        elif kind == 'audio.finished':
            if self.avatar_controller is not None:
                self.avatar_controller.set_mouth_open(0.0)
        elif kind in {'speech.finished', 'speech.cancelled', 'speech.paused'}:
            self._stop_avatar_speaking()
        elif kind == 'speech.failed':
            self._stop_avatar_speaking()
            error = redact_secret(str(payload.get('error') or 'TTS failed'))
            if error and error != self.last_tts_error:
                self.last_tts_error = error
                self.add_system_message(f'TTS error: {error}')
        if self._voice_turn and str(payload.get('turn_id') or '') == self._voice_turn:
            if kind == 'speech.finished':
                self._voice_audio_done = True
                self._maybe_resume_voice()
            elif kind in {'speech.failed', 'speech.cancelled'}:
                self._end_voice_conversation()
        if kind != 'audio.amplitude':
            self._refresh_voice_status()

    def _finish_streaming_message(self, emotion: str, response_time: Any = '', final_text: str | None = None) -> None:
        if self._stream_bubble is not None:
            # The streamed text is the raw model output; the engine may have
            # rewritten it (e.g. language enforcement) or cleaned markers, so
            # the authoritative final_text wins when provided.
            body = final_text if final_text is not None else self.streaming_text
            if body == '':
                body = '[Cancelled]'
            try:
                if body is not None:
                    self._stream_bubble.set_body(body)
                self._stream_bubble.set_meta(self._meta_text(emotion, response_time))
            except RuntimeError:
                pass
        self.streaming_active = False
        self.streaming_text = ''
        self._stream_bubble = None

    def set_busy(self, busy: bool) -> None:
        self.send_button.setEnabled(True)
        self.send_button.setText('Stop' if busy else 'Send')
        self.spire_button.setEnabled(not busy)
        self.input_box.setEnabled(not busy)
        self.image_composer.set_busy(busy)
        if not busy:
            self._attachments_changed()
        if busy:
            self.set_emotion('thinking')
            self.typing_phase = 0
            self._tick_typing()
            self.typing_timer.start()
        else:
            self.typing_timer.stop()
        self._refresh_voice_status()

    def _tick_typing(self) -> None:
        self.typing_phase = (self.typing_phase + 1) % 4
        self.status_label.setText('Monika is typing' + '·' * self.typing_phase)

    def background_for_now(self) -> QPixmap:
        mode = str(self.current_config.get('gui_background_mode') or 'auto')
        return self.assets.background_for_mode(mode, dt.datetime.now().hour)

    def refresh_background(self) -> None:
        self.presentation.check_clock()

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
        self.status_label.setText('Here with you' if not suffix else 'Here with you · ' + self.avatar_controller.backend)
        self.status_label.setToolTip(f'{self.current_emotion}{suffix}')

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
        embedded = self.avatar_controller.embedded if self.avatar_controller is not None else None
        if embedded is not None and str(getattr(embedded, '_entry_point', '')).lower().endswith('.p2lrt'):
            return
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
        previous_output = self._voice_output_turn
        self.speech.configure(config)
        if not self.speech.active_turn_id:
            self._voice_output_turn = self._voice_output_phase = ''
            if previous_output:
                self._end_voice_conversation()
        self.tts_enabled = bool(config.get('tts_enabled', False))
        self.root_widget.set_voice(self.tts_enabled)
        self.tts_button.setText('TTS: on' if self.tts_enabled else 'TTS: off')
        if not self.tts_enabled:
            self._voice_output_turn = self._voice_output_phase = ''
            self.speech.cancel('TTS disabled by settings', quiet=True)
            self._stop_avatar_speaking()
        if previous_output and not self.speech.active_turn_id and self.listening_dialog is not None:
            self.listening_dialog.music.set_focus('speech', previous_output, False)
        if self._reading_speech_turn and self.speech.active_turn_id != self._reading_speech_turn:
            self._reading_speech_turn = ''
            if self.reading_dialog is not None:
                self.reading_dialog.set_reading(False)
        self._refresh_voice_status()

    def _apply_avatar_settings(self, config: dict[str, Any], force: bool = False) -> None:
        if self.avatar_controller is None:
            return
        self.avatar_controller.configure(config, force=force)
        self.avatar_controller.set_emotion(self.current_emotion)
        self._update_avatar_status_label()

    def _apply_stt_settings(self, config: dict[str, Any]) -> None:
        if self.voice_input.config != config:
            self._end_voice_conversation()
        self.voice_input.configure(config)

    def _apply_appearance_settings(self, config: dict[str, Any]) -> None:
        self.presentation.configure(config)
        if self.table_dialog is not None:
            self.table_dialog.apply_motion(config.get('gui_motion_level', 'subtle'))

    def apply_local_appearance(self, updates: dict) -> None:
        self.runtime_settings.apply(updates)
        self.config_save_requested.emit(updates)

    def _tick_avatar(self) -> None:
        if self.avatar_controller is not None:
            self.avatar_controller.tick()

    def _stop_avatar_speaking(self) -> None:
        self.presentation.stop_audio()
        if self.avatar_controller is not None:
            self.avatar_controller.cancel_text_speech(reset_mouth=False)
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

    def _attachments_changed(self):
        if self._shutdown_started:
            return
        self.last_user_activity = dt.datetime.now()
        if self.input_box.isEnabled():
            self.send_button.setEnabled(not self.image_composer.loading)
            self.spire_button.setEnabled(not self.image_composer.loading and not self.image_composer.images)

    def send_chat(self) -> None:
        if not self.input_box.isEnabled() or self.image_composer.loading:
            return
        if self._composer_is_composing():
            self.add_system_message('Finish composing your text before sending.')
            return
        text = self.input_box.toPlainText().strip()
        if not text and not self.image_composer.images:
            return
        images = self.image_composer.take()
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.input_box.clear()
        displayed = image_user_text(text, len(images), str(self.current_config.get('language', 'en')))
        self.chat_log.add_user(displayed, images=images)
        self.set_busy(True)
        self._request_turn('chat', text, images=images)

    def _request_turn(self, source: str, text: str, images=(), *, turn_id=None, mtrigger_text=None) -> None:
        turn_id = turn_id or str(uuid.uuid4())
        reading_turn = getattr(self, '_reading_speech_turn', '')
        if reading_turn and self.speech.active_turn_id == reading_turn and self.speech.paused:
            self.stop_tts()
        self.voice_resume_timer.stop()
        self.voice_input.cancel()
        self._voice_pending_text = ''
        if self.voice_conversation:
            self._voice_turn = turn_id
            self._voice_result_ready = False
            self._voice_audio_done = not self.tts_enabled
        self.dialogue.expect(turn_id)
        self.presentation.expect(turn_id)
        if source == 'spire':
            self.spire_requested.emit(text, turn_id)
        elif source == 'creative':
            self.creative_requested.emit(text, turn_id)
        elif source == 'table':
            self.table_requested.emit(text, turn_id)
        elif images:
            self.image_chat_requested.emit(text, turn_id, images)
        elif mtrigger_text is not None:
            self.activity_chat_requested.emit(text, turn_id, mtrigger_text)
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
        self.presentation.cancel()
        self.stop_tts()
        self.cancel_requested.emit()

    def interrupt_interaction(self) -> bool:
        if self._shutdown_started:
            return False
        generating = bool(self.dialogue.active_turn_id) or not self.input_box.isEnabled()
        if not (generating or self.voice_input.busy or self.voice_conversation
                or self.speech.active_turn_id):
            return False
        self.cancel_voice_input()
        if generating:
            self.cancel_active_turn()
        else:
            self.stop_tts()
        return True

    def send_spire(self) -> None:
        if not self.input_box.isEnabled():
            return
        if self._composer_is_composing():
            self.add_system_message('Finish composing your text before starting a topic.')
            return
        if self.image_composer.images or self.image_composer.loading:
            self.add_system_message('Use Send to discuss attached images, or clear them before starting a topic.')
            return
        hint = self.input_box.toPlainText().strip()
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.input_box.clear()
        self.add_system_message('/spire is generating a proactive topic...')
        self.set_busy(True)
        self._request_turn('spire', hint)

    def _handle_ready(self, result: dict[str, Any]) -> None:
        if self._shutdown_started:
            return
        self.backend_ready_result = dict(result)
        if result.get('ok'):
            self.add_system_message('Backend engine is ready.')
            self.request_data_snapshot()
        else:
            self.add_system_message(f'Backend initialization failed: {result.get("error", "unknown error")}')

    def _handle_config_ready(self, config: dict[str, Any]) -> None:
        if self._shutdown_started:
            return
        self.runtime_settings.apply(config, force_avatar=True, force_all=True)
        provider = str(config.get('tts_provider') or 'auto')
        self.add_system_message(f'TTS provider: {provider} · {"on" if self.tts_enabled else "off"}')
        if self.settings_dialog is not None:
            self.settings_dialog.render(self.current_config)
        if config.get('gui_startup_greeting_enabled', True):
            self.add_system_message('Monika is awake. Recent history will be loaded if available.')

    def toggle_tts(self) -> None:
        self.tts_enabled = not self.tts_enabled
        self.current_config['tts_enabled'] = self.tts_enabled
        self.root_widget.set_voice(self.tts_enabled)
        self.tts_button.setText('TTS: on' if self.tts_enabled else 'TTS: off')
        if not self.tts_enabled:
            self._voice_output_turn = self._voice_output_phase = ''
            self.speech.cancel('TTS disabled')
            self._stop_avatar_speaking()
        self._refresh_voice_status()
        self.add_system_message('TTS enabled.' if self.tts_enabled else 'TTS disabled.')

    def stop_tts(self) -> None:
        self._voice_output_turn = self._voice_output_phase = ''
        self.speech.cancel('stopped by user')
        self.presentation.stop_audio()
        self._stop_avatar_speaking()
        self._refresh_voice_status()

    def listen_once(self) -> None:
        if self.voice_input.busy:
            self.voice_input.finish()
            return
        if self._held_dictation:
            self.add_system_message('Insert or discard the waiting dictation in Voice before recording again.')
            return
        self.voice_resume_timer.stop()
        self.last_user_activity = dt.datetime.now()
        self._voice_turn = ''
        self._voice_pending_text = ''
        if not self.input_box.isEnabled():
            self.cancel_active_turn()
        else:
            self.stop_tts()
        self._voice_draft = self.input_box.toPlainText()
        self.voice_input.start()

    def toggle_hold_to_talk(self, enabled: bool) -> None:
        self.hold_to_talk.set_button_mode(enabled)

    def _begin_hold_to_talk(self):
        if (self._shutdown_started or self.voice_input.busy or self._composer_is_composing()
                or self._held_dictation or not (self.backend_ready_result or {}).get('ok')):
            return None
        # Held dictation is explicit review, never permission to auto-send/resume.
        self._end_voice_conversation()
        self.last_user_activity = dt.datetime.now()
        if not self.input_box.isEnabled():
            self.cancel_active_turn()
        else:
            self.stop_tts()
        self._voice_draft = self.input_box.toPlainText()
        if self.voice_input.start(auto_finish=False):
            return self.voice_input.generation
        return None

    def _finish_hold_to_talk(self, generation):
        if self.voice_input.busy and self.voice_input.generation == generation:
            self.voice_input.finish()

    def _cancel_hold_to_talk(self, generation):
        if self.voice_input.busy and self.voice_input.generation == generation:
            self.voice_input.cancel()

    def _handle_voice_input_event(self, event: dict) -> None:
        if self._shutdown_started:
            return
        kind = event.get('kind')
        if self.listening_dialog is not None and kind != 'level':
            self.listening_dialog.music.set_focus('input', 'current-capture', self.voice_input.busy)
        if kind == 'connecting' and self.voice_input.session and self.voice_input.session.recipient:
            # Keep input focus held while narration releases its music focus,
            # before the recognizer's provider is admitted.
            self.stop_tts()
        if kind == 'level':
            self.root_widget.set_input_level(event.get('value', 0), active=(
                self.voice_input.busy and self.voice_input.phase == 'listening'))
            return
        if kind in {'idle', 'cancelled'}:
            self.hold_to_talk.retire()
        self._refresh_voice_status()

    def _refresh_voice_status(self) -> None:
        """Project owned phases into one compact line, without starting voice work."""
        finalizing = self.voice_input.busy and self.voice_input.phase == 'finalizing'
        hold = getattr(self, 'hold_to_talk', None)
        held = bool(hold and hold.held)
        self.listen_button.setText('Finishing...' if finalizing else 'Release to finish' if held
                                   else 'Finish' if self.voice_input.busy else 'Hold to talk' if hold and hold.button_mode else 'Listen')
        self.listen_button.setEnabled(not finalizing and not self._shutdown_started)
        recipient = getattr(getattr(self.voice_input, 'session', None), 'recipient', '')
        destination = next((label for name, label in (
            ('reading_dictation', 'Read question'), ('writing_dictation', 'Write fragment'),
            ('thread_dictation', 'saved-thread question'),
            ('listening_dictation', 'song thought'), ('table_dictation', 'cup thought'))
            if recipient and getattr(getattr(self, name, None), 'recipient', '') == recipient), '')
        self.listen_button.setToolTip(
            f'Finish dictation into the {destination}. Review the draft before sending.' if destination else
            'Listen or finish recording into the main chat draft.')
        self.listen_button.setAccessibleName(f'Finish dictation into {destination}' if destination else self.listen_button.text())
        text = ''
        if not self._shutdown_started:
            if self.voice_input.busy:
                text = {
                    'connecting': 'Connecting voice input...',
                    'listening': 'Listening... Press Finish when ready.',
                    'finalizing': 'Finishing recognition...',
                }.get(self.voice_input.phase, '')
                if held and self.voice_input.phase == 'listening':
                    text = 'Listening... Release F8 or the button to finish.'
                if destination:
                    text = {'connecting': f'Connecting dictation for {destination}...',
                            'listening': f'Dictating {destination}. Finish leaves a draft for review.',
                            'finalizing': f'Finishing {destination} dictation...'}.get(self.voice_input.phase, '')
                transcript = self.voice_input.transcript
                if transcript:
                    text += '  ' + transcript[-160:]
            elif self._voice_output_phase == 'playing':
                text = 'Speaking... Press Listen to interrupt.'
            elif self._voice_output_phase == 'paused':
                source = getattr(self.reading_dialog, 'reading_source', 'Reading')
                text = f'{source} paused. Continue or Stop in Read and write together; Listen replaces it.'
            elif not self.input_box.isEnabled() and (self.tts_enabled or self.voice_conversation):
                text = 'Thinking... Voice input is paused.'
            elif self._voice_output_phase == 'preparing':
                text = 'Preparing voice... Voice input is paused.'
            elif self._held_dictation:
                text = 'Dictation is waiting for review. Voice > Insert or Discard.  ' + self._held_dictation[-160:]
            elif self.voice_conversation and self.voice_resume_timer.isActive():
                text = 'Listening resumes shortly...'
        self.root_widget.set_dictation_pending(bool(self._held_dictation))
        self.root_widget.set_voice_status(text)
        self.root_widget.set_input_level(active=(not self._shutdown_started
            and self.voice_input.busy and self.voice_input.phase == 'listening'))

    def cancel_voice_input(self) -> None:
        hold = getattr(self, 'hold_to_talk', None)
        if hold:
            hold.retire()
        self._end_voice_conversation()
        self.voice_input.cancel()
        self._refresh_voice_status()

    def toggle_voice_conversation(self) -> None:
        if self.voice_conversation:
            self._end_voice_conversation()
            self.voice_input.cancel()
            return
        if (self._composer_is_composing() or self._held_dictation
                or self.input_box.toPlainText().strip() or self.image_composer.images
                or self.image_composer.loading):
            self.add_system_message('Finish composing and review any waiting dictation or draft before starting voice conversation.')
            self.root_widget.set_voice_conversation(False)
            return
        self.voice_conversation = True
        self.root_widget.set_voice_conversation(True)
        if not self.tts_enabled:
            self.toggle_tts()
        self.listen_once()

    def _end_voice_conversation(self) -> None:
        self.voice_conversation = False
        self._voice_turn = ''
        self._voice_pending_text = ''
        self.voice_resume_timer.stop()
        self.root_widget.set_voice_conversation(False)
        self._refresh_voice_status()

    def _maybe_resume_voice(self) -> None:
        if (self.voice_conversation and self._voice_result_ready and self._voice_audio_done
                and not self._shutdown_started):
            self.voice_resume_timer.start()
            self._refresh_voice_status()

    def _resume_voice_input(self) -> None:
        if not self.voice_conversation or self._shutdown_started:
            return
        if not self.input_box.isEnabled() or self.voice_input.busy:
            return
        if (self._composer_is_composing() or self._held_dictation
                or self.input_box.toPlainText().strip() or self.image_composer.images
                or self.image_composer.loading):
            self._end_voice_conversation()
            return
        self.listen_once()

    def _send_voice_pending(self) -> None:
        if (self._shutdown_started or not self._voice_pending_text or not self.voice_conversation
                or not self.input_box.isEnabled()):
            return
        expected, self._voice_pending_text = self._voice_pending_text, ''
        if (self._composer_is_composing() or self.input_box.toPlainText().strip() != expected or self.image_composer.images
                or self.image_composer.loading):
            self._end_voice_conversation()
            self.add_system_message('Your draft changed. Review it before sending.')
            return
        self.send_chat()

    def _handle_stt_finished(self, result: dict[str, Any]) -> None:
        if self._shutdown_started:
            return
        self._refresh_voice_status()
        if result.get('ok'):
            text = str(result.get('text') or '').strip()
            if not text:
                self._end_voice_conversation()
                return
            if self._composer_is_composing():
                self._held_dictation = text
                self._end_voice_conversation()
                self.add_system_message('Dictation kept for review. Finish typing, then use Voice > Insert recognized text.')
                return
            current = self.input_box.toPlainText().strip()
            self._append_dictation(text)
            if self.voice_conversation:
                if self._voice_draft.strip() or current or self.image_composer.images:
                    self._end_voice_conversation()
                    self.add_system_message('Recognition added to your draft. Review it before sending.')
                else:
                    self._voice_pending_text = text
                    self._send_voice_pending()
            self.input_box.setFocus()
        elif not result.get('cancelled'):
            self._end_voice_conversation()
            self.add_system_message(f'STT failed: {result.get("error", "unknown error")}')

    def _append_dictation(self, text: str) -> None:
        cursor = self.input_box.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.beginEditBlock()
        if not self.input_box.document().isEmpty() and not self.input_box.toPlainText().endswith('\n'):
            cursor.insertText('\n')
        cursor.insertText(text)
        cursor.endEditBlock()
        self.input_box.setTextCursor(cursor)

    def insert_recognized_text(self) -> None:
        if self._shutdown_started or not self._held_dictation:
            return
        if not self.input_box.isEnabled() or self._composer_is_composing():
            self.add_system_message('Wait for the reply and finish composing before inserting dictation.')
            return
        text, self._held_dictation = self._held_dictation, ''
        self._append_dictation(text)
        self.last_user_activity = dt.datetime.now()
        self.input_box.setFocus()
        self._refresh_voice_status()

    def discard_recognized_text(self) -> None:
        if self._shutdown_started or not self._held_dictation:
            return
        self._held_dictation = ''
        self.last_user_activity = dt.datetime.now()
        self._refresh_voice_status()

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

    def open_connection_setup(self) -> None:
        self.open_settings()
        self.settings_dialog.tabs.setCurrentIndex(0)
        self.settings_dialog.api_base.setFocus()

    def open_pressed_page(self, text=None) -> None:
        if self.streaming_active:
            self.add_system_message('Wait for the validated final reply before making a page.')
            return
        if not isinstance(text, str):
            text = self.root_widget.reply.textCursor().selectedText().replace('\u2029', '\n')
            text = text or self.root_widget.reply.toPlainText()
        if not text.strip():
            self.add_system_message('Choose a passage from a reply or History first.')
            return
        dialog = PressedPageDialog(text, self)
        self._pressed_pages.append(dialog)
        dialog.destroyed.connect(lambda: self._pressed_pages.remove(dialog))
        dialog.show()
        return dialog

    def open_eval(self) -> None:
        if self.eval_dialog is None:
            self.eval_dialog = EvalDialog(self)
        self.eval_dialog.show()
        self.eval_dialog.raise_()
        self.eval_dialog.activateWindow()

    def open_reading_desk(self) -> None:
        if self._shutdown_started:
            return
        if self.reading_dialog is None:
            self.reading_dialog = ReadingDeskDialog(self)
            self.reading_dialog.discuss_requested.connect(self.discuss_reading)
            self.reading_dialog.read_requested.connect(self.read_passage)
            self.reading_dialog.pause_requested.connect(self.toggle_reading_pause)
            self.reading_dialog.stop_requested.connect(self.stop_reading)
            self.reading_dialog.page_requested.connect(self.open_pressed_page)
            self.reading_dialog.thread_requested.connect(self.keep_reading_thread)
            reading = self.reading_dialog
            self.reading_dictation.attach(
                reading, reading.question, identity=reading.dictation_identity,
                ready=lambda: reading.tabs.currentIndex() == 0, noun='question', limit=1200,
                discard_signal=reading.discard_dictation_requested)
            reading.dictation_target_changed.connect(self.reading_dictation.target_changed)
            writing = self.reading_dialog.writing
            writing.discuss_requested.connect(self.discuss_writing)
            writing.stop_requested.connect(self.stop_writing)
            writing.read_requested.connect(self.read_passage)
            writing.pause_requested.connect(self.toggle_reading_pause)
            writing.page_requested.connect(self.export_writing_page)
            writing.keep_requested.connect(self.keep_writing_thread)
            self.writing_dictation.attach(
                writing, writing.draft, identity=writing.dictation_identity,
                ready=lambda: writing.editing is None or writing.selection_matches(),
                noun='fragment', discard_signal=writing.discard_dictation_requested)
            writing.dictation_target_changed.connect(self.writing_dictation.target_changed)
        self.reading_dialog.show()
        self.reading_dialog.raise_()
        self.reading_dialog.activateWindow()

    def open_quiet_company(self) -> None:
        if self._shutdown_started:
            return
        if self.quiet_dialog is None:
            self.quiet_dialog = QuietCompanyDialog(self)
            self.quiet_dialog.start_requested.connect(self.start_quiet_company)
            self.quiet_dialog.active_changed.connect(self._quiet_company_changed)
            self.quiet_dialog.discuss_requested.connect(self.discuss_quiet_company)
            self.quiet_dialog.stop_requested.connect(self.stop_quiet_discussion)
        self.quiet_dialog.show()
        self.quiet_dialog.raise_()
        self.quiet_dialog.activateWindow()

    def open_listening_desk(self) -> None:
        if self._shutdown_started:
            return
        if self.listening_dialog is None:
            self.listening_dialog = ListeningDeskDialog(self)
            self.listening_dialog.discuss_requested.connect(self.discuss_song)
            self.listening_dialog.stop_requested.connect(self.stop_song_discussion)
            desk = self.listening_dialog
            self.listening_dictation.attach(
                desk, desk.note, identity=desk.dictation_identity,
                ready=lambda: not desk.music.closed, noun='thought', limit=1600,
                discard_signal=desk.discard_dictation_requested)
            desk.dictation_target_changed.connect(self.listening_dictation.target_changed)
        desk = self.listening_dialog
        if self._voice_output_turn:
            desk.music.set_focus('speech', self._voice_output_turn, True)
        desk.music.set_focus('input', 'current-capture', self.voice_input.busy)
        desk.show()
        desk.raise_()
        desk.activateWindow()

    def discuss_song(self) -> None:
        desk = self.listening_dialog
        if self._shutdown_started or desk is None:
            return
        if desk.dictation_phase or desk.composing():
            desk.status.setText('Finish dictation and composing, then review the thought before sharing.')
            return
        if not self.input_box.isEnabled() or not (self.backend_ready_result or {}).get('ok'):
            desk.status.setText('Wait for the current reply or connection. Your thought stays local.')
            return
        if self._composer_is_composing():
            desk.status.setText('Finish composing your main draft first. It will be preserved.')
            return
        try:
            prompt = desk.prompt(self.current_config.get('language', 'en'))
        except ValueError as exc:
            desk.status.setText(str(exc))
            return
        thought = desk.note.canonicalText()  # MTrigger reads the thought, never the song title
        self.cancel_voice_input()
        self.stop_tts()
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.add_user_message(prompt)
        self.set_busy(True)
        turn_id = str(uuid.uuid4())
        desk.begin_discussion(turn_id)
        self._request_turn('chat', prompt, turn_id=turn_id, mtrigger_text=thought)

    def stop_song_discussion(self) -> None:
        desk = self.listening_dialog
        if not self._shutdown_started and desk and desk.turn_id and desk.turn_id == self.dialogue.active_turn_id:
            self.cancel_active_turn()

    def open_table_desk(self) -> None:
        if self._shutdown_started:
            return
        if self.table_dialog is None:
            self.table_dialog = TableDeskDialog(self)
            self.table_dialog.changed.connect(self._table_changed)
            self.table_dialog.discuss_requested.connect(self.discuss_table)
            self.table_dialog.stop_requested.connect(self.stop_table_discussion)
            self.table_dialog.page_requested.connect(self.export_table_page)
            self.table_dictation.attach(self.table_dialog)
        self.table_dialog.apply_motion(self.current_config.get('gui_motion_level', 'subtle'))
        self.table_dialog.show()
        self.table_dialog.raise_()
        self.table_dialog.activateWindow()

    def export_table_page(self, page: dict) -> None:
        dialog = self.open_pressed_page(page['excerpt'])
        if dialog is not None:
            dialog.title.setText(page['title'])
            dialog.note.setPlainText(page['note'])

    def _table_changed(self, snapshot) -> None:
        self.root_widget.stage.set_table_state(snapshot)
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False

    def discuss_table(self) -> None:
        desk = self.table_dialog
        if self._shutdown_started or desk is None:
            return
        if desk.dictation_phase:
            desk.status.setText('Finish dictation and review the thought before inviting Monika.')
            return
        if not self.input_box.isEnabled() or not (self.backend_ready_result or {}).get('ok'):
            desk.status.setText('Wait for the current reply or connection. Your thought stays local.')
            return
        if self._composer_is_composing():
            desk.status.setText('Finish composing your main draft first. It will be preserved.')
            return
        try:
            prompt = desk.prompt(self.current_config.get('language', 'en'))
        except ValueError as exc:
            desk.status.setText(str(exc))
            return
        self.cancel_voice_input()
        self.stop_tts()
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.add_user_message('At the table: ' + desk.chosen_drink + '\n' + desk.thought.toPlainText())
        self.set_busy(True)
        turn_id = str(uuid.uuid4())
        desk.begin_discussion(turn_id)
        self._request_turn('table', prompt, turn_id=turn_id)

    def stop_table_discussion(self) -> None:
        desk = self.table_dialog
        if not self._shutdown_started and desk and desk.turn_id == self.dialogue.active_turn_id and desk.turn_id:
            self.cancel_active_turn()

    def open_return_threads(self) -> None:
        if self._shutdown_started:
            return
        if self.return_threads_dialog is None:
            desk = self.return_threads_dialog = ReturnThreadsDialog(self)
            desk.storage_requested.connect(self.thread_storage_requested)
            desk.discuss_requested.connect(self.discuss_return_thread)
            desk.stop_requested.connect(self.stop_return_thread)
            desk.write_requested.connect(self.restore_writing_page)
            self.thread_dictation.attach(
                desk, desk.question, identity=desk.dictation_identity,
                ready=desk.dictation_ready, noun='question', limit=1200,
                discard_signal=desk.discard_dictation_requested)
            desk.dictation_target_changed.connect(self.thread_dictation.target_changed)
        desk = self.return_threads_dialog
        desk.show()
        desk.raise_()
        desk.activateWindow()
        if desk.state is None:
            desk.request_storage('load')

    def keep_reading_thread(self, passage: str, note: str, title: str) -> None:
        self.open_return_threads()
        desk = self.return_threads_dialog
        if desk is not None:
            if desk.pending:
                # The load callback does not replace the editor; prefilling stays local.
                desk.pending_prefill = (passage, note, title)
            else:
                desk.new_thread(passage, note, title)

    def _handle_threads_ready(self, result: dict) -> None:
        desk = self.return_threads_dialog
        if self._shutdown_started or desk is None:
            return
        owned = bool(desk.pending and result.get('request_id') == desk.pending)
        receipt = desk.pending_writing_receipt if owned else None
        desk.accept_storage(result)
        if owned and result.get('action') == 'save' and self.reading_dialog:
            self.reading_dialog.writing.accept_save(result, receipt)
        writing_prefill = desk.pending_writing_prefill
        if owned and writing_prefill and result.get('action') == 'load':
            desk.pending_writing_prefill = None
            if result.get('ok'):
                self.keep_writing_thread(writing_prefill)
            elif self.reading_dialog:
                self.reading_dialog.writing.status.setText(desk.status.text())
        prefill = getattr(desk, 'pending_prefill', None)
        if prefill and not desk.pending:
            desk.pending_prefill = None
            desk.new_thread(*prefill)

    def discuss_return_thread(self) -> None:
        desk = self.return_threads_dialog
        if self._shutdown_started or desk is None:
            return
        if not self.input_box.isEnabled() or not (self.backend_ready_result or {}).get('ok'):
            desk.status.setText('Wait for the current reply or connection. Your saved thread is unchanged.')
            return
        if self._composer_is_composing():
            desk.status.setText('Finish composing your main draft before continuing. It will be preserved.')
            return
        try:
            prompt = desk.prompt(self.current_config.get('language', 'en'))
        except ValueError as exc:
            desk.status.setText(str(exc))
            return
        question = desk.question.canonicalText()  # not the saved original or note
        self.cancel_voice_input()
        self.stop_tts()
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.add_user_message(prompt)
        self.set_busy(True)
        turn_id = str(uuid.uuid4())
        desk.begin_discussion(turn_id)
        self._request_turn('creative' if desk.work is not None else 'chat', prompt, turn_id=turn_id,
                           mtrigger_text=question)

    def keep_writing_thread(self, item: dict) -> None:
        self.open_return_threads()
        desk = self.return_threads_dialog
        if desk is not None:
            if desk.pending_action == 'load':
                desk.pending_writing_prefill = item
            elif not desk.prepare_writing_save(item) and self.reading_dialog:
                self.reading_dialog.writing.status.setText(
                    'Not saved. Finish the shelf operation or review its changes; your page is unchanged.')

    def restore_writing_page(self, item: dict) -> None:
        self.open_reading_desk()
        if self.reading_dialog.writing.restore(item, self.return_threads_dialog.state):
            self.reading_dialog.tabs.setCurrentWidget(self.reading_dialog.writing)

    def export_writing_page(self, text: str) -> None:
        dialog = self.open_pressed_page(text)
        if dialog is not None:
            writing = self.reading_dialog.writing
            dialog.title.setText(writing.title.text())
            dialog.exported.connect(writing.mark_saved)

    def discuss_writing(self) -> None:
        if self._shutdown_started or self.reading_dialog is None:
            return
        writing = self.reading_dialog.writing
        if not self.input_box.isEnabled() or not (self.backend_ready_result or {}).get('ok'):
            writing.status.setText('Wait for the current reply or connection before inviting Monika.')
            return
        if self._composer_is_composing():
            writing.status.setText('Finish composing your main chat draft first. It will be preserved.')
            return
        try:
            prompt = writing.prompt(self.current_config.get('language', 'en'))
        except ValueError as exc:
            writing.status.setText(str(exc))
            return
        self.cancel_voice_input()
        self.stop_tts()
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.add_user_message(prompt)
        self.set_busy(True)
        turn_id = str(uuid.uuid4())
        writing.begin_discussion(turn_id)
        self._request_turn('creative', prompt, turn_id=turn_id)

    def stop_writing(self) -> None:
        if self._shutdown_started or self.reading_dialog is None:
            return
        writing = self.reading_dialog.writing
        if writing.turn_id and writing.turn_id == self.dialogue.active_turn_id:
            self.cancel_active_turn()
        elif writing.reading:
            self.stop_reading()

    def stop_return_thread(self) -> None:
        desk = self.return_threads_dialog
        if not self._shutdown_started and desk and desk.turn_id and desk.turn_id == self.dialogue.active_turn_id:
            self.cancel_active_turn()

    def start_quiet_company(self, activity: str) -> None:
        if self._shutdown_started or self.quiet_dialog is None:
            return
        if self.dialogue.active_turn_id:
            self.quiet_dialog.status.setText('Let the current reply finish, or stop it before starting quiet time.')
            return
        self.cancel_voice_input()
        self.stop_tts()
        self.quiet_dialog.begin_interval(activity)

    def _quiet_company_changed(self, active: bool) -> None:
        if self._shutdown_started:
            return
        self.root_widget.set_quiet_company(active)
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False

    def discuss_quiet_company(self) -> None:
        desk = self.quiet_dialog
        if self._shutdown_started or desk is None:
            return
        if not self.input_box.isEnabled() or not (self.backend_ready_result or {}).get('ok'):
            desk.status.setText('Wait for the current reply or connection before sharing. Your note stays local.')
            return
        if self._composer_is_composing():
            desk.status.setText('Finish composing your main draft before sharing. It will be preserved.')
            return
        try:
            prompt = desk.prompt(self.current_config.get('language', 'en'))
        except ValueError as exc:
            desk.status.setText(str(exc))
            return
        account = desk.reflection.toPlainText()  # not the activity label or the envelope
        desk.finish_interval()
        self.cancel_voice_input()
        self.stop_tts()
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.add_user_message(prompt)
        self.set_busy(True)
        turn_id = str(uuid.uuid4())
        desk.begin_discussion(turn_id)
        self._request_turn('chat', prompt, turn_id=turn_id, mtrigger_text=account)

    def stop_quiet_discussion(self) -> None:
        if (not self._shutdown_started and self.quiet_dialog is not None
                and self.quiet_dialog.turn_id and self.quiet_dialog.turn_id == self.dialogue.active_turn_id):
            self.cancel_active_turn()

    def discuss_reading(self, passage: str, question: str, title: str) -> None:
        if self._shutdown_started or not self.reading_dialog:
            return
        desk = self.reading_dialog
        if desk.dictation_phase or desk.composing() or desk.tabs.currentIndex() != 0:
            desk.status.setText('Finish dictation and composing, then review the question in Read before asking.')
            return
        if not self.input_box.isEnabled() or not (self.backend_ready_result or {}).get('ok'):
            self.reading_dialog.status.setText('Wait for the current reply or connection before asking.')
            return
        if self._composer_is_composing():
            self.reading_dialog.status.setText('Finish composing your main chat draft before asking. It will be preserved.')
            return
        try:
            prompt = reading_prompt(passage, question, title, self.current_config.get('language', 'en'))
        except ValueError as exc:
            desk.status.setText(str(exc))
            return
        self.cancel_voice_input()
        self.stop_tts()
        self.last_user_activity = dt.datetime.now()
        self.idle_spire_sent = False
        self.add_user_message(prompt)
        self.set_busy(True)
        turn_id = str(uuid.uuid4())
        self.reading_dialog.begin_discussion(turn_id)
        self._request_turn('chat', prompt, turn_id=turn_id, mtrigger_text=question)

    def read_passage(self, passage: str) -> None:
        if self._shutdown_started or not self.reading_dialog:
            return
        status = (self.reading_dialog.writing.status if self.reading_dialog.tabs.currentWidget() is self.reading_dialog.writing
                  else self.reading_dialog.status)
        if not self.input_box.isEnabled():
            status.setText('Wait for the current reply before reading aloud.')
            return
        if not self.tts_enabled:
            status.setText('Enable voice in the Voice menu first, then choose Read passage.')
            return
        if not conforms_to_language(passage, str(self.current_config.get('language', 'en'))):
            status.setText('Choose a Reply language matching this passage before reading aloud.')
            return
        self.cancel_voice_input()
        self.stop_tts()
        self.last_user_activity = dt.datetime.now()
        self._reading_speech_turn = 'reading-' + str(uuid.uuid4())
        source = 'Write page' if self.reading_dialog.tabs.currentWidget() is self.reading_dialog.writing else 'Read passage'
        self.reading_dialog.set_reading(True, source=source)
        status.setText('Reading with your existing voice. Speech skips annotations; the source is unchanged.')
        self.speech.begin(self._reading_speech_turn)
        self.speech.finish(self._reading_speech_turn, passage)

    def toggle_reading_pause(self) -> None:
        turn_id = self._reading_speech_turn
        if (self._shutdown_started or not self.tts_enabled or not self.reading_dialog
                or not self.reading_dialog.isVisible() or not turn_id.startswith('reading-')
                or self.speech.active_turn_id != turn_id):
            return
        self.last_user_activity = dt.datetime.now()
        if self.speech.paused:
            self.speech.resume(turn_id)
        else:
            self.speech.pause(turn_id)

    def stop_reading(self) -> None:
        if self._shutdown_started:
            return
        if self.reading_dialog and self.reading_dialog.turn_id == self.dialogue.active_turn_id and self.reading_dialog.turn_id:
            self.cancel_active_turn()
        elif self._reading_speech_turn and self.speech.active_turn_id == self._reading_speech_turn:
            self.stop_tts()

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
            report['voice_timing'] = self.voice_metrics.snapshot()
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
            self.runtime_settings.apply(config)
        if payload.get('action') == 'save_config':
            self.add_system_message('Settings applied. New chat requests will use the updated options.')
            if self.settings_dialog is not None:
                self.settings_dialog.render(self.current_config)
        if self.data_dialog is not None and 'profile' in payload:
            self.data_dialog.render(payload)
        if payload.get('action') == 'preview_import':
            self.confirm_import_preview(payload)
        if payload.get('action') == 'import_user_data' and self.return_threads_dialog is not None:
            self.return_threads_dialog.invalidate_dictation(storage_changed=True)
            self.return_threads_dialog.request_storage('load')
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
        self.presentation.set_scene({'date': now.date().isoformat(), 'today_events': events})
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
        if self.reading_dialog is not None:
            self.reading_dialog.accept_result(result)
            self.reading_dialog.writing.accept_result(result)
        if self.quiet_dialog is not None:
            self.quiet_dialog.accept_result(result)
        if self.listening_dialog is not None:
            self.listening_dialog.accept_result(result)
        if self.table_dialog is not None:
            self.table_dialog.accept_result(result)
        if self.return_threads_dialog is not None:
            self.return_threads_dialog.accept_result(result)
        self.presentation.finish_result(result)
        self.set_busy(False)
        if self._voice_pending_text:
            QTimer.singleShot(0, self._send_voice_pending)
        self.last_user_activity = dt.datetime.now()
        if result.get('cancelled'):
            if result_turn_id == self._voice_turn:
                self._end_voice_conversation()
            if self.streaming_active:
                self._finish_streaming_message('neutral', final_text='')
            self.add_system_message('Request cancelled.')
            self.set_emotion('neutral')
            return
        if not result.get('ok'):
            if result_turn_id == self._voice_turn:
                self._end_voice_conversation()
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
        if self.streaming_active:
            # Replace the live-streamed raw text with the engine's final reply
            # (language-enforced / cleaned), so e.g. a first-turn Chinese stream
            # is shown as the rewritten English result.
            self._finish_streaming_message(emotion, result.get('response_time', ''), final_text=reply_text)
        else:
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
            self.add_system_message(str(notice))
        if result_turn_id == self._voice_turn:
            self._voice_result_ready = True
            self._maybe_resume_voice()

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
        if self.startup_greeting_shown or (self.quiet_dialog is not None and self.quiet_dialog.active):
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
        if (self.idle_spire_sent or not self.input_box.isEnabled() or self.input_box.toPlainText().strip()
                or self._composer_is_composing() or self._held_dictation
                or self.image_composer.images or self.image_composer.loading
                or (self.reading_dialog is not None and self.reading_dialog.isVisible())
                or (self.listening_dialog is not None and self.listening_dialog.isVisible())
                or (self.table_dialog is not None and self.table_dialog.isVisible())
                or (self.return_threads_dialog is not None and self.return_threads_dialog.isVisible())
                or (self.quiet_dialog is not None and self.quiet_dialog.active)
                or self.voice_conversation or self.voice_input.busy):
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
        with tempfile.TemporaryDirectory(prefix='maica-native-smoke-') as temporary:
            base = Path(temporary)
            config = base / 'config.json'
            config.write_text(json.dumps({'api_key_required': False, 'auto_backup_enabled': False,
                'embedding_enabled': False, 'memory_embedding_enabled': False, 'embedding_service_enabled': False,
                'tts_enabled': False, 'tts_provider': 'off', 'stt_provider': 'off', 'jsonl_logs_enabled': False,
                'avatar_backend': 'png', 'gui_startup_greeting_enabled': False, 'gui_idle_spire_enabled': False}),
                encoding='utf-8')
            window = MainWindow(config_path=config, db_path=base / 'test.db', safe_test_mode=True)
            timed_out = []

            def close_when_ready():
                result = window.backend_ready_result
                if result is not None and (not result.get('ok') or getattr(window, '_recent_loaded', False)):
                    window.close()

            def startup_timeout():
                timed_out.append(True)
                window.close()

            readiness_timer = QTimer(window)
            readiness_timer.setInterval(20)
            readiness_timer.timeout.connect(close_when_ready)
            readiness_timer.start()
            deadline_timer = QTimer(window)
            deadline_timer.setSingleShot(True)
            deadline_timer.timeout.connect(startup_timeout)
            deadline_timer.start(15_000)
            window.show()
            app.exec()
            readiness_timer.stop()
            deadline_timer.stop()
            if (timed_out or not (window.backend_ready_result or {}).get('ok')
                    or not getattr(window, '_recent_loaded', False) or window.thread.isRunning()):
                raise RuntimeError('Isolated native GUI startup/history/shutdown did not complete')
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
