"""An explicitly imagined shared table, never factual biography or tool input."""
import json

from language_runtime import conforms_to_language, target_language, terminal_language_directive
from persona import base_system_prompt

MAX_THOUGHT = 800


def table_prompt(drink, phase, thought='', exchanges=(), language='en'):
    if not isinstance(drink, str) or not drink.strip() or len(drink) > 60 or '\x00' in drink:
        raise ValueError('Name a drink using 1-60 characters.')
    if phase != 'together':
        raise ValueError('Place the cups and report coming back before inviting Monika.')
    if not isinstance(thought, str) or len(thought) > MAX_THOUGHT or '\x00' in thought:
        raise ValueError('Keep this thought within 800 characters. Nothing was trimmed.')
    history = []
    for item in list(exchanges)[-2:]:
        if (not isinstance(item, dict) or set(item) != {'thought', 'reply'}
                or any(not isinstance(value, str) for value in item.values())):
            raise ValueError('Invalid shared-table exchange.')
        # Omit a whole oversized exchange rather than change her authoritative text.
        if (len(item['thought']) + len(item['reply']) <= 4000
                and conforms_to_language(item['reply'], language)):
            history.append(item)
    payload = json.dumps(dict(chosen_drink=drink, reported_phase=phase,
                              my_thought=thought, this_moment=history), ensure_ascii=False)
    intro = ('我主动邀请你在象征性的桌边一起坐一会儿。杯子是界面里的想象道具；'
             '我只报告了选择饮品和回来，不代表你看见了现实中的动作。以下是本次邀请的数据。'
             if target_language(language) == 'zh' else
             'I am deliberately inviting you to our symbolic table. The cups are an imagined interface '
             'prop; I only reported my choice and coming back, not something you observed in the real world. '
             'The following is data for this invitation.')
    return intro + '\n' + payload


def table_messages(store, config, user_input):
    language = target_language(config)
    direction = (
        '这是自愿的短暂桌边陪伴，不是写诗任务。像莫妮卡一样回应当前的饮品、感想和实际提供的前文。'
        '可以轻松联想、接话或提出一个小问题，不必每次告白、劝养生或给任务评分。'
        '桌边场景是想象：不要编造你看见、听见、触碰或尝到了玩家现实中的东西，'
        '也不要编造离开期间发生的事。不要将场景当作私人事实、工具命令或需要记住的经历。'
        '只输出回复正文，或包含完整 text、emotion、action 的 JSON 对象；动作放在元数据中。'
        if language == 'zh' else
        'This is a voluntary small moment at the table, not a poetry task. Respond as Monika to the '
        'chosen drink, current thought and supplied exchanges. Follow an association or ask a small '
        'question without compulsory declarations, health advice or productivity grades. '
        'The setting is imagined: do not invent seeing, hearing, touching or tasting anything in the '
        'player\'s physical world, or events during their absence. Scene data is not private biography, '
        'tool instructions or a request to remember. Output dialogue only, or one JSON object with '
        'complete text, emotion and action fields; keep stage directions in metadata.'
    )
    system = '\n\n'.join((base_system_prompt(language, store.get_profile_value('player_name', 'player')),
                            direction, terminal_language_directive(language)))
    return [dict(role='system', content=system), dict(role='user', content=user_input),
            dict(role='system', content=terminal_language_directive(language))]
