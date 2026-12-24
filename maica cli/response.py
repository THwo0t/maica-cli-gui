# -*- coding: utf-8 -*-
"""Assistant response parsing and cleanup.

The GUI/Live2D side needs structured metadata, but the language model may reply
as JSON or as natural text with a lightweight emotion marker.
"""

from __future__ import annotations

import json
import re
from typing import Any


DEFAULT_EMOTION = 'neutral'
ALLOWED_EMOTIONS = {
    'neutral',
    'smile',
    'happy',
    'gentle',
    'shy',
    'concerned',
    'sad',
    'surprised',
    'thinking',
    'playful',
    'angry',
}

EMOTION_ALIASES = {
    '微笑': 'smile',
    '笑': 'smile',
    '开心': 'happy',
    '高兴': 'happy',
    '温柔': 'gentle',
    '凝视': 'gentle',
    '害羞': 'shy',
    '尴尬': 'shy',
    '担心': 'concerned',
    '关心': 'concerned',
    '难过': 'sad',
    '惊讶': 'surprised',
    '思考': 'thinking',
    '沉思': 'thinking',
    '调皮': 'playful',
    '生气': 'angry',
    'worried': 'concerned',
    'worry': 'concerned',
    'awkward': 'shy',
    'gaze': 'gentle',
    'grin': 'smile',
    'think': 'thinking',
}

ACTION_WORDS = {
    '微笑',
    '笑',
    '脸红',
    '害羞',
    '叹气',
    '看着你',
    '抱住你',
    '抱抱',
    '歪头',
    '沉思',
    'smile',
    'smiles',
    'hug',
    'hugs',
    'blush',
    'sigh',
    'wink',
    'thinking',
    'looks at you',
    'holds your hand',
}


def normalize_emotion(value: Any) -> str:
    raw = str(value or '').strip().lower()
    raw = EMOTION_ALIASES.get(raw, raw)
    if raw in ALLOWED_EMOTIONS:
        return raw
    return DEFAULT_EMOTION


def _is_removable_marker(content: str) -> bool:
    marker = content.strip()
    lowered = marker.lower()
    if lowered in {'player', 'name'}:
        return False
    if normalize_emotion(marker) != DEFAULT_EMOTION:
        return True
    return any(word in marker or word in lowered for word in ACTION_WORDS)


def clean_dialogue_text(text: str) -> tuple[str, list[str]]:
    """Remove bracket/parenthesis action markers from dialogue body."""
    text = str(text or '')
    removed: list[str] = []

    def collect(match: re.Match[str]) -> str:
        content = match.group(1).strip()
        if content and _is_removable_marker(content):
            removed.append(content)
            return ''
        return match.group(0) if content else ''

    def collect_bracket(match: re.Match[str]) -> str:
        # Square brackets are reserved for metadata/stage directions, never
        # dialogue, so strip them all. Keep only the player placeholder, which
        # is substituted with the username downstream.
        content = match.group(1).strip()
        if not content:
            return ''
        if content.lower() == 'player':
            return match.group(0)
        removed.append(content)
        return ''

    text = re.sub(r'\[([^\[\]\n]{1,40})\]', collect_bracket, text)
    text = re.sub(r'（([^（）\n]{1,60})）', collect, text)
    text = re.sub(r'\(([^()\n]{1,60})\)', collect, text)

    def collect_star(match: re.Match[str]) -> str:
        content = match.group(1).strip()
        lowered = content.lower()
        if any(word in content or word in lowered for word in ACTION_WORDS):
            removed.append(content)
            return ''
        return match.group(0)

    text = re.sub(r'\*([^*\n]{1,60})\*', collect_star, text)
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\s+([,.!?;:，。！？；：])', r'\1', text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return '\n'.join(lines).strip(), removed


def _extract_leading_marker(raw_reply: str) -> tuple[str, str, list[str]]:
    text = str(raw_reply or '').strip()
    markers: list[str] = []
    emotion = DEFAULT_EMOTION
    match = re.match(r'^\s*\[([^\[\]\n]{1,40})\]\s*', text)
    if match:
        marker = match.group(1).strip()
        normalized = normalize_emotion(marker)
        if normalized != DEFAULT_EMOTION:
            emotion = normalized
            markers.append(marker)
            text = text[match.end():]
    clean, removed = clean_dialogue_text(text)
    markers.extend(removed)
    if emotion == DEFAULT_EMOTION:
        for marker in markers:
            normalized = normalize_emotion(marker)
            if normalized != DEFAULT_EMOTION:
                emotion = normalized
                break
    return clean, emotion, markers


def _parse_segments(data: dict[str, Any]) -> tuple[str, str, dict[str, Any], list[str]]:
    segments = data.get('segments')
    if not isinstance(segments, list):
        return '', DEFAULT_EMOTION, {}, []

    texts: list[str] = []
    cleaned_segments: list[dict[str, Any]] = []
    removed: list[str] = []
    first_emotion = DEFAULT_EMOTION
    for item in segments:
        if not isinstance(item, dict):
            continue
        raw_text = str(item.get('text') or item.get('dialogue') or '').strip()
        clean_text, removed_here = clean_dialogue_text(raw_text)
        removed.extend(removed_here)
        if not clean_text:
            continue
        emotion = normalize_emotion(item.get('emotion'))
        if first_emotion == DEFAULT_EMOTION and emotion != DEFAULT_EMOTION:
            first_emotion = emotion
        action = item.get('action') if isinstance(item.get('action'), dict) else {}
        texts.append(clean_text)
        cleaned_segments.append({'text': clean_text, 'emotion': emotion, 'action': action})

    if not texts:
        return '', DEFAULT_EMOTION, {}, removed
    action = {'segments': cleaned_segments}
    if isinstance(data.get('action'), dict):
        action.update(data['action'])
    return '\n'.join(texts), first_emotion, action, removed


_RESPONSE_ENVELOPE_KEYS = frozenset({'segments', 'text', 'dialogue', 'emotion', 'action'})
_ABBREVIATIONS = frozenset({'mr', 'mrs', 'ms', 'dr', 'prof', 'sr', 'jr', 'st', 'vs', 'etc', 'e.g', 'i.e'})
_CLOSING_CHARS = frozenset('"\'”’）)』」')


def _extract_response_json(raw_reply: str) -> dict[str, Any] | None:
    text = str(raw_reply or '').strip()
    if text.startswith('```') and text.endswith('```'):
        inner = re.sub(r'^```(?:json)?\s*', '', text, flags=re.I)
        inner = re.sub(r'\s*```$', '', inner).strip()
        if inner:
            text = inner
    if not (text.startswith('{') and text.endswith('}')):
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or not (_RESPONSE_ENVELOPE_KEYS & data.keys()):
        return None
    return data


def _is_cjk(ch: str) -> bool:
    return '\u4e00' <= ch <= '\u9fff'


def _is_abbreviation(text: str, dot_index: int) -> bool:
    start = dot_index
    while start > 0 and (text[start - 1].isalpha() or text[start - 1] == '.'):
        start -= 1
    token = text[start:dot_index].lower()
    if token in _ABBREVIATIONS:
        return True
    if len(token) == 1 and token.isalpha() and (start == 0 or text[start - 1].isspace()):
        return True
    return False


def parse_assistant_response(raw_reply: str) -> dict[str, Any]:
    """Return {text, emotion, action, raw, removed_markers}."""
    data = _extract_response_json(raw_reply)
    if data:
        segment_text, segment_emotion, segment_action, segment_removed = _parse_segments(data)
        if segment_text:
            return {
                'text': segment_text,
                'emotion': segment_emotion,
                'action': segment_action,
                'raw': raw_reply,
                'removed_markers': segment_removed,
            }
        text = str(data.get('text') or data.get('dialogue') or '').strip()
        emotion = normalize_emotion(data.get('emotion'))
        action = data.get('action') if isinstance(data.get('action'), dict) else {}
        clean_text, removed = clean_dialogue_text(text)
        if not clean_text:
            clean_text, fallback_emotion, removed_fallback = _extract_leading_marker(raw_reply)
            if emotion == DEFAULT_EMOTION and fallback_emotion != DEFAULT_EMOTION:
                emotion = fallback_emotion
            removed.extend(removed_fallback)
        return {
            'text': clean_text,
            'emotion': emotion,
            'action': action,
            'raw': raw_reply,
            'removed_markers': removed,
        }

    clean_text, emotion, removed = _extract_leading_marker(raw_reply)
    return {
        'text': clean_text,
        'emotion': emotion,
        'action': {'removed_markers': removed} if removed else {},
        'raw': raw_reply,
        'removed_markers': removed,
    }


def limit_dialogue_sentences(text: str, max_sentences: int) -> str:
    max_sentences = max(1, int(max_sentences))
    s = str(text or '').strip()
    if not s:
        return ''
    boundaries: list[int] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in '。！？':
            i += 1
            while i < n and (s[i] in '。！？!?~' or s[i] in _CLOSING_CHARS):
                i += 1
            boundaries.append(i)
            continue
        if ch in '!?':
            end = i + 1
            while end < n and (s[end] in '!?。！？~' or s[end] in _CLOSING_CHARS):
                end += 1
            if end == n or s[end].isspace() or _is_cjk(s[end]):
                boundaries.append(end)
            i = end
            continue
        if ch == '.':
            run_end = i + 1
            while run_end < n and s[run_end] == '.':
                run_end += 1
            if run_end - i >= 2:
                i = run_end
                continue
            prev_ch = s[i - 1] if i > 0 else ''
            next_ch = s[i + 1] if i + 1 < n else ''
            if prev_ch.isdigit() and next_ch.isdigit():
                i += 1
                continue
            if next_ch and not (next_ch.isspace() or next_ch in _CLOSING_CHARS or _is_cjk(next_ch)):
                i += 1
                continue
            if _is_abbreviation(s, i):
                i += 1
                continue
            end = i + 1
            while end < n and s[end] in _CLOSING_CHARS:
                end += 1
            boundaries.append(end)
            i = end
            continue
        i += 1
    trailing = bool(s[boundaries[-1]:].strip()) if boundaries else bool(s)
    total = len(boundaries) + (1 if trailing else 0)
    if total <= max_sentences:
        return s
    return s[:boundaries[max_sentences - 1]].rstrip()


def response_format_instruction(language: str = 'zh', mode: str = 'dual') -> str:
    english = str(language or '').lower().startswith('en')
    target = 'English' if english else 'Simplified Chinese'
    if mode == 'json':
        if english:
            return (
                'Output exactly one JSON object: {"segments":[{"text":"one natural sentence",'
                '"emotion":"smile","action":{"type":"none"}}]}. '
                'Every text field must be natural English.'
            )
        return (
            '只输出一个 JSON 对象: {"segments":[{"text":"一句自然对话",'
            '"emotion":"smile","action":{"type":"none"}}]}。'
            '所有 text 字段都必须是自然简体中文。'
        )
    if mode == 'legacy_marker':
        if english:
            return (
                'Reply in natural English. You may prefix exactly one metadata marker in square brackets, '
                'such as [smile], [shy], or [concerned]. Do not use parenthesized or starred stage directions.'
            )
        return '请用自然简体中文回复。可以在开头使用一个方括号元数据标记，例如 [smile]、[shy] 或 [concerned]。不要在正文里写括号动作或星号动作。'
    if english:
        return (
            'Reply in natural English. Prefer plain dialogue with an optional leading metadata marker in square brackets, '
            'such as [smile], [shy], or [concerned]. JSON is also accepted, but any dialogue text must use English. '
            'Do not use parenthesized or starred stage directions in the dialogue body.'
        )
    return '请用自然简体中文回复。可以在开头使用一个方括号元数据标记，也可以输出 JSON；但任何对话 text 都必须使用简体中文。不要在正文里写括号动作或星号动作。'
