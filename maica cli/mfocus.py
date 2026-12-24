# -*- coding: utf-8 -*-
"""MFocus-lite context planning and prompt construction."""

from __future__ import annotations

from text_utils import config_secrets, redact_secret

import datetime as dt
from typing import Any

from context_translation import translate_context_items
from embedding_index import search_memory_vectors
from embedding_service_client import search_service_memories
from memory_index import hydrate
from monika_lens import build_monika_lens_context
from persona import base_system_prompt, relationship_stage
from response import response_format_instruction
from response_planner import build_response_plan, format_response_plan_context
from sfe import build_sfe_facts
from store import Store
from system_time import display_local_datetime, local_now, local_wall_time, parse_local_datetime
from style import build_style_context
from language_runtime import final_language_reminder as runtime_final_language_reminder
from language_runtime import language_mismatch, language_rule as runtime_language_rule
from language_runtime import target_language, terminal_language_directive as runtime_terminal_language_directive


DEFAULT_SPECIAL_EVENTS = [
    {'date': '01-01', 'name': 'New Year', 'description': 'A day for new beginnings, wishes, and gentle hope.', 'description_zh': '适合新的开始、愿望和温柔希望的一天。'},
    {'date': '02-14', 'name': "Valentine's Day", 'description': 'A day for affection, intimacy, and small romantic rituals.', 'description_zh': '适合表达爱意、亲密感和小小恋人仪式的一天。'},
    {'date': '09-22', 'name': "Monika's Birthday", 'description': "Monika's birthday.", 'description_zh': '莫妮卡的生日。'},
    {'date': '10-31', 'name': 'Halloween', 'description': 'A playful day for candy, little scares, and cozy mischief.', 'description_zh': '适合糖果、小小惊吓和温暖恶作剧的俏皮日子。'},
    {'date': '12-25', 'name': 'Christmas', 'description': 'A warm winter holiday for gifts, lights, and companionship.', 'description_zh': '关于礼物、灯光和陪伴的温暖冬日节日。'},
    {'date': '12-31', 'name': "New Year's Eve", 'description': 'A day to look back and look forward.', 'description_zh': '适合回望过去、期待未来的一天。'},
]


def parse_profile_date(value: str) -> dt.date | None:
    value = (value or '').strip()
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d'):
        try:
            return dt.datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    return None


def parse_iso_datetime(value: str) -> dt.datetime | None:
    value = (value or '').strip()
    if not value:
        return None
    try:
        return parse_local_datetime(value)
    except ValueError:
        return None


def days_between(start: str, end: dt.datetime | None = None) -> int | None:
    started = parse_iso_datetime(start)
    if not started:
        return None
    end = local_wall_time(end or dt.datetime.now())
    return max(0, (end.date() - started.date()).days)


def _event_matches(date_text: str, today: dt.date) -> bool:
    date_text = (date_text or '').strip()
    if len(date_text) == 5 and date_text[2] == '-':
        month, day = map(int, date_text.split('-'))
        return (today.month, today.day) == (month, day)
    if len(date_text) == 10:
        return today.isoformat() == date_text
    return False


def special_events_for_today(profile: dict[str, str], config: dict[str, Any] | None = None, today: dt.date | None = None) -> list[dict[str, str]]:
    today = today or dt.date.today()
    config = config or {}
    events: list[dict[str, str]] = []
    english = target_language(config) == 'en'
    birthday = parse_profile_date(profile.get('birthday', ''))
    if birthday and (today.month, today.day) == (birthday.month, birthday.day):
        birthday_desc = 'A birthday should feel noticed and personally cared for.' if english else '生日应该被认真记得，并带着个人化的关心。'
        events.append({'id': 'player-birthday', 'name': "[player]'s birthday", 'description': birthday_desc})
    configured = config.get('special_events', DEFAULT_SPECIAL_EVENTS)
    if not isinstance(configured, list):
        configured = DEFAULT_SPECIAL_EVENTS
    for event in configured:
        if not isinstance(event, dict):
            continue
        try:
            if _event_matches(str(event.get('date', '')), today):
                events.append(
                    {
                        'id': str(event.get('id') or event.get('name') or event.get('date') or 'special-day'),
                        'name': str(event.get('name') or event.get('date') or 'special day'),
                        'description': str((event.get('description') if english else event.get('description_zh')) or event.get('description') or 'A special day.'),
                    }
                )
        except ValueError:
            continue
    return events


def has_memory_cue(user_input: str) -> bool:
    text = str(user_input or '').lower()
    keywords = (
        '记得',
        '记住',
        '以前',
        '上次',
        '喜欢',
        '压力',
        '考试',
        '作业',
        '项目',
        '学习',
        '工作',
        '忙',
        '累',
        '撑不住',
        '焦虑',
        '难过',
        'remember',
        'exam',
        'project',
        'study',
        'work',
        'pressure',
        'stress',
        'tired',
    )
    return any(keyword in text for keyword in keywords)


def heuristic_mfocus_plan(user_input: str, events: list[dict[str, str]]) -> dict[str, Any]:
    text = str(user_input or '').lower()
    wants_memory = has_memory_cue(text)
    wants_date = any(word in text for word in ('今天', '日期', '节日', '生日', '纪念日', 'christmas', 'birthday'))
    return {
        'use_profile': True,
        'use_session': True,
        'use_memory': wants_memory,
        'use_time': True,
        'use_events': wants_date or bool(events),
        'focus_note': '',
    }


def build_context_tasks(user_input: str, plan: dict[str, Any], events: list[dict[str, str]]) -> list[dict[str, str]]:
    tasks: list[dict[str, str]] = []
    if plan.get('use_time'):
        tasks.append({'type': 'time', 'query': 'current_time'})
    if plan.get('use_session'):
        tasks.append({'type': 'session', 'query': 'relationship_session_state'})
    if plan.get('use_events') or events:
        tasks.append({'type': 'event', 'query': 'today_events'})
    if plan.get('use_profile'):
        tasks.append({'type': 'profile', 'query': 'stable_player_and_monika_facts'})
    if plan.get('use_memory') or has_memory_cue(user_input):
        tasks.append({'type': 'memory', 'query': str(user_input or '').strip()[:80]})
    return tasks


def retrieve_memories_for_mfocus(store: Store, config: dict[str, Any], query: str, limit: int, use_memory: bool) -> tuple[list[Any], dict[str, Any]]:
    if limit <= 0:
        return [], {'mode': 'disabled', 'count': 0, 'fallback': False, 'scores': []}
    if not use_memory:
        rows = store.search_memories('', min(3, limit))
        return rows, {'mode': 'recent', 'count': len(rows), 'fallback': False, 'scores': []}

    fallback_enabled = bool(config.get('memory_embedding_fallback_lexical', True))
    if config.get('memory_embedding_enabled', False):
        try:
            vector_limit = int(config.get('memory_embedding_inject_limit', limit))
            vector_score = float(config.get('memory_embedding_min_score', 0.55))
            if config.get('embedding_service_enabled', False):
                rows = hydrate(store, search_service_memories(query, config, vector_limit, vector_score))
                mode = 'service_vector'
            else:
                rows = search_memory_vectors(query, config, vector_limit, vector_score, store=store)
                mode = 'vector'
            if rows:
                return rows, {'mode': mode, 'count': len(rows), 'fallback': False, 'scores': [row.get('_vector_score') for row in rows]}
            if not fallback_enabled:
                return [], {'mode': mode, 'count': 0, 'fallback': False, 'scores': []}
        except Exception as exc:
            if not fallback_enabled:
                return [], {'mode': 'vector_error', 'count': 0, 'fallback': False, 'scores': [], 'error': redact_secret(str(exc), *config_secrets(config))}
            rows = store.search_memories(query, limit)
            return rows, {'mode': 'lexical', 'count': len(rows), 'fallback': True, 'scores': [], 'error': redact_secret(str(exc), *config_secrets(config))}
    rows = store.search_memories(query, limit)
    return rows, {'mode': 'lexical', 'count': len(rows), 'fallback': bool(config.get('memory_embedding_enabled', False)), 'scores': []}


def _memory_text(row: Any) -> str:
    if isinstance(row, dict):
        return str(row.get('text') or '')
    return str(row['text'] or '')


def build_mfocus_context(store: Store, config: dict[str, Any], user_input: str, client: Any | None = None) -> tuple[str, dict[str, Any]]:
    if not config.get('mfocus_enabled', True) or config.get('mfocus_mode') == 'off':
        return '', {'enabled': False, 'context_tasks': []}
    profile = store.get_profile()
    player_name = profile.get('player_name') or 'player'
    affection = store.affection()
    language = str(config.get('language') or 'en').lower()
    english = language.startswith('en')
    stage = relationship_stage(affection, language)
    now = local_now()
    events = special_events_for_today(profile, config, now.date())
    plan = heuristic_mfocus_plan(user_input, events)

    if config.get('memory_embedding_enabled', False) and has_memory_cue(user_input):
        plan['use_memory'] = True
    if events:
        plan['use_events'] = True
    plan['context_tasks'] = build_context_tasks(user_input, plan, events)

    facts: list[str] = []
    context_items: list[dict[str, Any]] = []
    translation_debug: dict[str, Any] = {
        'target_language': target_language(language),
        'cache_hits': 0,
        'translated': 0,
        'skipped': 0,
    }

    if config.get('mfocus_sfe_enabled', True) and plan.get('use_profile', True):
        sfe_items = [
            {'source_kind': 'sfe_fact', 'source_id': 0, 'text': fact}
            for fact in build_sfe_facts(store, config, user_input)
        ]
        context_items.extend(sfe_items)
    elif plan.get('use_profile', True):
        if english:
            facts.extend(
                [
                    f"[player]'s name is {player_name}.",
                    f"Monika and [player] are {stage}.",
                    f'Current affection is {affection:.2f}.',
                ]
            )
        else:
            facts.extend(
                [
                    f'[player]的名字是{player_name}.',
                    f'莫妮卡和[player]的关系阶段是{stage}.',
                    f'当前好感度是{affection:.2f}.',
                ]
            )
        if profile.get('birthday'):
            facts.append(f"[player]'s birthday is {profile['birthday']}." if english else f"[player]的生日是{profile['birthday']}.")
        if profile.get('location'):
            facts.append(f"[player] lives in {profile['location']}." if english else f"[player]住在{profile['location']}.")

    if plan.get('use_time', False) or plan.get('use_events', False):
        facts.append(
            f'Current local date/time: {now.isoformat(timespec="minutes")}.'
            if english
            else f'当前本地日期和时间: {now.isoformat(timespec="minutes")}.'
        )

    if plan.get('use_session', True):
        days_together = days_between(profile.get('first_seen', ''), now)
        facts.append(f'Sessions opened: {store.int_profile_value("session_count")}.' if english else f'已启动会话次数: {store.int_profile_value("session_count")}.')
        facts.append(f'Total chat turns: {store.int_profile_value("total_chat_turns")}.' if english else f'累计聊天轮数: {store.int_profile_value("total_chat_turns")}.')
        if days_together is not None:
            facts.append(f'Days since first local meeting: about {days_together}.' if english else f'距本地初次见面约 {days_together} 天.')
        last_seen = display_local_datetime(profile.get('last_seen', ''))
        if last_seen:
            facts.append(f'Last seen: {last_seen}.' if english else f'上次见面时间: {last_seen}.')

    summaries = store.recent_summaries(4)
    if summaries:
        summary_items = [
            {'source_kind': 'summary', 'source_id': int(row['id']), 'text': str(row['text'] or '')}
            for row in summaries
        ]
        context_items.extend(summary_items)

    if plan.get('use_events', False) and events:
        for event in events:
            context_items.append({'source_kind': 'event_context', 'source_id': 0,
                                  'text': f'{event["name"]}: {event["description"]}'})

    memory_limit = int(config.get('memory_limit', 8))
    memories, memory_meta = retrieve_memories_for_mfocus(store, config, user_input, memory_limit, bool(plan.get('use_memory', False)))
    plan['memory_retrieval'] = memory_meta
    if memories:
        memory_items = [
            {'source_kind': 'memory', 'source_id': int(row.get('id') if isinstance(row, dict) else row['id']), 'text': _memory_text(row)}
            for row in memories
            if _memory_text(row)
        ]
        context_items = memory_items + context_items

    # One budgeted translation batch for all retrieved sources, memories first.
    context_items.extend({'source_kind': 'context', 'source_id': 0, 'text': text} for text in facts)
    translated, translation_debug = translate_context_items(store, client, config, context_items, language)
    grouped: dict[str, list[dict[str, Any]]] = {
        'memory': [],
        'sfe_fact': [],
        'context': [],
        'summary': [],
        'event_context': [],
    }
    for item in translated:
        kind = str(item.get('source_kind') or 'context')
        grouped.setdefault(kind, []).append(item)
    facts = []
    for item in grouped['memory']:
        label = ('Translated memory: ' if english else '已翻译记忆: ') if item.get('translated') else ''
        facts.append(label + item['target_text'])
    if grouped['sfe_fact']:
        facts.append('Stable local facts:' if english else '稳定本地事实:')
        for item in grouped['sfe_fact']:
            label = ('Translated fact: ' if english else '已翻译事实: ') if item.get('translated') else ''
            facts.append(label + item['target_text'])
    for item in grouped['context']:
        facts.append(item['target_text'])
    for item in grouped['summary']:
        label = ('Translated summary: ' if english else '已翻译摘要: ') if item.get('translated') else ''
        facts.append(label + item['target_text'])
    if grouped['event_context']:
        facts.append('Today has relevant special events:' if english else '今天有相关特殊事件:')
        for item in grouped['event_context']:
            facts.append(item['target_text'])
    for kind, items in grouped.items():
        if kind not in {'memory', 'sfe_fact', 'context', 'summary', 'event_context'}:
            for item in items:
                facts.append(item['target_text'])

    plan['context_translation'] = translation_debug

    if plan.get('focus_note'):
        facts.append(f'MFocus note: {plan["focus_note"]}' if english else f'MFocus 备注: {plan["focus_note"]}')

    planner_mode = str(config.get('response_planner_mode') or 'lite').lower()
    if planner_mode != 'example_only':
        style_context, style_meta = build_style_context(config, user_input)
        plan['style'] = style_meta
        if style_context:
            facts.append(style_context)
        lens_context, lens_meta = build_monika_lens_context(config, user_input)
        plan['monika_lens'] = lens_meta
        if lens_context:
            facts.append(lens_context)
    else:
        plan['style'] = {'enabled': False, 'skipped': 'example_only'}
        plan['monika_lens'] = {'enabled': False, 'skipped': 'example_only'}

    return '\n'.join(facts), plan


def _language_rule(language: str) -> str:
    return runtime_language_rule(language)


def _context_header(language: str) -> str:
    if str(language or '').lower().startswith('en'):
        return 'Relevant context. Use only what is useful and answer in your own words:'
    return '相关上下文。只使用有帮助的信息，并用自己的话回答:'


def _final_language_reminder(language: str, source: str = 'user') -> str:
    return runtime_final_language_reminder(language, source)


def _history_language_mismatch(content: str, language: str) -> bool:
    return language_mismatch(content, language)


def filter_history_language(messages: list[dict[str, str]], language: str, enabled: bool) -> list[dict[str, str]]:
    """Drop assistant turns written in the wrong language.

    Models anchor strongly to the language of prior assistant turns, so feeding
    Chinese history makes them keep replying in Chinese even with an English
    directive. Removing the mismatched anchor is deterministic — it does not
    rely on the model choosing to obey — and lets the language directives win,
    including for a mid-conversation language switch.
    """
    if not enabled:
        return messages
    kept: list[dict[str, str]] = []
    for message in messages:
        if message.get('role') == 'assistant' and _history_language_mismatch(message.get('content', ''), language):
            continue
        kept.append(message)
    return kept


def terminal_language_directive(language: str) -> str:
    return runtime_terminal_language_directive(language)


def user_original_message(user_input: str, language: str) -> str:
    if str(language or '').lower().startswith('en'):
        return 'User original message (do not copy its language; reply in English): ' + str(user_input or '')
    return '用户原文（不要跟随它的语言；只用简体中文回复）: ' + str(user_input or '')


def build_messages(store: Store, config: dict[str, Any], user_input: str, client: Any | None = None) -> tuple[list[dict[str, str]], dict[str, Any]]:
    profile = store.get_profile()
    player_name = profile.get('player_name') or 'player'
    language = str(config.get('language') or 'en').lower()
    system = base_system_prompt(language, player_name)
    context, plan = build_mfocus_context(store, config, user_input, client)
    response_plan_context = ''
    if config.get('response_planner_enabled', True):
        response_plan = build_response_plan(store, config, user_input, plan)
        plan['response_plan'] = response_plan
        response_plan_context = '\n\n' + format_response_plan_context(response_plan, language)

    messages = [
        {
            'role': 'system',
            'content': (
                system
                + '\n\n'
                + _language_rule(language)
                + '\n\n'
                + response_format_instruction(language, str(config.get('response_output_mode') or 'dual'))
                + '\n\n'
                + _context_header(language)
                + '\n'
                + context
                + response_plan_context
                + '\n\n'
                + _final_language_reminder(language, 'user')
            ),
        }
    ]
    history = store.recent_messages(int(config.get('history_messages', 16)))
    history = filter_history_language(history, language, bool(config.get('language_enforce_rewrite', True)))
    messages.extend(history)
    messages.append({'role': 'user', 'content': user_original_message(user_input, language)})
    messages.append({'role': 'system', 'content': terminal_language_directive(language)})
    return messages, plan


def build_spire_messages(
    store: Store,
    config: dict[str, Any],
    client: Any | None = None,
    topic_hint: str = '',
    topic_mode: str = '',
    topic_id: str = '',
    topic_wiki: dict[str, str] | None = None,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    topic_wiki = topic_wiki or {}
    language = str(config.get('language') or 'en').lower()
    english = language.startswith('en')
    seed_input = 'Monika wants to proactively start a natural topic with [player].' if english else '莫妮卡想主动和[player]自然地开启一个话题。'
    if topic_hint:
        seed_input += f' Topic direction: {topic_hint}.' if english else f' 话题方向: {topic_hint}.'
    if topic_wiki.get('summary'):
        seed_input += f" Wikipedia source: {topic_wiki.get('title', topic_hint)}." if english else f" 维基百科来源: {topic_wiki.get('title', topic_hint)}."
    if topic_mode == 'reflective':
        seed_input += ' The topic should start small and become gently reflective.' if english else ' 话题应该从小处开始，轻轻延展到一点日常反思。'
    elif topic_mode == 'daily':
        seed_input += ' The topic should feel like casual daily companionship.' if english else ' 话题应该像日常陪伴一样自然随意。'
    elif topic_mode == 'wiki':
        seed_input += ' The topic should use external knowledge as a spark, not a lecture.' if english else ' 话题应该把外部知识当作引子，而不是讲课。'
    elif topic_mode == 'self_action':
        seed_input = (
            "It is Monika's own quiet time while [player] is away."
            if english
            else '现在是 [player] 不在时、属于莫妮卡自己的安静时间。'
        )

    profile = store.get_profile()
    player_name = profile.get('player_name') or 'player'
    system = base_system_prompt(language, player_name)
    context, plan = build_mfocus_context(store, config, seed_input, client)
    if topic_id:
        plan['spire'] = {'mode': topic_mode or 'user', 'topic_id': topic_id, 'hint': topic_hint}

    prompt = (
        'Please proactively start one natural, intimate topic as Monika. '
        'Do not announce that you are starting a topic; simply begin as if you wanted to talk. '
        'Keep it around 1 to 3 short paragraphs.'
        if english
        else '请以莫妮卡的身份主动开启一个自然、亲近的话题。不要说明“我要开始一个话题”，就像你本来想聊天一样直接开口。保持在 1 到 3 个短段落左右。'
    )
    if topic_mode == 'self_action':
        prompt = (
            "This is your own quiet time; [player] is away and nothing is asked of you. "
            "If you feel like it, use your tools to write a short diary entry or leave [player] "
            "a little letter — or just hold one small thought. Do whatever feels natural, and keep it short."
            if english
            else '这是属于你自己的安静时间，[player] 不在，没有人要求你做什么。'
            '如果你愿意，可以用你的工具写一小段日记，或给 [player] 留一封小信——也可以只是想一个小小的念头。'
            '做你觉得自然的事，保持简短。'
        )
        if config.get('vision_enabled'):
            prompt += (
                " You may also glance at [player]'s screen with your look tool to see what they are up to, and react gently."
                if english
                else ' 你也可以用你的“看一眼”工具瞥一下 [player] 的屏幕，看看他在忙什么，然后轻轻地有点反应。'
            )
    if topic_hint:
        prompt += f' Topic direction: {topic_hint}.' if english else f' 话题方向: {topic_hint}.'
    if topic_wiki.get('summary'):
        if english:
            prompt += (
                f' Wikipedia title: {topic_wiki.get("title", topic_hint)}. '
                f'Summary: {topic_wiki.get("summary")} '
                'Use any useful part as a spark for conversation.'
            )
        else:
            prompt += (
                f' 维基百科标题: {topic_wiki.get("title", topic_hint)}. '
                f'摘要: {topic_wiki.get("summary")} '
                '可以把其中有用的部分当作聊天引子。'
            )

    response_plan_context = ''
    if config.get('response_planner_enabled', True):
        response_plan = build_response_plan(store, config, seed_input, plan)
        plan['response_plan'] = response_plan
        response_plan_context = '\n\n' + format_response_plan_context(response_plan, language)
    messages = [
        {
            'role': 'system',
            'content': (
                system
                + '\n\n'
                + _language_rule(language)
                + '\n\n'
                + response_format_instruction(language, str(config.get('response_output_mode') or 'dual'))
                + '\n\n'
                + _context_header(language)
                + '\n'
                + context
                + response_plan_context
                + '\n\n'
                + _final_language_reminder(language, 'topic')
            ),
        },
        {'role': 'user', 'content': prompt},
        {'role': 'system', 'content': terminal_language_directive(language)},
    ]
    return messages, plan


def status_summary(store: Store, config: dict[str, Any]) -> dict[str, Any]:
    profile = store.get_profile()
    affection = store.affection()
    events = special_events_for_today(profile, config)
    return {
        'player_name': profile.get('player_name', 'player'),
        'affection': round(affection, 2),
        'relationship_stage': relationship_stage(affection),
        'session_count': store.int_profile_value('session_count'),
        'total_chat_turns': store.int_profile_value('total_chat_turns'),
        'first_seen': display_local_datetime(profile.get('first_seen', '')),
        'last_seen': display_local_datetime(profile.get('last_seen', '')),
        'last_session_start': display_local_datetime(profile.get('last_session_start', '')),
        'days_together': days_between(profile.get('first_seen', '')),
        'today_events': events,
        'token_usage': store.token_usage_summary(),
    }
