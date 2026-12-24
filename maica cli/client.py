# -*- coding: utf-8 -*-
"""OpenAI-compatible Chat Completions client."""

from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Iterator

from text_utils import redact_secret
from image_attachments import MAX_REQUEST_BYTES


class IncompleteResponse(RuntimeError):
    """A draft must not be committed or retried as a completed dialogue."""


def _abort_response(response):
    # Closing a buffered reader can wait behind its in-flight read. Interrupt
    # the underlying socket first, then release the response resources.
    raw = getattr(getattr(response, 'fp', None), 'raw', None)
    connection = getattr(raw, '_sock', None)
    if connection is not None:
        try:
            connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    response.close()


class OpenAICompatibleClient:
    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.cancel_token: Any | None = None
        self.last_stream_status: dict[str, Any] = {}

    def set_cancel_token(self, token: Any | None) -> None:
        self.cancel_token = token

    def _check_cancelled(self) -> None:
        if self.cancel_token is not None:
            self.cancel_token.check()

    def endpoint(self) -> str:
        api_base = str(self.config.get("api_base") or "").rstrip("/")
        if api_base.endswith("/chat/completions"):
            return api_base
        return api_base + "/chat/completions"

    def _body(self, messages: list[dict[str, Any]], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        body = {
            "model": self.config.get("model"),
            "messages": messages,
            "temperature": float(self.config.get("temperature", 0.75)),
            "top_p": float(self.config.get("top_p", 0.95)),
            "max_tokens": int(self.config.get("max_tokens", 900)),
            "frequency_penalty": float(self.config.get("frequency_penalty", 0.12)),
            "presence_penalty": float(self.config.get("presence_penalty", 0.08)),
            "stream": False,
        }
        if overrides:
            body.update(overrides)
        return body

    def _resolve_api_key(self) -> str:
        configured = str(self.config.get("api_key") or "").strip()
        if configured:
            return configured
        if self.config.get("_allow_env_api_key", True):
            return str(os.environ.get("MAICA_CLI_API_KEY") or "").strip()
        return ""

    def _redact_secrets(self) -> tuple[str, ...]:
        return (
            self._resolve_api_key(),
            str(self.config.get("api_key") or ""),
            str(os.environ.get("MAICA_CLI_API_KEY") or ""),
        )

    def _headers(self) -> dict[str, str]:
        api_key = self._resolve_api_key()
        if not api_key and bool(self.config.get("api_key_required", True)):
            raise RuntimeError("api_key is empty. Edit config.json or set MAICA_CLI_API_KEY.")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = "Bearer " + api_key
        return headers

    @staticmethod
    def _encode_body(body: dict[str, Any]) -> bytes:
        payload = json.dumps(body, ensure_ascii=False).encode('utf-8')
        if len(payload) > MAX_REQUEST_BYTES:
            raise ValueError('Request exceeds 48 MiB. Remove an image or shorten the message.')
        return payload

    def _http_error(self, exc, body):
        has_images = any(isinstance(message.get('content'), list) and any(
            part.get('type') in {'image_url', 'file'} for part in message['content'] if isinstance(part, dict))
            for message in body.get('messages', []))
        try:
            if has_images:
                # Error bodies can echo image bytes, even without a data-URL prefix.
                # No server-supplied body from an image request enters UI or logs.
                if exc.code in {401, 403}:
                    detail = 'Image request authorization failed. Check the chat provider API key and permissions.'
                elif exc.code == 413:
                    detail = 'Image request is too large for the provider. Try fewer or smaller images.'
                elif exc.code == 429:
                    detail = 'Image request rate or quota limit reached. Please try again later.'
                else:
                    detail = ('Image request failed. Check that the selected chat model supports images '
                              'and that the provider is available. Images were not saved; reattach to retry.')
            else:
                detail = exc.read().decode('utf-8', 'replace')
                detail = redact_secret(detail, *self._redact_secrets())
        finally:
            exc.close()
        return RuntimeError(f'HTTP {exc.code}: {detail}')

    def _request(self, body: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            self.endpoint(),
            data=self._encode_body(body),
            headers=self._headers(),
            method="POST",
        )
        timeout = int(self.config.get("request_timeout", 120))
        attempts = max(1, int(self.config.get("request_retries", 3)))
        secrets = self._redact_secrets()
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                self._check_cancelled()
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    close_response = lambda: _abort_response(response)
                    if self.cancel_token is not None:
                        self.cancel_token.add_cancel_callback(close_response)
                    try:
                        payload = response.read()
                        self._check_cancelled()
                        return json.loads(payload.decode("utf-8"))
                    finally:
                        if self.cancel_token is not None:
                            self.cancel_token.remove_cancel_callback(close_response)
            except urllib.error.HTTPError as exc:
                # A real API response (4xx/5xx); do not retry — surface it.
                raise self._http_error(exc, body) from None
            except Exception as exc:
                # Transient: SSL EOF, IncompleteRead, timeout, connection reset.
                self._check_cancelled()
                last_exc = exc
                if attempt < attempts - 1:
                    time.sleep(0.8 * (attempt + 1))
        raise RuntimeError(redact_secret(f"network error after {attempts} attempts: {last_exc}", *secrets))

    def chat_with_usage(self, messages: list[dict[str, Any]], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        body = self._body(messages, overrides)
        payload = self._request(body)
        choices = payload.get('choices') if isinstance(payload, dict) else None
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        if choice.get('finish_reason') != 'stop':
            raise IncompleteResponse('Model reply is incomplete: ' + str(choice.get('finish_reason', 'missing completion status')))
        message = choice.get('message') if isinstance(choice.get('message'), dict) else {}
        return {
            "content": str(message.get("content") or '').strip(),
            "usage": payload.get("usage") if isinstance(payload.get("usage"), dict) else {},
            "model": str(payload.get("model") or body.get("model") or ""),
            "raw": payload,
            'complete': True,
            'finish_reason': choice['finish_reason'],
        }

    def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return the raw assistant message (content + any tool_calls) plus usage.

        Used by the agent loop: unlike chat_with_usage this preserves tool_calls
        and lets content be empty when the model is requesting a tool.
        """
        body = self._body(messages, overrides)
        if tools:
            body["tools"] = tools
        payload = self._request(body)
        choices = payload.get("choices") if isinstance(payload, dict) else None
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        if choice.get('finish_reason') not in {'stop', 'tool_calls'}:
            raise IncompleteResponse('Tool response is incomplete')
        return {
            "message": choice.get("message") if isinstance(choice.get("message"), dict) else {},
            "usage": payload.get("usage") if isinstance(payload.get("usage"), dict) else {},
            "model": str(payload.get("model") or body.get("model") or ""),
            'complete': True,
            'finish_reason': choice['finish_reason'],
        }

    def chat(self, messages: list[dict[str, Any]], overrides: dict[str, Any] | None = None) -> str:
        return str(self.chat_with_usage(messages, overrides).get("content") or "")

    def chat_stream(self, messages: list[dict[str, Any]], overrides: dict[str, Any] | None = None) -> Iterator[str]:
        self.last_stream_status = {'complete': False, 'finish_reason': None, 'usage': {}}
        saw_done = False
        body = self._body(messages, overrides)
        body["stream"] = True
        request = urllib.request.Request(
            self.endpoint(),
            data=self._encode_body(body),
            headers=self._headers(),
            method="POST",
        )
        try:
            self._check_cancelled()
            with urllib.request.urlopen(request, timeout=int(self.config.get("request_timeout", 120))) as response:
                close_response = lambda: _abort_response(response)
                if self.cancel_token is not None:
                    self.cancel_token.add_cancel_callback(close_response)
                try:
                    for raw_line in response:
                        self._check_cancelled()
                        line = raw_line.decode('utf-8').strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            saw_done = True
                            break
                        try:
                            payload = json.loads(data)
                        except json.JSONDecodeError:
                            raise IncompleteResponse('Malformed stream data') from None
                        if payload.get('error'):
                            raise IncompleteResponse('Provider reported a streaming error')
                        if isinstance(payload.get('usage'), dict):
                            self.last_stream_status['usage'] = payload['usage']
                        choices = payload.get("choices") if isinstance(payload, dict) else None
                        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                            continue
                        if choices[0].get('finish_reason') is not None:
                            self.last_stream_status['finish_reason'] = choices[0]['finish_reason']
                        delta = choices[0].get("delta") if isinstance(choices[0].get("delta"), dict) else {}
                        content = delta.get("content")
                        if content:
                            yield str(content)
                    self._check_cancelled()
                    if not saw_done or self.last_stream_status['finish_reason'] != 'stop':
                        raise IncompleteResponse('Stream interrupted or truncated; the draft was not saved')
                    self.last_stream_status['complete'] = True
                finally:
                    if self.cancel_token is not None:
                        self.cancel_token.remove_cancel_callback(close_response)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc, body) from None
        except Exception:
            self._check_cancelled()
            raise
