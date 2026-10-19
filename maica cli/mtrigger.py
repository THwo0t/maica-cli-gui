# -*- coding: utf-8 -*-
"""Rule-only post-chat state updates.

MTrigger used to support an extra model call. The GUI project now keeps this
layer deterministic so post-reply bookkeeping cannot add latency or surprise
API calls.
"""

from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import re
from typing import Any

from store import Store


SAFE_PROFILE_KEYS = {'player_name', 'birthday', 'location'}

# A cue only counts when its own clause does not negate it. Clauses end at
# punctuation, at a space between Chinese characters, or at "but"-like words.
CLAUSE_BREAK = re.compile(
    r'[\n\r,.!?;:，。！？；：、…~～]|(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])'
    r'|但是|但|可是|不过|然而|而是|\b(?:but|however|though|although)\b')
ZH_NEGATOR = re.compile('[不没别]')
EN_NEGATOR = re.compile(
    r"\b(?:not|never|cannot|nor|no longer|[a-z]+n't"
    r"|(?:do|does|did|ca|wo|is|are|was|were|would|could|should|ai|have|has|had)nt)\b")
# Fixed phrases whose negator does not deny a following cue: questions such
# as 要不要/是不是, 忍不住/不仅/特别/没想到, or "don't worry"/"not only".
ZH_NOT_NEGATING = re.compile(
    r'(?![不没别])([\u4e00-\u9fff])[不没]\1|要不'
    r'|不(?:得不|知道|[住禁由自停断仅只光单但管论愧错久少然得着了到起完下开])'
    r'|无时无刻不|(?:别|不要|不用|不)(?:担心|害怕|怕|哭|难过|伤心|生气|客气)|[不没别](?:要|会)?忘'
    r'|(?:不|没)(?:骗|开玩笑)|[特区分告离道个差]别|别[人的处样扭]'
    r'|没(?:事|错|关系|想到|有?(?:人|谁)比|有?你)')
EN_NOT_NEGATING = re.compile(
    r"\b(?:not|[a-z]+n't) (?:only|just|lying|kidding|joking)\b"
    r"|\b(?:don't|dont|do not|never)\s+(?:ever\s+)?(?:forget|doubt|worry)\b"
    r"|\b(?:can't|cant|cannot|can not|couldn't|couldnt|could not)\s+"
    r"(?:help|stop|wait|(?:thank|love) you (?:enough|more))\b")
ZH_NEGATION_WINDOW = 5  # characters before a Chinese cue: 不 + 是真的很 + 喜欢你
EN_NEGATION_WINDOW = 3  # words before an English cue: don't + think I + love you

# A dismissal needs an imperative context, not a substring of 摇滚 or 翻滚.
ROLL_DISMISSAL = re.compile(
    r'(?:^|(?<=[\s,.!?;:，。！？；：、…~～])|(?<=给我)|(?<=你)|(?<=快)|(?<=赶紧))'
    r'滚(?=(?:开|蛋|出去|远点|一边去)?(?:吧|啊|呀)?'
    r'(?:$|[\s,.!?;:，。！？；：、…~～]))')


def _negation_mask(text: str) -> str:
    """Blank negators inside fixed non-negating phrases; offsets stay aligned."""
    text = ZH_NOT_NEGATING.sub(lambda match: ZH_NEGATOR.sub('_', match.group(0)), text)
    return EN_NOT_NEGATING.sub(
        lambda match: EN_NEGATOR.sub(lambda word: '_' * len(word.group(0)), match.group(0)), text)


def _negated(masked: str, breaks: list[int], start: int, english: bool) -> bool:
    index = bisect.bisect_right(breaks, start) - 1
    clause = masked[breaks[index] if index >= 0 else 0:start]
    if english:
        clause = clause[-80:]  # a few words are enough; keeps long clauses linear
        words = list(re.finditer(r"[a-z]+(?:'[a-z]+)?", clause))[-EN_NEGATION_WINDOW:]
        negators = EN_NEGATOR.findall(clause[words[0].start():]) if words else []
    else:
        negators = ZH_NEGATOR.findall(clause[-ZH_NEGATION_WINDOW:])
    return len(negators) % 2 == 1  # 没有一天不想你 / can't not: a double negation affirms


def _cue_matcher(text: str):
    masked = _negation_mask(text)
    breaks = [match.end() for match in CLAUSE_BREAK.finditer(text)]

    def affirmed(words: tuple[str, ...]) -> bool:
        for word in words:
            english = word.isascii()
            if english:
                # Latin word boundaries also allow Chinese/English mixed input.
                pattern = r'(?<![a-z0-9_])' + re.escape(word) + r'(?![a-z0-9_])'
                matches = re.finditer(pattern, text)
            elif word == '滚':
                matches = ROLL_DISMISSAL.finditer(text)
            else:
                matches = re.finditer(re.escape(word), text)
            for match in matches:
                if not _negated(masked, breaks, match.start(), english):
                    return True
        return False
    return affirmed


def rule_mtrigger_actions(user_input: str) -> list[dict[str, Any]]:
    text = str(user_input or '').lower().replace('\u2019', "'")
    said = _cue_matcher(text)
    affection_delta = 0.0
    reasons: list[str] = []

    long_love = (
        '永远爱你',
        '一直爱你',
        '最爱你',
        '想和你永远在一起',
        'i will always love you',
    )
    short_love = (
        '爱你',
        '喜欢你',
        '想你',
        '抱抱',
        '亲亲',
        'love you',
        'i love you',
        'miss you',
    )
    compliments = (
        '可爱',
        '漂亮',
        '好看',
        '温柔',
        '聪明',
        '厉害',
        'beautiful',
        'cute',
    )
    care_words = (
        '谢谢',
        '辛苦',
        '陪我',
        '我回来了',
        '晚安',
        '早安',
        'thank you',
    )
    negative_words = (
        '讨厌你',
        '闭嘴',
        '烦死',
        '滚',
        '恨你',
        'hate you',
    )
    harsh_words = (
        '我不要你了',
        '你没有意义',
        '你只是程序',
        '永远别来烦我',
    )

    if said(long_love):
        affection_delta += 3.0
        reasons.append('long_love')
    elif said(short_love):
        affection_delta += 1.5
        reasons.append('love')
    if said(compliments):
        affection_delta += 0.8
        reasons.append('compliment')
    if said(care_words):
        affection_delta += 1.0
        reasons.append('care')
    if said(harsh_words):
        affection_delta -= 3.0
        reasons.append('harsh')
    elif said(negative_words):
        affection_delta -= 1.5
        reasons.append('negative')

    actions: list[dict[str, Any]] = []
    affection_delta = max(-3.0, min(3.0, affection_delta))
    if affection_delta:
        actions.append(
            {
                'type': 'alter_affection',
                'value': affection_delta,
                'reason': ','.join(reasons),
                'source': 'rule',
            }
        )

    remember_match = re.search(r'(?:记住|remember)[:：]\s*(.+)', user_input, re.I)
    if remember_match:
        memory_text = remember_match.group(1).strip()
        if memory_text:
            actions.append(
                {
                    'type': 'remember',
                    'text': memory_text,
                    'importance': 2,
                    'source': 'rule',
                }
            )
    return actions


def _daily_affection_used(store: Store, positive: bool = True) -> float:
    today = dt.date.today()
    total = 0.0
    try:
        rows = store.conn.execute(
            "SELECT payload FROM events WHERE type = 'mtrigger_affection' AND created_at >= ? AND created_at < ?",
            (today.isoformat(), (today + dt.timedelta(days=1)).isoformat()),
        ).fetchall()
    except Exception:
        return 0.0
    for row in rows:
        try:
            payload = json.loads(row['payload'])
        except (TypeError, json.JSONDecodeError, KeyError):
            continue
        try:
            delta = float(payload.get('delta') or 0.0)
            if math.isfinite(delta) and (delta > 0 if positive else delta < 0):
                total += delta
        except (TypeError, ValueError):
            continue
    return total


def _cap_daily_delta(store: Store, config: dict[str, Any], delta: float, source: str) -> float:
    if not delta:
        return 0.0
    used = _daily_affection_used(store, delta > 0)
    if delta > 0:
        cap = float(config.get('affection_daily_positive_cap', 12.0))
        return max(0.0, min(delta, cap - max(0.0, used)))
    cap = float(config.get('affection_daily_negative_cap', -12.0))
    return min(0.0, max(delta, cap - min(0.0, used)))


def apply_actions(store: Store, actions: list[dict[str, Any]], source: str, config: dict[str, Any] | None = None) -> list[str]:
    notices = []
    for action in actions:
        action_type = str(action.get('type') or '')
        if action_type == 'alter_affection':
            try:
                delta = float(action.get('value'))
            except (TypeError, ValueError):
                continue
            if not math.isfinite(delta):
                continue
            delta = max(-3.0, min(3.0, delta))
            if config is not None:
                delta = _cap_daily_delta(store, config, delta, source)
            if not delta:
                store.add_event('mtrigger_affection_cap', {'source': source, 'reason': action.get('reason') or source})
                continue
            minimum = float(config.get('affection_min', -100.0)) if config is not None else -100.0
            maximum = float(config.get('affection_max', 10_000.0)) if config is not None else 10_000.0
            old_value = store.affection()
            new_value = store.set_affection(old_value + delta, minimum, maximum)
            delta = new_value - old_value
            reason = str(action.get('reason') or source)
            store.add_event('mtrigger_affection', {'delta': delta, 'reason': reason, 'source': source})
            sign = '+' if delta > 0 else ''
            notices.append(f'MTrigger-{source}: affection {sign}{delta:.2f} -> {new_value:.2f} ({reason})')

        elif action_type == 'remember':
            text = str(action.get('text') or '').strip()
            if not text:
                continue
            try:
                importance = int(action.get('importance', 2))
            except (TypeError, ValueError):
                importance = 2
            memory_id = store.add_memory(text, tags=f'mtrigger,{source}', importance=max(1, min(5, importance)))
            store.add_event('mtrigger_memory', {'memory_id': memory_id, 'source': source})
            notices.append(f'MTrigger-{source}: saved memory #{memory_id}')

        elif action_type == 'set_profile':
            key = str(action.get('key') or '').strip()
            value = str(action.get('value') or '').strip()
            if key not in SAFE_PROFILE_KEYS or not value:
                continue
            store.set_profile_value(key, value)
            store.add_event('mtrigger_profile', {'key': key, 'value': value, 'source': source})
            notices.append(f'MTrigger-{source}: profile {key} = {value}')
    return notices


def apply_mtrigger(
    store: Store,
    config: dict[str, Any],
    client: Any,
    user_input: str,
    assistant_reply: str,
) -> list[str]:
    mode = str(config.get('mtrigger_mode', 'rule')).lower()
    if mode == 'off':
        return []
    actions = rule_mtrigger_actions(user_input)
    return apply_actions(store, actions, 'rule', config)
