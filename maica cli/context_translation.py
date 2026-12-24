# -*- coding: utf-8 -*-
"""Translate cross-language context snippets and cache the results."""

from __future__ import annotations

import json
from typing import Any

from language_runtime import conforms_to_language, target_language, translation_prompt
from runtime_events import TurnCancelled


def _row_id(row: Any) -> int:
    try:
        return int(row['id'])
    except Exception:
        try:
            return int(row.get('id') or 0)
        except Exception:
            return 0


def _call_translation_model(
    store: Any,
    client: Any,
    config: dict[str, Any],
    language: str,
    missing: list[dict[str, Any]],
) -> dict[str, str]:
    if not client or not missing:
        return {}
    payload = {'items': [{'id': item['cache_key'], 'text': item['text']} for item in missing]}
    messages = [
        {'role': 'system', 'content': translation_prompt(language)},
        {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False)},
    ]
    overrides = {
        'temperature': 0.0,
        'max_tokens': min(1200, max(300, int(config.get('max_tokens', 900)))),
    }
    if hasattr(client, 'chat_with_usage'):
        result = client.chat_with_usage(messages, overrides)
        callback = getattr(client, '_usage_callback', None)
        if callback:
            callback(result)
        raw = str(result.get('content') or '')
    else:
        raw = str(client.chat(messages, overrides))
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find('{')
        end = raw.rfind('}')
        if start < 0 or end <= start:
            return {}
        try:
            data = json.loads(raw[start:end + 1])
        except json.JSONDecodeError:
            return {}
    rows = data.get('items') if isinstance(data, dict) else []
    if not isinstance(rows, list):
        return {}
    translated: dict[str, str] = {}
    for item in rows:
        if not isinstance(item, dict):
            continue
        key = str(item.get('id') or '')
        text = str(item.get('text') or '').strip()
        if key and text:
            translated[key] = text
    return translated


def translate_context_items(
    store: Any,
    client: Any,
    config: dict[str, Any],
    items: list[dict[str, Any]],
    language: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return target-language context items with cached translations.

    Each item must include source_kind, source_id, and text. Existing target
    language text passes through; cross-language text is looked up in
    translation_cache or translated in one batch call.
    """
    language = target_language(language or config)
    if not items:
        return [], {'target_language': language, 'input_count': 0, 'cache_hits': 0, 'translated': 0, 'skipped': 0}

    output: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    cache_hits = 0
    skipped = 0
    for index, raw_item in enumerate(items):
        text = str(raw_item.get('text') or '').strip()
        if not text:
            continue
        item = dict(raw_item)
        source_kind = str(item.get('source_kind') or 'context')
        source_id = int(item.get('source_id') or _row_id(item) or 0)
        item['source_id'] = source_id
        if conforms_to_language(text, language):
            item['translated'] = False
            item['cache_hit'] = False
            item['target_text'] = text
            output.append(item)
            continue
        cached = store.get_translation(source_kind, source_id, text, language)
        if cached and conforms_to_language(cached, language):
            item['translated'] = True
            item['cache_hit'] = True
            item['target_text'] = cached
            output.append(item)
            cache_hits += 1
            continue
        item['cache_key'] = f'{source_kind}:{source_id}:{index}'
        missing.append(item)

    translated_map: dict[str, str] = {}
    budget_items = max(0, int(config.get('context_translation_max_items', 24)))
    budget_chars = max(0, int(config.get('context_translation_max_chars', 6000)))
    request_items = []
    for item in missing:
        size = len(item['text'])
        if len(request_items) < budget_items and size <= budget_chars:
            request_items.append(item)
            budget_chars -= size
    error = ''
    if missing and config.get('context_translation_enabled', True):
        try:
            translated_map = _call_translation_model(store, client, config, language, request_items)
        except TurnCancelled:
            raise
        except Exception:
            error = 'Translation unavailable; cross-language snippets were skipped'

    translated_count = 0
    for item in missing:
        translated = translated_map.get(str(item.get('cache_key') or ''), '').strip()
        if translated and conforms_to_language(translated, language):
            source_kind = str(item.get('source_kind') or 'context')
            source_id = int(item.get('source_id') or 0)
            original = str(item.get('text') or '')
            store.set_translation(source_kind, source_id, original, language, translated)
            item['translated'] = True
            item['cache_hit'] = False
            item['target_text'] = translated
            output.append(item)
            translated_count += 1
        else:
            skipped += 1

    return output, {
        'target_language': language,
        'input_count': len(items),
        'cache_hits': cache_hits,
        'translated': translated_count,
        'skipped': skipped,
        'budget_skipped': len(missing) - len(request_items),
        'api_calls': int(bool(client and request_items and config.get('context_translation_enabled', True))),
        'error': error,
    }
