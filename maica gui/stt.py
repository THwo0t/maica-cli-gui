# -*- coding: utf-8 -*-
"""Lightweight STT adapters for the MAICA GUI."""

from __future__ import annotations

import json
import platform
import subprocess
import threading
import time
from typing import Any

from runtime_events import CancellationToken, TurnCancelled
from text_utils import config_secrets, redact_secret


def compact_stt_error(text: str, config=None) -> str:
    """Short recognition errors naming the actual credential field and provider."""
    safe = ' '.join(redact_secret(str(text or ''), *config_secrets(config)).split())
    lowered = safe.lower()
    if any(marker in lowered for marker in (
            'invalidapikey', 'invalid api-key', '401 unauthorized', 'api key is invalid')):
        settings = config if isinstance(config, dict) else {}
        field = ('tts_bailian_api_key' if not settings.get('stt_bailian_api_key')
                 and settings.get('tts_bailian_api_key') else 'stt_bailian_api_key')
        return f'Bailian STT API key is invalid or expired. Update {field} in Settings.'
    if ('websocket-client' in lowered and 'required' in lowered
            or "no module named 'websocket'" in lowered):
        return 'websocket-client is required for Bailian Paraformer STT.'
    return (safe[:217].rstrip() + '...' if len(safe) > 220 else safe) or 'Unknown STT error.'


class WindowsSpeechSTT:
    """Small Windows dictation wrapper using PowerShell and System.Speech."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def listen(self) -> dict[str, Any]:
        return self.listen_stream()

    def listen_stream(self, on_update=None, stop_event=None, cancel_token=None):
        if platform.system().lower() != 'windows':
            return {
                'ok': False,
                'text': '',
                'error': 'Windows Speech STT is only available on Windows. '
                         'Set stt_provider to off on this OS, or use a cross-platform STT.',
            }
        token = cancel_token or CancellationToken()
        stop = stop_event or threading.Event()
        if token.cancelled or stop.is_set():
            return {'ok': False, 'text': '', 'error': '', 'cancelled': True}
        timeout = int(self.config.get('stt_timeout', 8) or 8)
        timeout = max(2, min(30, timeout))
        language = str(self.config.get('stt_language') or self.config.get('language') or 'en').lower()
        culture = 'zh-CN' if language.startswith('zh') else 'en-US'
        script = (
            "Add-Type -AssemblyName System.Speech;"
            f"$culture=[System.Globalization.CultureInfo]::GetCultureInfo('{culture}');"
            "$recognizer=New-Object System.Speech.Recognition.SpeechRecognitionEngine $culture;"
            "$grammar=New-Object System.Speech.Recognition.DictationGrammar;"
            "$recognizer.LoadGrammar($grammar);"
            "$recognizer.SetInputToDefaultAudioDevice();"
            f"$result=$recognizer.Recognize([TimeSpan]::FromSeconds({timeout}));"
            "if($null -ne $result){[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;Write-Output $result.Text};"
            "$recognizer.Dispose();"
        )
        creation_flags = 0
        if hasattr(subprocess, 'CREATE_NO_WINDOW'):
            creation_flags = subprocess.CREATE_NO_WINDOW
        process = None

        def terminate():
            # The Qt cancellation callback must not wait for process cleanup.
            if process is not None and process.poll() is None:
                process.terminate()

        try:
            token.check()
            process = subprocess.Popen(
                ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                encoding='utf-8', errors='replace', creationflags=creation_flags,
            )
            token.add_cancel_callback(terminate)
            token.check()
            if on_update:
                on_update({'kind': 'listening'})
            deadline = time.monotonic() + timeout + 8
            while True:
                token.check()
                if stop.is_set():
                    return {'ok': False, 'text': '',
                            'error': 'No completed phrase was recognized before Finish.'}
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('Windows recognition timed out.')
                try:
                    stdout, stderr = process.communicate(timeout=min(.1, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
            token.check()
            if process.returncode != 0:
                raise RuntimeError((stderr or stdout or '').strip() or 'Windows recognition failed.')
            text = (stdout or '').strip()
            return {'ok': bool(text), 'text': text, 'error': '' if text else 'No speech recognized.'}
        except TurnCancelled:
            return {'ok': False, 'text': '', 'error': '', 'cancelled': True}
        except Exception as exc:
            if token.cancelled:
                return {'ok': False, 'text': '', 'error': '', 'cancelled': True}
            return {'ok': False, 'text': '', 'error': compact_stt_error(str(exc), self.config)}
        finally:
            token.remove_cancel_callback(terminate)
            if process is not None:
                terminate()
                try:
                    process.communicate(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate(timeout=1)


class DashScopeParaformerSTT:
    """Aliyun Bailian (DashScope) Paraformer real-time ASR over WebSocket.

    Cross-platform: captures the microphone with sounddevice, streams 16 kHz
    mono PCM to DashScope, and returns the recognized text. Reuses the same
    DashScope endpoint and (optionally) the same API key as Bailian CosyVoice
    TTS, so users only configure one key.
    """

    SAMPLE_RATE = 16000
    CHUNK_MS = 100

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def _api_key(self) -> str:
        # Fall back to the TTS Bailian key so a single key serves both features.
        return str(
            self.config.get('stt_bailian_api_key')
            or self.config.get('tts_bailian_api_key')
            or ''
        ).strip()

    def _language_hints(self) -> list[str]:
        language = str(self.config.get('stt_language') or self.config.get('language') or 'en').lower()
        if language.startswith('zh'):
            return ['zh']
        if language.startswith('en'):
            return ['en']
        return [language[:2]] if language else ['en']

    def listen(self) -> dict[str, Any]:
        return self.listen_stream()

    def listen_stream(self, on_update=None, stop_event=None, cancel_token=None):
        from streaming_stt import ParaformerStream
        return ParaformerStream(self).listen(on_update, stop_event, cancel_token)

    def _run_task_payload(self, task_id: str, model: str) -> dict[str, Any]:
        return {
            'header': {'action': 'run-task', 'task_id': task_id, 'streaming': 'duplex'},
            'payload': {
                'task_group': 'audio',
                'task': 'asr',
                'function': 'recognition',
                'model': model,
                'parameters': {
                    'format': 'pcm',
                    'sample_rate': self.SAMPLE_RATE,
                    'language_hints': self._language_hints(),
                    'disfluency_removal_enabled': False,
                },
                'input': {},
            },
        }

    def _finish_task_payload(self, task_id: str) -> dict[str, Any]:
        return {
            'header': {'action': 'finish-task', 'task_id': task_id, 'streaming': 'duplex'},
            'payload': {'input': {}},
        }

    def _event_name(self, frame: Any) -> str:
        if not isinstance(frame, str):
            return ''
        try:
            data = json.loads(frame)
        except Exception:
            return ''
        header = data.get('header') if isinstance(data, dict) else {}
        return str(header.get('event') or '') if isinstance(header, dict) else ''

    def _wait_for(self, ws: Any, event: str, timeout: float) -> bool:
        ws.settimeout(timeout)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            frame = ws.recv()
            name = self._event_name(frame)
            if name == event:
                return True
            if name == 'task-failed':
                raise RuntimeError(self._frame_error(frame))
        return False

    def _extract_sentence(self, frame: str) -> tuple[str, bool]:
        try:
            data = json.loads(frame)
        except Exception:
            return '', False
        output = (data.get('payload') or {}).get('output') or {}
        sentence = output.get('sentence') if isinstance(output, dict) else {}
        if not isinstance(sentence, dict):
            return '', False
        return str(sentence.get('text') or ''), bool(sentence.get('sentence_end'))

    def _frame_error(self, frame: str) -> str:
        try:
            data = json.loads(frame)
        except Exception:
            return 'Paraformer task failed.'
        header = data.get('header') if isinstance(data, dict) else {}
        if isinstance(header, dict):
            code = header.get('error_code') or ''
            message = header.get('error_message') or ''
            return f'Paraformer task failed: {code} {message}'.strip()
        return 'Paraformer task failed.'


class NullSTT:
    def listen(self) -> dict[str, Any]:
        return {'ok': False, 'text': '', 'error': 'STT provider is disabled.'}


def resolve_stt_provider(config: dict[str, Any]) -> str:
    """Resolve 'auto' (and empty) to a provider that works on this OS."""
    provider = str(config.get('stt_provider') or 'auto').lower()
    if provider in {'auto', ''}:
        # No cross-platform local STT yet, so only Windows has a usable engine.
        return 'windows_speech' if platform.system().lower() == 'windows' else 'off'
    return provider


def create_stt(config: dict[str, Any]) -> WindowsSpeechSTT | DashScopeParaformerSTT | NullSTT:
    provider = resolve_stt_provider(config)
    if provider == 'windows_speech':
        return WindowsSpeechSTT(config)
    if provider in {'bailian_paraformer', 'paraformer', 'dashscope_paraformer'}:
        return DashScopeParaformerSTT(config)
    return NullSTT()
