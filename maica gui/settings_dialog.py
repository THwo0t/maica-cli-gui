"""Extracted GUI component; shared window API remains compatible."""
from __future__ import annotations
from pathlib import Path
from typing import Any
from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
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
import threading
from gui_options import *
from avatar_mapping_dialog import AvatarMappingDialog
from live2d_model import (
    Live2DModelError,
    import_live2d_zip,
    resolve_live2d_model_source,
    validate_live2d_model,
)
from speech import available_audio_output_names
from voice_input import available_microphones

class SettingsDialog(QDialog):
    audio_devices_ready = Signal(list, str)
    input_devices_ready = Signal(list, str, str)

    def __init__(self, owner: 'MainWindow') -> None:
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle('MAICA Settings')
        self.resize(680, 560)
        self._tested_avatar_keys: set[str] = set()
        self._cached_audio_outputs: list[str] = []
        self._cached_audio_inputs: list[str] = []
        self._cached_audio_input_error = ''
        self._build_ui()
        self.audio_devices_ready.connect(self._render_audio_outputs)
        self.input_devices_ready.connect(self._render_audio_inputs)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        self.tabs = tabs

        def add_tab(title: str) -> QFormLayout:
            page = QWidget()
            page_form = QFormLayout(page)
            scroller = QScrollArea()
            scroller.setWidgetResizable(True)
            scroller.setFrameShape(QFrame.Shape.NoFrame)
            scroller.setWidget(page)
            tabs.addTab(scroller, title)
            return page_form

        self.api_base = QLineEdit()
        self.model = QLineEdit()
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText('leave blank to keep current key')
        self.llm_call_mode = QComboBox()
        self.llm_call_mode.addItems(LLM_CALL_MODES)
        self.llm_call_mode.setToolTip(
            'split: casual chat uses the main model above; agent/tool turns use the agent model below.\n'
            'unified: everything uses the main model above.'
        )
        self.agent_api_base = QLineEdit()
        self.agent_model = QLineEdit()
        self.agent_api_key = QLineEdit()
        self.agent_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.agent_api_key.setPlaceholderText('leave blank to keep current key')
        self.agent_tools_enabled = QCheckBox('Enable agent tools (let her act, not just talk)')
        self.file_tools_enabled = QCheckBox('Enable file tools (her ~/Monika space + your allow-listed files)')
        self.vision_enabled = QCheckBox('Enable screen vision (she can glance at your active window — image leaves your machine)')
        self.sandbox_root = QLineEdit()
        self.sandbox_root.setPlaceholderText('empty = ~/Monika')
        self.sandbox_allowlist = QPlainTextEdit()
        self.sandbox_allowlist.setPlaceholderText('Folders she may READ, one absolute path per line (empty = none)')
        self.sandbox_allowlist.setMaximumHeight(70)
        self.language = QComboBox()
        self.language.addItems(LANGUAGE_OPTIONS)
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.01)
        self.temperature.setDecimals(2)
        self.top_p = QDoubleSpinBox()
        self.top_p.setRange(0.0, 1.0)
        self.top_p.setSingleStep(0.01)
        self.top_p.setDecimals(2)
        self.max_tokens = QSpinBox()
        self.max_tokens.setRange(64, 8192)
        self.frequency_penalty = QDoubleSpinBox()
        self.frequency_penalty.setRange(-2.0, 2.0)
        self.frequency_penalty.setSingleStep(0.01)
        self.frequency_penalty.setDecimals(2)
        self.presence_penalty = QDoubleSpinBox()
        self.presence_penalty.setRange(-2.0, 2.0)
        self.presence_penalty.setSingleStep(0.01)
        self.presence_penalty.setDecimals(2)
        self.streaming_enabled = QCheckBox('Enable streaming when supported')
        self.response_output_mode = QComboBox()
        self.response_output_mode.addItems(RESPONSE_OUTPUT_MODES)
        self.metadata_extract_enabled = QCheckBox('Extract emotion/action metadata with a second light call')
        self.context_translation_enabled = QCheckBox('Translate cross-language memories before prompt injection')
        self.response_planner_mode = QComboBox()
        self.response_planner_mode.addItems(PLANNER_MODES)
        self.example_bank_limit = QSpinBox()
        self.example_bank_limit.setRange(0, 3)
        self.example_bank_min_score = QDoubleSpinBox()
        self.example_bank_min_score.setRange(0, 500)
        self.example_bank_min_score.setSingleStep(5)
        self.example_bank_weight = QDoubleSpinBox()
        self.example_bank_weight.setRange(0.0, 2.0)
        self.example_bank_weight.setSingleStep(0.05)
        self.example_bank_weight.setToolTip('Reference strength only, not similarity. Zero disables examples. Changes affect the next turn.')
        self.mfocus_mode = QComboBox()
        self.mfocus_mode.addItems(MODE_OPTIONS)
        self.mtrigger_mode = QComboBox()
        self.mtrigger_mode.addItems(MODE_OPTIONS)
        self.show_debug = QCheckBox('Show debug in CLI/engine logs')
        self.embedding_enabled = QCheckBox('Enable Example Bank vector retrieval')
        self.memory_embedding_enabled = QCheckBox('Enable memory vector retrieval')
        self.embedding_service_enabled = QCheckBox('Use isolated embedding process')
        self.embedding_service_autostart = QCheckBox('Auto-start embedding service in GUI')
        self.gui_disable_thread_embeddings = QCheckBox('Disable GUI thread embeddings')
        self.gui_background_mode = QComboBox()
        self.gui_background_mode.addItems(BACKGROUND_MODES)
        self.gui_layout_mode = QComboBox()
        self.gui_layout_mode.addItems(('stage', 'split'))
        self.gui_visual_theme = QComboBox()
        self.gui_visual_theme.addItems(('rose_gold', 'classic'))
        self.gui_motion_level = QComboBox()
        self.gui_motion_level.addItems(('subtle', 'reduced', 'off'))
        self.gui_romantic_effects_enabled = QCheckBox('Subtle affectionate accents')
        self.gui_seasonal_decor_enabled = QCheckBox('Seasonal room decorations')
        self.avatar_backend = QComboBox()
        self.avatar_backend.addItems(AVATAR_BACKENDS)
        self.vts_url = QLineEdit()
        self.vts_plugin_name = QLineEdit()
        self.vts_plugin_developer = QLineEdit()
        self.vts_parameter_prefix = QLineEdit()
        self.live2d_model_path = QLineEdit()
        self.live2d_model_path.setPlaceholderText('Built-in Monika (.p2lrt) — leave blank to use default')
        self.live2d_core_path = QLineEdit()
        self.live2d_core_path.setPlaceholderText('Optional — only required for Cubism 4 (.model3.json)')
        self.live2d_render_fps = QSpinBox()
        self.live2d_render_fps.setRange(15, 120)
        self.live2d_eye_tracking = QCheckBox('Enable mouse eye tracking')
        self.live2d_transparent_background = QCheckBox('Use a transparent Live2D canvas')
        self.live2d_expression_map_path = QLineEdit()
        self.avatar_status = QLabel('avatar: png')
        self.avatar_status.setObjectName('contextLabel')
        self.avatar_status.setWordWrap(True)
        self.avatar_test = QPushButton('Apply / Test avatar backend')
        self.avatar_test.clicked.connect(self._test_avatar_connection)
        self.gui_idle_spire_enabled = QCheckBox('Enable idle proactive talk')
        self.gui_idle_spire_minutes = QSpinBox()
        self.gui_idle_spire_minutes.setRange(1, 240)
        self.idle_self_actions_enabled = QCheckBox('Let her do things on her own when idle (diary/letters; needs agent + file tools)')
        self.gui_startup_greeting_enabled = QCheckBox('Show startup greeting')
        self.auto_memory_summary_enabled = QCheckBox('Enable automatic memory summaries')
        self.auto_memory_summary_turns = QSpinBox()
        self.auto_memory_summary_turns.setRange(4, 200)

        self.tts_enabled = QCheckBox('Enable TTS by default')
        self.tts_provider = QComboBox()
        self.tts_provider.addItems(TTS_PROVIDERS)
        self.tts_model = QLineEdit()
        self.tts_voice = QLineEdit()
        self.tts_format = QComboBox()
        self.tts_format.addItems(('mp3', 'wav'))
        self.tts_playback_backend = QComboBox()
        self.tts_playback_backend.addItems(TTS_PLAYBACK_BACKENDS)
        self.tts_instruction = QLineEdit()
        self.speech_streaming_enabled = QCheckBox('Synthesize safe sentences while the reply is streaming')
        self.speech_pcm_streaming_enabled = QCheckBox('Play CosyVoice PCM as audio arrives')
        self.speech_queue_behavior = QComboBox()
        self.speech_queue_behavior.addItems(('replace', 'queue', 'interrupt'))
        self.speech_max_concurrency = QSpinBox()
        self.speech_max_concurrency.setRange(1, 4)
        self.lip_sync_sensitivity = QDoubleSpinBox()
        self.lip_sync_sensitivity.setRange(0.1, 4.0)
        self.lip_sync_sensitivity.setSingleStep(0.1)
        self.audio_output_device = QComboBox()
        self.audio_output_refresh = QPushButton('Refresh')
        self.audio_output_refresh.clicked.connect(self._refresh_audio_outputs_async)
        self.stt_provider = QComboBox()
        self.stt_provider.addItems(STT_PROVIDERS)
        self.stt_language = QComboBox()
        self.stt_language.addItems(('en', 'zh'))
        self.stt_timeout = QSpinBox()
        self.stt_timeout.setRange(2, 30)
        self.audio_input_device = QComboBox()
        self.audio_input_device.setEditable(True)
        self.audio_input_refresh = QPushButton('Refresh')
        self.audio_input_refresh.clicked.connect(self._refresh_audio_inputs_async)
        self.audio_input_status = QLabel('Device discovery runs only when you press Refresh; it does not record.')
        self.audio_input_status.setWordWrap(True)
        self.audio_input_status.setTextFormat(Qt.TextFormat.PlainText)
        self.stt_auto_finish = QCheckBox('Finish after a spoken phrase becomes quiet')
        self.stt_silence_ms = QSpinBox()
        self.stt_silence_ms.setRange(200, 6000)
        self.stt_silence_ms.setSuffix(' ms')
        self.stt_energy_threshold = QDoubleSpinBox()
        self.stt_energy_threshold.setDecimals(3)
        self.stt_energy_threshold.setRange(.001, .1)
        self.stt_energy_threshold.setSingleStep(.002)
        self.stt_energy_threshold.setToolTip('Microphone RMS threshold. Increase for a noisy room; lower for a quiet voice.')
        self.capability_summary = QLabel()
        self.capability_summary.setWordWrap(True)
        self.capability_summary.setObjectName('contextLabel')
        self.capability_details = QPlainTextEdit()
        self.capability_details.setObjectName('debugPanel')
        self.capability_details.setReadOnly(True)
        self.capability_details.setMaximumHeight(260)

        # --- Model & generation ---
        model_form = add_tab('Model')
        model_form.addRow('API base', self.api_base)
        model_form.addRow('API key', self.api_key)
        model_form.addRow('Model', self.model)
        model_form.addRow('LLM call mode', self.llm_call_mode)
        model_form.addRow('Agent API base', self.agent_api_base)
        model_form.addRow('Agent API key', self.agent_api_key)
        model_form.addRow('Agent model', self.agent_model)
        model_form.addRow('Reply language', self.language)
        model_form.addRow('Temperature', self.temperature)
        model_form.addRow('Top P', self.top_p)
        model_form.addRow('Max tokens', self.max_tokens)
        model_form.addRow('Frequency penalty', self.frequency_penalty)
        model_form.addRow('Presence penalty', self.presence_penalty)
        model_form.addRow('', self.streaming_enabled)
        model_form.addRow('Response output', self.response_output_mode)

        # --- Tools, sandbox & vision ---
        tools_form = add_tab('Tools && Vision')
        tools_form.addRow('', self.agent_tools_enabled)
        tools_form.addRow('', self.file_tools_enabled)
        tools_form.addRow('', self.vision_enabled)
        sandbox_box = QWidget()
        sandbox_row = QHBoxLayout(sandbox_box)
        sandbox_row.setContentsMargins(0, 0, 0, 0)
        sandbox_row.addWidget(self.sandbox_root, 1)
        sandbox_browse = QPushButton('Browse…')
        sandbox_browse.clicked.connect(self._pick_sandbox_folder)
        sandbox_row.addWidget(sandbox_browse)
        sandbox_open = QPushButton('Open')
        sandbox_open.clicked.connect(self._open_sandbox_folder)
        sandbox_row.addWidget(sandbox_open)
        tools_form.addRow('Sandbox folder', sandbox_box)
        readable_box = QWidget()
        readable_col = QVBoxLayout(readable_box)
        readable_col.setContentsMargins(0, 0, 0, 0)
        readable_col.addWidget(self.sandbox_allowlist)
        readable_add = QPushButton('Add folder…')
        readable_add.clicked.connect(self._pick_readable_folder)
        readable_col.addWidget(readable_add)
        tools_form.addRow('Readable folders', readable_box)

        # --- Behavior & planner ---
        behavior_form = add_tab('Behavior')
        behavior_form.addRow('', self.metadata_extract_enabled)
        behavior_form.addRow('', self.context_translation_enabled)
        behavior_form.addRow('Planner mode', self.response_planner_mode)
        behavior_form.addRow('Example limit', self.example_bank_limit)
        behavior_form.addRow('Example min score', self.example_bank_min_score)
        behavior_form.addRow('Example weight', self.example_bank_weight)
        behavior_form.addRow('MFocus mode', self.mfocus_mode)
        behavior_form.addRow('MTrigger mode', self.mtrigger_mode)
        behavior_form.addRow('', self.auto_memory_summary_enabled)
        behavior_form.addRow('Summary turns', self.auto_memory_summary_turns)
        behavior_form.addRow('', self.show_debug)

        # --- Memory & embeddings ---
        memory_form = add_tab('Memory')
        memory_form.addRow('', self.embedding_enabled)
        memory_form.addRow('', self.memory_embedding_enabled)
        memory_form.addRow('', self.embedding_service_enabled)
        memory_form.addRow('', self.embedding_service_autostart)
        memory_form.addRow('Service connection', QLabel('Private instance; automatic loopback port'))
        memory_form.addRow('', self.gui_disable_thread_embeddings)

        # --- Presence & GUI ---
        gui_form = add_tab('Presence && GUI')
        gui_form.addRow('Background mode', self.gui_background_mode)
        gui_form.addRow('Layout', self.gui_layout_mode)
        gui_form.addRow('Visual theme', self.gui_visual_theme)
        gui_form.addRow('Motion', self.gui_motion_level)
        gui_form.addRow('', self.gui_romantic_effects_enabled)
        gui_form.addRow('', self.gui_seasonal_decor_enabled)
        appearance_note = QLabel('Appearance applies immediately without restarting chat, voice or the avatar.\nRain is a manual scene, not an online weather service.')
        appearance_note.setWordWrap(True)
        gui_form.addRow('', appearance_note)
        gui_form.addRow('', self.gui_idle_spire_enabled)
        gui_form.addRow('Idle minutes', self.gui_idle_spire_minutes)
        gui_form.addRow('', self.idle_self_actions_enabled)
        gui_form.addRow('', self.gui_startup_greeting_enabled)

        # --- Avatar ---
        avatar_form = add_tab('Avatar')
        avatar_form.addRow('Avatar backend', self.avatar_backend)
        model_box = QWidget()
        model_col = QVBoxLayout(model_box)
        model_col.setContentsMargins(0, 0, 0, 0)
        model_col.setSpacing(6)
        model_col.addWidget(self.live2d_model_path)
        model_row = QHBoxLayout()
        model_row.setContentsMargins(0, 0, 0, 0)
        model_builtin = QPushButton('Use Built-in')
        model_builtin.clicked.connect(self._use_builtin_live2d_model)
        model_row.addWidget(model_builtin)
        model_browse = QPushButton('Browse')
        model_browse.clicked.connect(self._pick_live2d_model)
        model_row.addWidget(model_browse)
        model_import = QPushButton('Import ZIP')
        model_import.clicked.connect(self._import_live2d_model_zip)
        model_row.addWidget(model_import)
        model_row.addStretch(1)
        model_col.addLayout(model_row)
        avatar_form.addRow('Live2D model', model_box)
        core_box = QWidget()
        core_row = QHBoxLayout(core_box)
        core_row.setContentsMargins(0, 0, 0, 0)
        core_row.addWidget(self.live2d_core_path, 1)
        core_browse = QPushButton('Browse')
        core_browse.clicked.connect(self._pick_live2d_core)
        core_row.addWidget(core_browse)
        avatar_form.addRow('Cubism Core', core_box)
        avatar_form.addRow('Render FPS', self.live2d_render_fps)
        avatar_form.addRow('', self.live2d_eye_tracking)
        avatar_form.addRow('', self.live2d_transparent_background)
        map_box = QWidget()
        map_row = QHBoxLayout(map_box)
        map_row.setContentsMargins(0, 0, 0, 0)
        map_row.addWidget(self.live2d_expression_map_path, 1)
        map_advanced = QPushButton('Advanced')
        map_advanced.clicked.connect(self._open_live2d_mapping)
        map_row.addWidget(map_advanced)
        avatar_form.addRow('Expression map', map_box)
        avatar_form.addRow('VTube Studio URL', self.vts_url)
        avatar_form.addRow('VTS plugin name', self.vts_plugin_name)
        avatar_form.addRow('VTS developer', self.vts_plugin_developer)
        avatar_form.addRow('VTS parameter prefix', self.vts_parameter_prefix)
        avatar_form.addRow('Status', self.avatar_status)
        avatar_form.addRow('', self.avatar_test)

        # --- Voice (TTS / STT) ---
        voice_form = add_tab('Voice')
        voice_form.addRow('', self.tts_enabled)
        voice_form.addRow('TTS provider', self.tts_provider)
        voice_form.addRow('Bailian model', self.tts_model)
        voice_form.addRow('Bailian voice', self.tts_voice)
        voice_form.addRow('Bailian format', self.tts_format)
        voice_form.addRow('TTS playback', self.tts_playback_backend)
        voice_form.addRow('Bailian instruction', self.tts_instruction)
        voice_form.addRow('', self.speech_streaming_enabled)
        voice_form.addRow('Streaming audio', self.speech_pcm_streaming_enabled)
        voice_form.addRow('Speech queue', self.speech_queue_behavior)
        voice_form.addRow('Synthesis workers', self.speech_max_concurrency)
        voice_form.addRow('Lip-sync sensitivity', self.lip_sync_sensitivity)
        audio_box = QWidget()
        audio_row = QHBoxLayout(audio_box)
        audio_row.setContentsMargins(0, 0, 0, 0)
        audio_row.addWidget(self.audio_output_device, 1)
        audio_row.addWidget(self.audio_output_refresh)
        voice_form.addRow('Audio output', audio_box)
        voice_form.addRow('STT provider', self.stt_provider)
        voice_form.addRow('STT language', self.stt_language)
        voice_form.addRow('STT timeout', self.stt_timeout)
        input_row = QHBoxLayout()
        input_row.addWidget(self.audio_input_device, 1)
        input_row.addWidget(self.audio_input_refresh)
        voice_form.addRow('Microphone', input_row)
        voice_form.addRow('', self.audio_input_status)
        voice_form.addRow('Automatic phrase finish', self.stt_auto_finish)
        voice_form.addRow('Silence duration', self.stt_silence_ms)
        voice_form.addRow('Voice detection threshold', self.stt_energy_threshold)

        # --- Privacy status (read-only, no main-window clutter) ---
        privacy_form = add_tab('Privacy')
        privacy_form.addRow('At a glance', self.capability_summary)
        privacy_form.addRow('Details', self.capability_details)

        layout.addWidget(tabs, 1)

        note = QLabel('The API key is masked and never displayed; type a new one to switch providers, or leave it blank to keep the current key. Other secrets (TTS/STT keys) are still edited in config.json.')
        note.setWordWrap(True)
        layout.addWidget(note)

        button_row = QHBoxLayout()
        save = QPushButton('Apply')
        close = QPushButton('Close')
        save.clicked.connect(self.save)
        close.clicked.connect(self.close)
        button_row.addStretch(1)
        button_row.addWidget(save)
        button_row.addWidget(close)
        layout.addLayout(button_row)

    def render(self, config: dict[str, Any]) -> None:
        self.api_base.setText(str(config.get('api_base') or ''))
        self.model.setText(str(config.get('model') or ''))
        # Never echo the stored secret; just signal whether one is set.
        self.api_key.setText('')
        self.api_key.setPlaceholderText(
            'current key saved — leave blank to keep'
            if config.get('api_key')
            else 'no key set — paste one to enable'
        )
        self._set_combo(self.llm_call_mode, str(config.get('llm_call_mode') or 'unified'))
        self.agent_api_base.setText(str(config.get('agent_api_base') or ''))
        self.agent_model.setText(str(config.get('agent_model') or ''))
        self.agent_api_key.setText('')
        self.agent_api_key.setPlaceholderText(
            'current key saved — leave blank to keep'
            if config.get('agent_api_key')
            else 'no key set — paste one to enable'
        )
        self.agent_tools_enabled.setChecked(bool(config.get('agent_tools_enabled', False)))
        self.file_tools_enabled.setChecked(bool(config.get('file_tools_enabled', False)))
        self.vision_enabled.setChecked(bool(config.get('vision_enabled', False)))
        self.sandbox_root.setText(str(config.get('sandbox_root') or ''))
        allow = config.get('sandbox_readonly_allowlist') or []
        self.sandbox_allowlist.setPlainText('\n'.join(str(x) for x in allow) if isinstance(allow, list) else str(allow))
        self._set_combo(self.language, str(config.get('language') or 'en'))
        self.temperature.setValue(float(config.get('temperature', 0.75)))
        self.top_p.setValue(float(config.get('top_p', 0.95)))
        self.max_tokens.setValue(int(config.get('max_tokens', 900)))
        self.frequency_penalty.setValue(float(config.get('frequency_penalty', 0.12)))
        self.presence_penalty.setValue(float(config.get('presence_penalty', 0.08)))
        self.streaming_enabled.setChecked(bool(config.get('streaming_enabled', False)))
        self._set_combo(self.response_output_mode, str(config.get('response_output_mode') or 'dual'))
        self.metadata_extract_enabled.setChecked(bool(config.get('metadata_extract_enabled', True)))
        self.context_translation_enabled.setChecked(bool(config.get('context_translation_enabled', True)))
        self._set_combo(self.response_planner_mode, str(config.get('response_planner_mode') or 'lite'))
        self.example_bank_limit.setValue(int(config.get('example_bank_limit', 3)))
        self.example_bank_min_score.setValue(float(config.get('example_bank_min_score', 150)))
        self.example_bank_weight.setValue(float(config.get('example_bank_weight', 0.65)))
        self._set_combo(self.mfocus_mode, str(config.get('mfocus_mode') or 'rule'))
        self._set_combo(self.mtrigger_mode, str(config.get('mtrigger_mode') or 'rule'))
        self.show_debug.setChecked(bool(config.get('show_debug', True)))
        self.embedding_enabled.setChecked(bool(config.get('embedding_enabled', False)))
        self.memory_embedding_enabled.setChecked(bool(config.get('memory_embedding_enabled', False)))
        self.embedding_service_enabled.setChecked(bool(config.get('embedding_service_enabled', False)))
        self.embedding_service_autostart.setChecked(bool(config.get('embedding_service_autostart', True)))
        self.gui_disable_thread_embeddings.setChecked(bool(config.get('gui_disable_thread_embeddings', True)))
        self._set_combo(self.gui_background_mode, str(config.get('gui_background_mode') or 'auto'))
        self._set_combo(self.gui_layout_mode, str(config.get('gui_layout_mode', 'stage')))
        self._set_combo(self.gui_visual_theme, str(config.get('gui_visual_theme', 'rose_gold')))
        self._set_combo(self.gui_motion_level, str(config.get('gui_motion_level', 'subtle')))
        self.gui_romantic_effects_enabled.setChecked(bool(config.get('gui_romantic_effects_enabled', True)))
        self.gui_seasonal_decor_enabled.setChecked(bool(config.get('gui_seasonal_decor_enabled', True)))
        self._set_combo(self.avatar_backend, str(config.get('avatar_backend') or 'embedded_live2d'))
        self.vts_url.setText(str(config.get('vts_url') or 'ws://127.0.0.1:8001'))
        self.vts_plugin_name.setText(str(config.get('vts_plugin_name') or 'MAICA CLI GUI'))
        self.vts_plugin_developer.setText(str(config.get('vts_plugin_developer') or 'THwo0t'))
        self.vts_parameter_prefix.setText(str(config.get('vts_parameter_prefix') or 'Maica'))
        self.live2d_model_path.setText(str(config.get('live2d_model_path') or ''))
        self.live2d_core_path.setText(str(config.get('live2d_core_path') or ''))
        self.live2d_render_fps.setValue(int(config.get('live2d_render_fps', 60)))
        self.live2d_eye_tracking.setChecked(bool(config.get('live2d_eye_tracking', True)))
        self.live2d_transparent_background.setChecked(bool(config.get('live2d_transparent_background', True)))
        self.live2d_expression_map_path.setText(str(config.get('live2d_expression_map_path') or ''))
        avatar_status = getattr(self.owner, 'avatar_status_text', lambda: 'png')
        self.avatar_status.setText(f'avatar: {avatar_status()}')
        self.gui_idle_spire_enabled.setChecked(bool(config.get('gui_idle_spire_enabled', False)))
        self.gui_idle_spire_minutes.setValue(int(config.get('gui_idle_spire_minutes', 12)))
        self.idle_self_actions_enabled.setChecked(bool(config.get('idle_self_actions_enabled', False)))
        self.gui_startup_greeting_enabled.setChecked(bool(config.get('gui_startup_greeting_enabled', True)))
        self.auto_memory_summary_enabled.setChecked(bool(config.get('auto_memory_summary_enabled', False)))
        self.auto_memory_summary_turns.setValue(int(config.get('auto_memory_summary_turns', 24)))
        self.tts_enabled.setChecked(bool(config.get('tts_enabled', False)))
        self._set_combo(self.tts_provider, str(config.get('tts_provider') or 'auto'))
        self.tts_model.setText(str(config.get('tts_bailian_model') or ''))
        self.tts_voice.setText(str(config.get('tts_bailian_voice') or ''))
        self._set_combo(self.tts_format, str(config.get('tts_bailian_format') or 'mp3'))
        self._set_combo(self.tts_playback_backend, str(config.get('tts_playback_backend') or 'auto'))
        self.tts_instruction.setText(str(config.get('tts_bailian_instruction') or ''))
        self.speech_streaming_enabled.setChecked(bool(config.get('speech_streaming_enabled', True)))
        self._set_combo(self.speech_queue_behavior, str(config.get('speech_queue_behavior') or 'replace'))
        self.speech_max_concurrency.setValue(int(config.get('speech_max_concurrency', 2)))
        self.lip_sync_sensitivity.setValue(float(config.get('lip_sync_sensitivity', 1.0)))
        self._render_audio_outputs(self._cached_audio_outputs, str(config.get('audio_output_device') or ''))
        self._set_combo(self.stt_provider, str(config.get('stt_provider') or 'auto'))
        self._set_combo(self.stt_language, str(config.get('stt_language') or config.get('language') or 'en'))
        self.stt_timeout.setValue(int(config.get('stt_timeout', 8)))
        self.speech_pcm_streaming_enabled.setChecked(bool(config.get('speech_pcm_streaming_enabled', True)))
        self._render_audio_inputs(self._cached_audio_inputs, str(config.get('audio_input_device') or ''), self._cached_audio_input_error)
        self.stt_auto_finish.setChecked(bool(config.get('stt_auto_finish', True)))
        self.stt_silence_ms.setValue(int(config.get('stt_silence_ms', 1000)))
        self.stt_energy_threshold.setValue(float(config.get('stt_energy_threshold', .012)))
        self._render_privacy_status(config)

    def _test_avatar_connection(self) -> None:
        updates = {
            'avatar_backend': self.avatar_backend.currentText(),
            'vts_url': self.vts_url.text().strip(),
            'vts_plugin_name': self.vts_plugin_name.text().strip(),
            'vts_plugin_developer': self.vts_plugin_developer.text().strip(),
            'vts_parameter_prefix': self.vts_parameter_prefix.text().strip(),
            'live2d_model_path': self.live2d_model_path.text().strip(),
            'live2d_core_path': self.live2d_core_path.text().strip(),
            'live2d_render_fps': self.live2d_render_fps.value(),
            'live2d_eye_tracking': self.live2d_eye_tracking.isChecked(),
            'live2d_transparent_background': self.live2d_transparent_background.isChecked(),
            'live2d_expression_map_path': self.live2d_expression_map_path.text().strip(),
        }
        self._tested_avatar_keys.update(updates)
        self.owner.reconnect_avatar_backend(updates, force=True)
        self.avatar_status.setText(f'avatar: {self.owner.avatar_status_text()}')

    def _use_builtin_live2d_model(self) -> None:
        self.live2d_model_path.clear()
        self._set_combo(self.avatar_backend, 'embedded_live2d')

    def _pick_live2d_model(self) -> None:
        selected, _filter = QFileDialog.getOpenFileName(
            self,
            'Select Live2D model (.p2lrt or .model3.json)',
            str(Path.home()),
            'Live2D models (*.p2lrt *.model3.json);;All files (*)',
        )
        if not selected:
            return
        report = validate_live2d_model(selected)
        if not report.ok:
            QMessageBox.warning(self, 'Invalid Live2D model', '\n'.join(report.errors[:5]))
            return
        self.live2d_model_path.setText(report.entry_point)

    def _import_live2d_model_zip(self) -> None:
        selected, _filter = QFileDialog.getOpenFileName(
            self,
            'Import Live2D model ZIP (.p2lrt or Cubism 4)',
            str(Path.home()),
            'ZIP archives (*.zip)',
        )
        if not selected:
            return
        try:
            report = import_live2d_zip(selected)
        except (OSError, Live2DModelError) as exc:
            QMessageBox.warning(self, 'Live2D import failed', str(exc))
            return
        self.live2d_model_path.setText(report.entry_point)
        QMessageBox.information(self, 'Live2D model imported', f'Imported {report.model_name}. Click Apply to use it.')

    def _pick_live2d_core(self) -> None:
        selected, _filter = QFileDialog.getOpenFileName(
            self,
            'Select Live2D Cubism Core JavaScript',
            str(Path.home()),
            'JavaScript (*.js)',
        )
        if selected:
            self.live2d_core_path.setText(selected)

    def _open_live2d_mapping(self) -> None:
        dialog = AvatarMappingDialog(
            self.live2d_expression_map_path.text().strip(),
            resolve_live2d_model_source(self.live2d_model_path.text().strip()),
            self,
        )
        dialog.saved.connect(self.live2d_expression_map_path.setText)
        dialog.exec()

    def _render_privacy_status(self, config: dict[str, Any]) -> None:
        def onoff(value: Any) -> str:
            return 'on' if bool(value) else 'off'

        allowlist = config.get('sandbox_readonly_allowlist') or []
        allow_count = len(allowlist) if isinstance(allowlist, list) else 0
        configured_root = str(config.get('sandbox_root') or '').strip()
        sandbox_root = str(
            (Path(configured_root).expanduser() if configured_root else Path.home() / 'Monika')
            .resolve(strict=False)
        )
        agent_on = bool(config.get('agent_tools_enabled', False))
        file_on = bool(config.get('file_tools_enabled', False))
        isolation = config.get('file_tools_status') or {}
        file_status = ('ready' if isolation.get('available') else 'unavailable') if file_on else 'off'
        vision_on = bool(config.get('vision_enabled', False))
        network_bits = []
        if config.get('api_base'):
            network_bits.append('chat API')
        if config.get('agent_api_base') and str(config.get('llm_call_mode') or 'unified') != 'unified':
            network_bits.append('agent API')
        if vision_on:
            network_bits.append('vision API')
        if str(config.get('avatar_backend') or 'embedded_live2d') in {'vtube_studio', 'auto'}:
            network_bits.append('local VTube Studio WebSocket')
        if config.get('tts_enabled') and str(config.get('tts_provider') or '').lower() in {'bailian_cosyvoice', 'aliyun_bailian', 'cosyvoice'}:
            network_bits.append('Bailian TTS')
        if str(config.get('stt_provider') or '').lower() in {'bailian_paraformer', 'paraformer', 'dashscope_paraformer'}:
            network_bits.append('Bailian STT')
        network_text = ', '.join(network_bits) if network_bits else 'none except local runtime'
        summary = (
            f"Agent tools {onoff(agent_on)} · file tools {file_status} · "
            f"vision {onoff(vision_on)} · readable folders {allow_count}"
        )
        details = [
            'Capabilities / Privacy',
            f"- Agent tools: {onoff(agent_on)}",
            f"- File tools: {onoff(file_on)}",
            f"- System isolation: {file_status}; {isolation.get('error', '')}",
            f"- Writable sandbox: {sandbox_root}",
            f"- Readable user folders: {allow_count} explicitly allow-listed",
            f"- Screen vision: {onoff(vision_on)} (active-window image may leave this machine when enabled)",
            f"- Network use: {network_text}",
            f"- Embedding service: {onoff(config.get('embedding_service_enabled', False))}",
            f"- Idle self-actions: {onoff(config.get('idle_self_actions_enabled', False))}",
            '',
            'Safety model:',
            '- No sudo or shell tools are exposed here.',
            '- Tools are allow-listed functions, not arbitrary commands.',
            '- User files require explicit readable-folder allow-listing.',
            '- Writes stay inside the configured Monika sandbox.',
            '- File operations require tested OS isolation; no weaker fallback is used.',
            '- Vision is opt-in and should be treated as cloud upload of the active window.',
        ]
        self.capability_summary.setText(summary)
        self.capability_details.setPlainText('\n'.join(details))

    def _pick_sandbox_folder(self) -> None:
        start = self.sandbox_root.text().strip() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, 'Choose the sandbox folder', start)
        if chosen:
            self.sandbox_root.setText(chosen)

    def _open_sandbox_folder(self) -> None:
        configured = self.sandbox_root.text().strip()
        target = (Path(configured).expanduser() if configured else Path.home() / 'Monika').resolve(strict=False)
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, 'Sandbox folder', f'Could not open the sandbox folder:\n{exc}')
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(target))):
            QMessageBox.warning(self, 'Sandbox folder', f'Could not open:\n{target}')

    def _pick_readable_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, 'Add a folder Monika may read', str(Path.home()))
        if not chosen:
            return
        current = self.sandbox_allowlist.toPlainText().strip()
        existing = {line.strip() for line in current.splitlines() if line.strip()}
        if chosen in existing:
            return
        self.sandbox_allowlist.setPlainText(f'{current}\n{chosen}'.strip() if current else chosen)

    def _set_combo(self, combo: QComboBox, value: str) -> None:
        index = combo.findText(value)
        if index < 0:
            combo.addItem(value)
            index = combo.findText(value)
        combo.setCurrentIndex(max(0, index))

    def save(self) -> None:
        updates = {
            'api_base': self.api_base.text().strip(),
            'model': self.model.text().strip(),
            'language': self.language.currentText(),
            'temperature': self.temperature.value(),
            'top_p': self.top_p.value(),
            'max_tokens': self.max_tokens.value(),
            'frequency_penalty': self.frequency_penalty.value(),
            'presence_penalty': self.presence_penalty.value(),
            'streaming_enabled': self.streaming_enabled.isChecked(),
            'response_output_mode': self.response_output_mode.currentText(),
            'metadata_extract_enabled': self.metadata_extract_enabled.isChecked(),
            'context_translation_enabled': self.context_translation_enabled.isChecked(),
            'response_planner_mode': self.response_planner_mode.currentText(),
            'example_bank_limit': self.example_bank_limit.value(),
            'example_bank_min_score': self.example_bank_min_score.value(),
            'example_bank_weight': self.example_bank_weight.value(),
            'mfocus_mode': self.mfocus_mode.currentText(),
            'mtrigger_mode': self.mtrigger_mode.currentText(),
            'show_debug': self.show_debug.isChecked(),
            'embedding_enabled': self.embedding_enabled.isChecked(),
            'memory_embedding_enabled': self.memory_embedding_enabled.isChecked(),
            'embedding_service_enabled': self.embedding_service_enabled.isChecked(),
            'embedding_service_autostart': self.embedding_service_autostart.isChecked(),
            'gui_disable_thread_embeddings': self.gui_disable_thread_embeddings.isChecked(),
            'gui_background_mode': self.gui_background_mode.currentText(),
            'gui_layout_mode': self.gui_layout_mode.currentText(),
            'gui_visual_theme': self.gui_visual_theme.currentText(),
            'gui_motion_level': self.gui_motion_level.currentText(),
            'gui_romantic_effects_enabled': self.gui_romantic_effects_enabled.isChecked(),
            'gui_seasonal_decor_enabled': self.gui_seasonal_decor_enabled.isChecked(),
            'avatar_backend': self.avatar_backend.currentText(),
            'vts_url': self.vts_url.text().strip(),
            'vts_plugin_name': self.vts_plugin_name.text().strip(),
            'vts_plugin_developer': self.vts_plugin_developer.text().strip(),
            'vts_parameter_prefix': self.vts_parameter_prefix.text().strip(),
            'live2d_model_path': self.live2d_model_path.text().strip(),
            'live2d_core_path': self.live2d_core_path.text().strip(),
            'live2d_render_fps': self.live2d_render_fps.value(),
            'live2d_eye_tracking': self.live2d_eye_tracking.isChecked(),
            'live2d_transparent_background': self.live2d_transparent_background.isChecked(),
            'live2d_expression_map_path': self.live2d_expression_map_path.text().strip(),
            'gui_idle_spire_enabled': self.gui_idle_spire_enabled.isChecked(),
            'gui_idle_spire_minutes': self.gui_idle_spire_minutes.value(),
            'idle_self_actions_enabled': self.idle_self_actions_enabled.isChecked(),
            'gui_startup_greeting_enabled': self.gui_startup_greeting_enabled.isChecked(),
            'auto_memory_summary_enabled': self.auto_memory_summary_enabled.isChecked(),
            'auto_memory_summary_turns': self.auto_memory_summary_turns.value(),
            'tts_enabled': self.tts_enabled.isChecked(),
            'tts_provider': self.tts_provider.currentText(),
            'tts_bailian_model': self.tts_model.text().strip(),
            'tts_bailian_voice': self.tts_voice.text().strip(),
            'tts_bailian_format': self.tts_format.currentText(),
            'tts_playback_backend': self.tts_playback_backend.currentText(),
            'tts_bailian_instruction': self.tts_instruction.text().strip(),
            'speech_streaming_enabled': self.speech_streaming_enabled.isChecked(),
            'speech_queue_behavior': self.speech_queue_behavior.currentText(),
            'speech_max_concurrency': self.speech_max_concurrency.value(),
            'lip_sync_sensitivity': self.lip_sync_sensitivity.value(),
            'audio_output_device': str(self.audio_output_device.currentData() or ''),
            'stt_provider': self.stt_provider.currentText(),
            'stt_language': self.stt_language.currentText(),
            'stt_timeout': self.stt_timeout.value(),
            'speech_pcm_streaming_enabled': self.speech_pcm_streaming_enabled.isChecked(),
            'audio_input_device': self._input_device(),
            'stt_auto_finish': self.stt_auto_finish.isChecked(),
            'stt_silence_ms': self.stt_silence_ms.value(),
            'stt_energy_threshold': self.stt_energy_threshold.value(),
        }
        updates['llm_call_mode'] = self.llm_call_mode.currentText()
        updates['agent_api_base'] = self.agent_api_base.text().strip()
        updates['agent_model'] = self.agent_model.text().strip()
        updates['agent_tools_enabled'] = self.agent_tools_enabled.isChecked()
        updates['file_tools_enabled'] = self.file_tools_enabled.isChecked()
        updates['vision_enabled'] = self.vision_enabled.isChecked()
        updates['sandbox_root'] = self.sandbox_root.text().strip()
        updates['sandbox_readonly_allowlist'] = [
            line.strip() for line in self.sandbox_allowlist.toPlainText().splitlines() if line.strip()
        ]
        # Only overwrite saved API keys when the user actually typed a new one;
        # a blank field keeps the existing key.
        new_key = self.api_key.text().strip()
        if new_key:
            updates['api_key'] = new_key
        new_agent_key = self.agent_api_key.text().strip()
        if new_agent_key:
            updates['agent_api_key'] = new_agent_key
        tested = set(self._tested_avatar_keys)
        self._tested_avatar_keys.clear()
        updates = {key: value for key, value in updates.items()
                   if key in tested
                   or key in {'api_key', 'agent_api_key'}
                   or getattr(self.owner, 'current_config', {}).get(key) != value}
        self.owner.config_save_requested.emit(updates)

    def _refresh_audio_outputs_async(self) -> None:
        selected = str(self.audio_output_device.currentData() or '')
        self.audio_output_refresh.setEnabled(False)
        self.audio_output_refresh.setText('Scanning...')

        def scan() -> None:
            self.audio_devices_ready.emit(available_audio_output_names(), selected)

        threading.Thread(target=scan, daemon=True, name='maica-audio-devices').start()

    def _input_device(self):
        text = self.audio_input_device.currentText()
        if text != self.audio_input_device.itemText(self.audio_input_device.currentIndex()):
            return text.strip()
        data = self.audio_input_device.currentData()
        return str(data if data is not None else text).strip()

    def _refresh_audio_inputs_async(self):
        selected = self._input_device()
        self.audio_input_refresh.setEnabled(False)
        self.audio_input_refresh.setText('Scanning...')
        def run():
            names, error = available_microphones()
            self.input_devices_ready.emit(names, selected, error)
        threading.Thread(target=run, name='maica-input-devices', daemon=True).start()

    def _render_audio_inputs(self, names, selected, error):
        self._cached_audio_inputs = list(names)
        self._cached_audio_input_error = str(error or '')
        self.audio_input_device.clear()
        self.audio_input_device.addItem('System default', '')
        for name in names:
            self.audio_input_device.addItem(name, name)
        if selected and selected not in names:
            self.audio_input_device.addItem(selected, selected)
        self.audio_input_device.setCurrentIndex(max(0, self.audio_input_device.findData(selected)))
        self.audio_input_refresh.setEnabled(True)
        self.audio_input_refresh.setText('Refresh')
        self.audio_input_status.setText(error or ('Microphone choices refreshed; no audio was recorded.'
                                                  if names else 'Press Refresh to list available microphones.'))

    def _render_audio_outputs(self, names: list[str], selected: str) -> None:
        self._cached_audio_outputs = list(names)
        self.audio_output_device.clear()
        self.audio_output_device.addItem('System default', '')
        for name in names:
            self.audio_output_device.addItem(name, name)
        if selected and selected not in names:
            suffix = 'unavailable' if names else 'saved; refresh to verify'
            self.audio_output_device.addItem(f'{selected} ({suffix})', selected)
        index = self.audio_output_device.findData(selected)
        self.audio_output_device.setCurrentIndex(max(0, index))
        self.audio_output_refresh.setEnabled(True)
        self.audio_output_refresh.setText('Refresh')


EVAL_CATEGORIES = ('greeting', 'return', 'farewell', 'love', 'hug', 'comfort', 'daily', 'memory', 'playful')
