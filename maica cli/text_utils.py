# -*- coding: utf-8 -*-
"""Shared UTF-8-safe text helpers."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


MOJIBAKE_MARKERS = (
    '浣犳',
    '鑾',
    '濂',
    '鏄',
    '绋',
    '锛',
    '瘂',
)


def split_query_tokens(text: str) -> list[str]:
    """Split mixed Chinese/English text into search-friendly tokens."""
    tokens: list[str] = []
    for part in re.findall(r'[a-z0-9_]+|[\u4e00-\u9fff]+', str(text or '').lower()):
        if re.fullmatch(r'[\u4e00-\u9fff]+', part):
            if len(part) == 1:
                tokens.append(part)
            else:
                tokens.extend(part[index:index + 2] for index in range(len(part) - 1))
        elif len(part) >= 2:
            tokens.append(part)
    return tokens


def contains_cjk(text: str) -> bool:
    return any('\u4e00' <= char <= '\u9fff' for char in str(text or ''))


def cjk_ratio(text: str) -> float:
    chars = [char for char in str(text or '') if not char.isspace()]
    if not chars:
        return 0.0
    return sum(1 for char in chars if '\u4e00' <= char <= '\u9fff') / len(chars)


def redact_secret(text: str, *secrets: str) -> str:
    """Remove API keys and bearer tokens before text reaches UI/log output."""
    out = str(text or '')
    # Providers may echo rejected multimodal requests in their error responses.
    out = re.sub(r'data:image/[^;,\s]+;base64,[A-Za-z0-9+/=]+', '[image data redacted]', out, flags=re.I)
    for secret in secrets:
        secret = str(secret or '').strip()
        if secret:
            out = out.replace(secret, '***')
    out = re.sub(r'(?i)(authorization\s*:\s*bearer\s+)\S+', r'\1***', out)
    out = re.sub(r'(?i)(bearer)\s+\S+', r'\1 ***', out)
    out = re.sub(r'(?i)(sk-)[A-Za-z0-9._\-]{6,}', r'\1***', out)
    out = re.sub(r'\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]+', '***', out)
    out = re.sub(r'''(?ix)(["']?(?:[a-z0-9_]*api[_-]?key|[a-z0-9_]*(?:token|secret|password))["']?\s*[=:]\s*)("[^"\r\n]*"|'[^'\r\n]*'|[^\s,;}]+)''', r'\1***', out)
    out = re.sub(r'(?i)((?:api[_-]?key|access[_-]?token|refresh[_-]?token|secret|password)\s*[=:]\s*)[A-Za-z0-9._\-]{6,}', r'\1***', out)
    return out


def is_secret_key(key: str) -> bool:
    return bool(re.search(r'(?:^|_)(?:key|token|secret|password|authorization|credential)$|api_?key$', str(key), re.I))


def _collect_config_secrets(config: Any, values: list[str]) -> None:
    if isinstance(config, dict):
        for key, value in config.items():
            if is_secret_key(key) and isinstance(value, str) and value:
                values.append(value)
            elif isinstance(value, (dict, list)):
                _collect_config_secrets(value, values)
    elif isinstance(config, list):
        for value in config:
            _collect_config_secrets(value, values)


def config_secrets(config: Any) -> tuple[str, ...]:
    values: list[str] = []
    _collect_config_secrets(config, values)
    env_key = os.environ.get('MAICA_CLI_API_KEY', '').strip()
    if env_key:
        values.append(env_key)
    return tuple(dict.fromkeys(values))


def redact_data(value: Any, *secrets: str) -> Any:
    """Redact structured output without changing the live configuration."""
    if isinstance(value, dict):
        return {key: ('***' if item else '') if is_secret_key(key)
                else redact_data(item, *secrets) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_data(item, *secrets) for item in value]
    if isinstance(value, str):
        return redact_secret(value, *secrets)
    return value


def extract_json_object(text: str) -> dict[str, Any] | None:
    """Extract the first JSON object from a model reply."""
    text = str(text or '').strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?', '', text, flags=re.I).strip()
        text = re.sub(r'```$', '', text).strip()
    match = re.search(r'\{.*\}', text, re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def has_mojibake(text: str) -> bool:
    """Heuristic check for UTF-8 text that was previously decoded as GBK."""
    value = str(text or '')
    return any(marker in value for marker in MOJIBAKE_MARKERS)


def read_utf8(path: str | Path) -> str:
    return Path(path).read_text(encoding='utf-8-sig')


def write_utf8(path: str | Path, text: str) -> None:
    Path(path).write_text(text, encoding='utf-8')
