# -*- coding: utf-8 -*-
"""Persistent GUI worker that owns MaicaEngine on a background thread."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal, Slot


ROOT_DIR = Path(__file__).resolve().parents[1]
CLI_DIR = ROOT_DIR / 'maica cli'

if str(CLI_DIR) not in sys.path:
    sys.path.insert(0, str(CLI_DIR))

from embedding_index import build_memory_vector_index, prewarm_embedding_model  # noqa: E402
from desktop_paths import CLI_DIR, ROOT_DIR, STATE_DIR
from engine import MaicaEngine  # noqa: E402
from runtime_events import CancellationToken  # noqa: E402
from mfocus import status_summary  # noqa: E402
from embedding_service_client import build_service_memory_index  # noqa: E402
from embedding_service_client import health, service_base_url
from embedding_service_runtime import EmbeddingProcess
from config_io import save_json  # noqa: E402
from data_portability import export_user_data, import_user_data, preview_user_data  # noqa: E402
from store import Store, MigrationRequired
from return_threads import snapshot as thread_snapshot, change_thread
import hmac
from text_utils import config_secrets, is_secret_key, redact_data, redact_secret  # noqa: E402


# Single source of truth for GUI-editable config: maps key -> caster. Both the
# save path (_apply_config_updates) and the snapshot path (_safe_config) derive
# from this, so a settable key is always round-tripped to the GUI (no more
# "the checkbox reverts after Save" class of bug).
_UPDATABLE_FIELDS: dict[str, Any] = {
    'api_base': str, 'api_key': str, 'model': str, 'llm_call_mode': str,
    'agent_api_base': str, 'agent_api_key': str, 'agent_model': str,
    'agent_tools_enabled': bool, 'file_tools_enabled': bool,
    'vision_enabled': bool, 'vision_model': str,
    'sandbox_root': str, 'sandbox_readonly_allowlist': list,
    'language': str, 'temperature': float, 'top_p': float, 'max_tokens': int,
    'frequency_penalty': float, 'presence_penalty': float, 'streaming_enabled': bool,
    'response_output_mode': str, 'metadata_extract_enabled': bool,
    'context_translation_enabled': bool, 'response_planner_mode': str,
    'example_bank_limit': int, 'example_bank_weight': float, 'example_bank_min_score': float,
    'mfocus_mode': str, 'mfocus_enabled': bool, 'mtrigger_mode': str, 'show_debug': bool,
    'context_translation_max_items': int, 'context_translation_max_chars': int,
    'tts_enabled': bool, 'tts_provider': str, 'tts_bailian_model': str,
    'tts_bailian_voice': str, 'tts_bailian_format': str, 'tts_playback_backend': str,
    'tts_bailian_instruction': str, 'stt_provider': str, 'stt_language': str, 'stt_timeout': int,
    'audio_input_device': str, 'stt_auto_finish': bool, 'stt_silence_ms': int,
    'stt_energy_threshold': float,
    'speech_streaming_enabled': bool, 'speech_max_concurrency': int,
    'speech_pcm_streaming_enabled': bool,
    'speech_queue_behavior': str, 'lip_sync_sensitivity': float, 'audio_output_device': str,
    'embedding_enabled': bool, 'memory_embedding_enabled': bool,
    'embedding_service_enabled': bool, 'embedding_service_autostart': bool,
    'embedding_service_host': str, 'embedding_service_port': int, 'embedding_service_timeout': int,
    'gui_disable_thread_embeddings': bool, 'gui_background_mode': str, 'gui_load_recent_messages': int,
    'gui_layout_mode': str, 'gui_visual_theme': str, 'gui_motion_level': str,
    'gui_romantic_effects_enabled': bool, 'gui_seasonal_decor_enabled': bool,
    'gui_idle_spire_enabled': bool, 'gui_idle_spire_minutes': int, 'idle_self_actions_enabled': bool,
    'gui_startup_greeting_enabled': bool, 'auto_memory_summary_enabled': bool,
    'auto_memory_summary_turns': int, 'token_stats_enabled': bool,
    'avatar_backend': str, 'vts_url': str, 'vts_plugin_name': str,
    'vts_plugin_developer': str, 'vts_auth_token': str, 'vts_parameter_prefix': str,
    'live2d_model_path': str, 'live2d_core_path': str, 'live2d_render_fps': int,
    'live2d_eye_tracking': bool, 'live2d_transparent_background': bool,
    'live2d_expression_map_path': str,
    'live2d_mouth_attack_ms': int, 'live2d_mouth_release_ms': int,
}
# Non-secret config keys the GUI shows but cannot edit (read-only display).
_EXTRA_SAFE_KEYS = {'example_bank_paths_by_language', 'example_bank_core_paths_by_language'}
_SECRET_WORDS = ('key', 'token', 'secret', 'password')


class GuiEngineWorker(QObject):
    shutdown_done = Signal()
    migration_required = Signal(dict)
    ready = Signal(dict)
    config_ready = Signal(dict)
    status = Signal(str)
    finished = Signal(dict)
    stream_started = Signal(dict)
    stream_chunk = Signal(str)
    runtime_event = Signal(dict)
    data_ready = Signal(dict)
    threads_ready = Signal(dict)
    scene_ready = Signal(dict)
    pet_action = Signal(str, str)  # (action, arg) for the desktop pet body

    def __init__(
        self,
        config_path: str | Path | None = None,
        db_path: str | Path | None = None,
        app_dir: str | Path | None = None,
    ) -> None:
        super().__init__()
        self.engine: MaicaEngine | None = None
        self.embedding_service_process: subprocess.Popen[Any] | None = None
        self.embedding_instance: EmbeddingProcess | None = None
        self.config_path = Path(config_path).resolve() if config_path else None
        self.db_path = Path(db_path).resolve() if db_path else None
        self.app_dir = Path(app_dir).resolve() if app_dir else STATE_DIR
        self._request_lock = threading.Lock()
        self._active_thread: threading.Thread | None = None
        self._active_token: CancellationToken | None = None
        self._active_turn_id = ''
        self._pending_imports: dict[str, dict] = {}
        self._closing = False

    def _safe_error_text(self, exc: Exception | str, with_traceback: bool = False) -> str:
        config = self.engine.config if self.engine is not None else {}
        text = str(exc)
        if with_traceback:
            text = f'{text}\n{traceback.format_exc()}'
        return redact_secret(text, *config_secrets(config))

    @Slot()
    def initialize(self) -> None:
        try:
            self.engine = MaicaEngine(
                config_path=self.config_path,
                db_path=self.db_path,
                app_dir=self.app_dir,
            )
            self._apply_gui_safety_overrides()
            self._register_pet_body_tools()
            self._sync_embedding_service()
            self.config_ready.emit(dict(self.engine.config))
            self.ready.emit({'ok': True, 'error': ''})
            self._prewarm_embeddings_if_needed()
        except MigrationRequired as exc:
            self.migration_required.emit({'current': exc.current, 'target': exc.target, 'message': str(exc)})
        except Exception as exc:
            self.ready.emit({'ok': False, 'error': self._safe_error_text(exc, with_traceback=True)})

    @Slot()
    def approve_migration(self) -> None:
        try:
            store = Store(self.db_path or self.app_dir / 'maica_cli.db', allow_migration=True)
            store.close()
        except Exception as exc:
            self.ready.emit({'ok': False, 'error': self._safe_error_text(exc)})
            return
        self.initialize()

    def _register_pet_body_tools(self) -> None:
        # Body tools live on the GUI's single engine; their run() (called in
        # this worker thread during the agent loop) emits pet_action, which the
        # GUI applies to the hosted pet on the UI thread. Harmless no-op when no
        # pet is open.
        if self.engine is None:
            return
        empty = {'type': 'object', 'properties': {}}

        def reg(name: str, desc: str, params: dict[str, Any], action: str, arg_key: str | None) -> None:
            def run(args: dict[str, Any], _action: str = action, _key: str = arg_key) -> dict[str, Any]:
                self.pet_action.emit(_action, str(args.get(_key) or '') if _key else '')
                return {'ok': True}
            self.engine.register_tool(name, {'type': 'function', 'function': {'name': name, 'description': desc, 'parameters': params}}, run)

        reg('set_expression', 'Change your facial expression on the desktop pet to show how you feel.',
            {'type': 'object', 'properties': {'expression': {'type': 'string', 'enum': ['neutral', 'smile', 'happy', 'gentle', 'shy', 'playful', 'thinking', 'concerned', 'sad', 'surprised']}}, 'required': ['expression']},
            'expression', 'expression')
        reg('do_gesture', 'Play a small body gesture on the desktop pet (wave, jump, pout, nod).',
            {'type': 'object', 'properties': {'gesture': {'type': 'string', 'enum': ['wave', 'jump', 'pout', 'nod']}}, 'required': ['gesture']},
            'gesture', 'gesture')
        reg('pop_to_front', "Bring your desktop pet to the front to get the user's attention.", empty, 'pop', None)
        reg('nudge', 'Give a small playful bounce on the desktop pet.', empty, 'nudge', None)

    def _apply_gui_safety_overrides(self) -> None:
        if self.engine is None:
            return
        config = self.engine.config
        config['gui_disable_thread_embeddings'] = True
        config['gui_prewarm_embeddings'] = False
        if config.get('embedding_service_enabled', False):
            self.status.emit('Embedding service mode is enabled; GUI will not load vectors in-process.')
            return
        disabled = []
        for key in ('embedding_enabled', 'memory_embedding_enabled'):
            if config.get(key):
                config[key] = False
                disabled.append(key)
        if disabled:
            self.status.emit(
                'GUI thread vector retrieval is disabled for stability. CLI can still use local vectors.'
            )

    def _embedding_service_url(self) -> str:
        return service_base_url(self.engine.config)

    def _embedding_service_health(self, timeout: float = 0.6) -> bool:
        try:
            return bool(health(self.engine.config).get('ok'))
        except Exception:
            return False

    def _sync_embedding_service(self) -> None:
        if self.engine is None:
            return
        config = self.engine.config
        if not config.get('embedding_service_enabled') or not (
            config.get('embedding_enabled') or config.get('memory_embedding_enabled')
        ):
            self._stop_embedding_service()
            return
        if self.embedding_instance is not None and self.embedding_instance.matches(self.engine.store, config):
            if self._embedding_service_health():
                return
        self._stop_embedding_service()
        if not config.get('embedding_service_autostart', True):
            self.status.emit('Embedding autostart is off; no unverified service will be reused.')
            return
        try:
            self.embedding_instance = EmbeddingProcess(self._embedding_service_command(), self.engine.store, config)
            self.embedding_service_process = self.embedding_instance.process
            self.status.emit('Authenticated embedding service is ready.')
        except Exception as exc:
            self.status.emit(self._safe_error_text(exc))

    def _embedding_service_command(self) -> list[str]:
        if getattr(sys, 'frozen', False):
            service_exe = Path(sys.executable).with_name('maica-embedding-service.exe' if sys.platform == 'win32' else 'maica-embedding-service')
            if service_exe.exists():
                return [str(service_exe)]
            raise RuntimeError('Packaged embedding service is missing; reinstall the complete bundle.')
        return [sys.executable, str(CLI_DIR / 'embedding_service.py')]

    def _stop_embedding_service(self) -> None:
        if self.embedding_instance is not None:
            self.embedding_instance.close()
            self.embedding_instance = None
            self.embedding_service_process = None
            return
        process = self.embedding_service_process
        self.embedding_service_process = None
        if process is None or process.poll() is not None:
            return
        try:
            process.terminate()
            process.wait(timeout=3)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass

    def _prewarm_embeddings_if_needed(self) -> None:
        if self.engine is None:
            return
        config = self.engine.config
        if not config.get('gui_prewarm_embeddings', False):
            return
        if not (config.get('embedding_enabled') or config.get('memory_embedding_enabled')):
            return
        self.status.emit('Loading embedding model in the background...')
        report = prewarm_embedding_model(
            config,
            quiet=bool(config.get('gui_quiet_embedding_load', True)),
        )
        if report.get('ok'):
            dim = report.get('dimension') or '?'
            self.status.emit(f'Embedding model is ready: {dim}d')
        else:
            self.status.emit(f'Embedding model prewarm failed: {report.get("error")}')

    @Slot(str, str)
    def chat(self, text: str, turn_id: str = '') -> None:
        self._start_request('chat', text, turn_id)

    @Slot(str, str)
    def creative(self, text: str, turn_id: str = '') -> None:
        self._start_request('creative', text, turn_id)

    @Slot(str, str)
    def table(self, text: str, turn_id: str = '') -> None:
        self._start_request('table', text, turn_id)

    @Slot(str, str, object)
    def chat_with_images(self, text: str, turn_id: str, images: object) -> None:
        self._start_request('chat', text, turn_id, images=images)

    @Slot(str, str, str)
    def activity_chat(self, text: str, turn_id: str, mtrigger_text: str) -> None:
        # The prompt quotes a source or wraps a note; MTrigger reads only the user's words.
        self._start_request('chat', text, turn_id, mtrigger_text=mtrigger_text)

    @Slot(str, str)
    def spire(self, hint: str, turn_id: str = '') -> None:
        self._start_request('spire', hint, turn_id)

    @Slot()
    def cancel_active(self) -> None:
        with self._request_lock:
            token = self._active_token
        if token is not None:
            token.cancel('cancelled by user')

    @Slot()
    def shutdown(self) -> None:
        self._closing = True
        self.cancel_active()
        with self._request_lock:
            request_thread = self._active_thread
        if request_thread is not None and request_thread.is_alive():
            QTimer.singleShot(100, self.shutdown)
            return
        self._stop_embedding_service()
        if self.engine is not None and (request_thread is None or not request_thread.is_alive()):
            self.engine.close()
            self.engine = None
        self.shutdown_done.emit()

    @Slot()
    def data_snapshot(self) -> None:
        self._run_data_action('snapshot')

    @Slot()
    def scene_snapshot(self) -> None:
        # Deferred during a turn; no full memory scan, model call or reward grant.
        with self._request_lock:
            if self._closing or self.engine is None:
                return
            if self._active_thread is not None and self._active_thread.is_alive():
                QTimer.singleShot(2000, self.scene_snapshot)
                return
            import datetime as dt
            from mfocus import special_events_for_today
            today = dt.date.today()
            events = special_events_for_today(self.engine.store.get_profile(), self.engine.config, today=today)
            self.scene_ready.emit({'date': today.isoformat(), 'today_events': events})

    @Slot(str, str)
    def set_profile_value(self, key: str, value: str) -> None:
        self._run_data_action('set_profile_value', key=key, value=value)

    @Slot(str, dict)
    def thread_action(self, action: str, request: dict) -> None:
        result = {'request_id': request.get('request_id'), 'action': action}
        try:
            with self._request_lock:
                if self._closing or self.engine is None:
                    raise ValueError('Wait for the local database connection before opening the shelf.')
                if self._active_thread is not None and self._active_thread.is_alive():
                    raise ValueError('Let the current reply finish before changing saved threads.')
                store = self.engine.store
                data = thread_snapshot(store) if action == 'load' else change_thread(
                    store, action, request.get('fields') or {}, request.get('expected'))
            result.update(data, ok=True)
        except Exception as exc:
            result.update(ok=False, error=self._safe_error_text(exc))
        self.threads_ready.emit(result)

    @Slot(str, str, int)
    def add_memory(self, text: str, tags: str, importance: int) -> None:
        self._run_data_action('add_memory', text=text, tags=tags, importance=importance)

    @Slot(int)
    def delete_memory(self, memory_id: int) -> None:
        self._run_data_action('delete_memory', memory_id=memory_id)

    @Slot(str, str, int)
    def add_fact(self, text: str, category: str, importance: int) -> None:
        self._run_data_action('add_fact', text=text, category=category, importance=importance)

    @Slot(int)
    def delete_fact(self, fact_id: int) -> None:
        self._run_data_action('delete_fact', fact_id=fact_id)

    @Slot(str)
    def export_debug(self, path: str) -> None:
        self._run_data_action('export_debug', path=path)

    @Slot(str)
    def export_user_data(self, path: str) -> None:
        self._run_data_action('export_user_data', path=path)

    @Slot(str, dict)
    def import_user_data(self, path: str, options: dict) -> None:
        self._run_data_action('import_user_data', path=path, options=options)

    @Slot(str)
    def preview_import(self, path: str) -> None:
        self._run_data_action('preview_import', path=path)

    @Slot()
    def summarize_memory(self) -> None:
        self._run_data_action('summarize_memory')

    @Slot(dict)
    def save_config(self, updates: dict) -> None:
        self._run_data_action('save_config', updates=updates)

    def _start_request(self, mode: str, text: str, turn_id: str = '', images: object = (),
                       mtrigger_text: str | None = None) -> None:
        if self._closing:
            return
        with self._request_lock:
            if self._active_thread is not None and self._active_thread.is_alive():
                self.finished.emit({
                    'ok': False,
                    'source': mode,
                    'turn_id': turn_id,
                    'text': '',
                    'emotion': 'concerned',
                    'action': {},
                    'mtrigger_notices': [],
                    'debug': {},
                    'error': 'The previous turn is still stopping. Please wait a moment.',
                })
                return
            token = CancellationToken()
            turn_id = turn_id or str(uuid.uuid4())
            request_thread = threading.Thread(
                target=self._run_request,
                args=(mode, text, token, turn_id, images, mtrigger_text),
                daemon=True,
                name=f'maica-{mode}-{turn_id[:8]}',
            )
            self._active_token = token
            self._active_turn_id = turn_id
            self._active_thread = request_thread
        request_thread.start()

    def _is_current_turn(self, turn_id: str) -> bool:
        with self._request_lock:
            return not self._closing and self._active_turn_id == turn_id

    def _run_request(self, mode: str, text: str, token: CancellationToken, turn_id: str, images: object = (),
                     mtrigger_text: str | None = None) -> None:
        try:
            if self.engine is None:
                self._ensure_engine()
            if mode not in {'creative', 'table'}:
                self._sync_embedding_service()
            stream_started = False

            def on_runtime_event(event: dict[str, Any]) -> None:
                nonlocal stream_started
                if not self._is_current_turn(turn_id):
                    return
                self.runtime_event.emit(event)
                if event.get('kind') == 'text.delta':
                    chunk = str((event.get('payload') or {}).get('text') or '')
                    if not stream_started:
                        stream_started = True
                        self.stream_started.emit({'source': mode, 'turn_id': turn_id})
                    if chunk:
                        self.stream_chunk.emit(chunk)

            if mode == 'spire':
                result = self.engine.spire(
                    text,
                    event_callback=on_runtime_event,
                    cancel_token=token,
                    turn_id=turn_id,
                )
            else:
                attachment_options = {'images': images} if images else {}
                if mtrigger_text is not None:
                    attachment_options['mtrigger_text'] = mtrigger_text
                if mode in {'creative', 'table'}:
                    attachment_options['purpose'] = 'creative'
                if mode == 'table':
                    attachment_options['creative_context'] = 'table'
                result = self.engine.chat(
                    text,
                    event_callback=on_runtime_event,
                    cancel_token=token,
                    turn_id=turn_id,
                    **attachment_options,
                )
            if stream_started:
                result['streamed'] = True
            if self._is_current_turn(turn_id):
                result['turn_id'] = turn_id
                self.finished.emit(result)
        except Exception as exc:
            if self._is_current_turn(turn_id):
                self.finished.emit(
                    {
                        'ok': False,
                        'source': mode,
                        'text': '',
                        'emotion': 'concerned',
                        'action': {},
                        'mtrigger_notices': [],
                        'debug': {},
                        'turn_id': turn_id,
                        'error': self._safe_error_text(exc, with_traceback=True),
                    }
                )
        finally:
            try:
                if self.engine is not None and self.engine.store is not None:
                    self.engine.store.close_current_thread()
            except Exception:
                pass
            with self._request_lock:
                if self._active_turn_id == turn_id:
                    self._active_token = None
                    self._active_turn_id = ''
                    self._active_thread = None

    def _ensure_engine(self) -> MaicaEngine:
        if self.engine is None:
            self.engine = MaicaEngine(
                config_path=self.config_path,
                db_path=self.db_path,
                app_dir=self.app_dir,
            )
            self._apply_gui_safety_overrides()
            self._sync_embedding_service()
        return self.engine

    def _run_data_action(self, action: str, **kwargs: Any) -> None:
        if action == 'save_config' and self.engine is not None:
            from presentation import APPEARANCE_DEFAULTS, appearance_config
            updates = kwargs.get('updates', {})
            changed = {key: value for key, value in updates.items()
                       if key in _UPDATABLE_FIELDS and self.engine.config.get(key) != value
                       and not (is_secret_key(key) and str(value) in ('<hidden>', '***'))}
            if not changed:
                self.data_ready.emit({'ok': True, 'action': 'save_config', 'config': {}})
                return
            if changed and set(changed) <= set(APPEARANCE_DEFAULTS):
                # Pure presentation saves never touch retrieval, the engine's turn
                # state, its database, or the speech/avatar lifecycle.
                try:
                    normalized = appearance_config({**self.engine.config, **changed})
                    snapshot = {**self.engine.config, **{key: normalized[key] for key in changed}}
                    save_json(self.engine.config_path, snapshot)
                    self.engine.config.update({key: snapshot[key] for key in changed})
                    self.data_ready.emit({'ok': True, 'action': 'save_config',
                                          'config': {key: snapshot[key] for key in changed}})
                except Exception as exc:
                    self.data_ready.emit({'ok': False, 'action': 'save_config', 'error': self._safe_error_text(exc)})
                return
        with self._request_lock:
            request_busy = self._active_thread is not None and self._active_thread.is_alive()
        if request_busy:
            self.data_ready.emit({'ok': False, 'action': action, 'error': 'A conversation turn is still running.'})
            return
        try:
            engine = self._ensure_engine()
            notice = ''
            extra: dict[str, Any] = {}
            if action == 'set_profile_value':
                key = str(kwargs.get('key') or '').strip()
                value = str(kwargs.get('value') or '').strip()
                if key:
                    if key == 'affection':
                        engine.store.set_affection(float(value or 0))
                    elif key == 'nicknames':
                        nicknames = [item.strip() for item in value.split(',') if item.strip()]
                        engine.store.set_nicknames(nicknames)
                    else:
                        engine.store.set_profile_value(key, value)
                    notice = f'Updated profile: {key}'
            elif action == 'add_memory':
                text = str(kwargs.get('text') or '').strip()
                if text:
                    memory_id = engine.store.add_memory(
                        text,
                        str(kwargs.get('tags') or '').strip(),
                        int(kwargs.get('importance') or 1),
                    )
                    notice = f'Added memory #{memory_id}'
            elif action == 'delete_memory':
                memory_id = int(kwargs.get('memory_id') or 0)
                if memory_id and engine.store.delete_memory(memory_id):
                    notice = f'Deleted memory #{memory_id}'
            elif action == 'add_fact':
                text = str(kwargs.get('text') or '').strip()
                if text:
                    fact_id = engine.store.add_fact(
                        text,
                        str(kwargs.get('category') or 'custom').strip() or 'custom',
                        'gui',
                        int(kwargs.get('importance') or 2),
                    )
                    notice = f'Added fact #{fact_id}'
            elif action == 'delete_fact':
                fact_id = int(kwargs.get('fact_id') or 0)
                if fact_id and engine.store.delete_fact(fact_id):
                    notice = f'Deleted fact #{fact_id}'
            elif action == 'export_debug':
                target = Path(str(kwargs.get('path') or '')).expanduser()
                if target:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(self._debug_payload(engine), encoding='utf-8')
                    notice = f'Exported debug info: {target}'
            elif action == 'export_user_data':
                target = Path(str(kwargs.get('path') or '')).expanduser()
                if target:
                    result = export_user_data(engine.store, target)
                    notice = f'Exported user data: {result["path"]}'
            elif action == 'preview_import':
                target = Path(str(kwargs.get('path') or '')).expanduser()
                if target:
                    result = preview_user_data(target, engine.store, all_modes=True)
                    self._pending_imports = {str(target): result}
                    extra['import_preview'] = result
                    extra['import_path'] = str(target)
                    notice = 'Import preview ready.'
            elif action == 'import_user_data':
                target = Path(str(kwargs.get('path') or '')).expanduser()
                if target:
                    options = kwargs.get('options') or {}
                    preview = self._pending_imports.get(str(target))
                    if not preview or options.get('fingerprint') != preview['fingerprint']:
                        raise ValueError('A fresh import preview is required')
                    replace = bool(options.get('replace'))
                    selected = preview.get('modes', {}).get('replace' if replace else 'merge', {'ok': True})
                    if not selected['ok']:
                        raise ValueError(selected['error'])
                    if replace:
                        expected = str(engine.config.get('database_reset_password') or '')
                        supplied = str(options.get('password') or '')
                        if not expected or not hmac.compare_digest(expected.encode('utf-8'), supplied.encode('utf-8')):
                            raise PermissionError('Incorrect database reset password; no data changed')
                    result = import_user_data(engine.store, target, replace,
                                              expected_fingerprint=preview['fingerprint'],
                                              expected_state=preview['database_state'],
                                              overwrite_profile=bool(options.get('overwrite_profile')),
                                              replacement_confirmed=bool(options.get('replacement_confirmed')))
                    self._pending_imports.clear()
                    extra['import_result'] = result
                    notice = 'Imported user data: ' + json.dumps(result, ensure_ascii=False)
            elif action == 'summarize_memory':
                result = engine.summarize_recent_memory()
                notice = 'Memory summary: ' + json.dumps(result, ensure_ascii=False)
            elif action == 'save_config':
                updates = kwargs.get('updates') if isinstance(kwargs.get('updates'), dict) else {}
                applied = self._apply_config_updates(engine, updates)
                if applied:
                    save_json(engine.config_path, engine.config)
                    self._apply_gui_safety_overrides()
                    self._sync_embedding_service()
                    notice = f'Saved config: {", ".join(applied)}'

            vector_notice = self._auto_refresh_memory_vectors(engine) if action in {'add_memory', 'delete_memory'} else ''
            if vector_notice:
                notice = f'{notice} | {vector_notice}' if notice else vector_notice

            payload = self._data_snapshot(engine)
            payload.update(extra)
            payload.update({'ok': True, 'action': action, 'notice': notice, 'error': ''})
            self.data_ready.emit(payload)
        except Exception as exc:
            self.data_ready.emit(
                {
                    'ok': False,
                    'action': action,
                    'notice': '',
                    'error': self._safe_error_text(exc, with_traceback=True),
                }
            )

    def _auto_refresh_memory_vectors(self, engine: MaicaEngine) -> str:
        config = engine.config
        if not config.get('memory_vector_auto_rebuild', True):
            return ''
        if not config.get('memory_embedding_enabled', False):
            return ''
        if not engine.store.memory_vector_dirty():
            return ''
        if config.get('embedding_service_enabled', False):
            try:
                result = build_service_memory_index(config)
                return 'Memory index maintenance queued in the authenticated service.'
            except Exception as exc:
                return f'Memory vector rebuild pending; service failed: {self._safe_error_text(exc)}'
        if config.get('gui_disable_thread_embeddings', True):
            return 'Memory vector index marked dirty. Enable embedding service or rebuild from CLI.'
        try:
            result = build_memory_vector_index(engine.store, config)
            engine.store.clear_memory_vector_dirty()
            engine.store.add_event('memory_vector_rebuilt', {'count': result.get('count'), 'mode': 'gui_worker'})
            return f'Memory vector index rebuilt ({result.get("count", 0)} memories).'
        except Exception as exc:
            return f'Memory vector rebuild pending: {self._safe_error_text(exc)}'

    def _data_snapshot(self, engine: MaicaEngine) -> dict[str, Any]:
        profile = engine.store.get_profile()
        return {
            'profile': profile,
            'nicknames': engine.store.get_nicknames(),
            'memories': [dict(row) for row in engine.store.all_memories()],
            'facts': [dict(row) for row in engine.store.search_facts('', 200)],
            'events': [dict(row) for row in engine.store.recent_events(30)],
            'summaries': [dict(row) for row in engine.store.recent_summaries(20)],
            'translation_cache_count': engine.store.translation_cache_count(),
            'recent_messages': engine.store.recent_messages(int(engine.config.get('gui_load_recent_messages', 20))),
            'status': status_summary(engine.store, engine.config),
            'token_usage': engine.store.token_usage_summary(),
            'config': self._safe_config(engine.config),
        }

    def _safe_config(self, config: dict[str, Any]) -> dict[str, Any]:
        # Every non-secret settable key is exposed (derived from the single
        # _UPDATABLE_FIELDS source), plus a few read-only display keys. Secret
        # keys are reported only as present/empty.
        public_keys = {k for k in _UPDATABLE_FIELDS if not is_secret_key(k)}
        public_keys |= _EXTRA_SAFE_KEYS
        safe: dict[str, Any] = {}
        for key, value in config.items():
            if key in public_keys:
                safe[key] = redact_data(value, *config_secrets(config))
            elif is_secret_key(key):
                safe[key] = '<hidden>' if value else ''
        if config.get('file_tools_enabled'):
            import sandbox
            bound = {**config, '_sandbox_private_paths': [str(self.db_path or self.app_dir / 'maica_cli.db'),
                                                         str(self.config_path or self.app_dir / 'config.json')]}
            try:
                safe['file_tools_status'] = sandbox.permission_info(bound)
            except (ValueError, OSError):
                safe['file_tools_status'] = {'available': False, 'error': 'Invalid sandbox configuration'}
        return safe

    def _debug_payload(self, engine: MaicaEngine) -> str:
        import json

        payload = self._data_snapshot(engine)
        return json.dumps(payload, ensure_ascii=False, indent=2, default=str)

    def _apply_config_updates(self, engine: MaicaEngine, updates: dict[str, Any]) -> list[str]:
        allowed = _UPDATABLE_FIELDS
        applied: list[str] = []
        for key, caster in allowed.items():
            if key not in updates:
                continue
            value = updates[key]
            try:
                if caster is bool:
                    if isinstance(value, str):
                        value = value.strip().lower() in {'1', 'true', 'yes', 'on'}
                    else:
                        value = bool(value)
                elif caster is int:
                    value = int(value)
                elif caster is float:
                    value = float(value)
                elif caster is list:
                    if isinstance(value, list):
                        value = [str(item).strip() for item in value if str(item).strip()]
                    else:
                        value = [part.strip() for part in str(value).split(',') if part.strip()]
                else:
                    value = str(value).strip()
            except (TypeError, ValueError):
                continue
            engine.config[key] = value
            applied.append(key)
        return applied
