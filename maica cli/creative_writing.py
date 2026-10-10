"""Explicit fictional collaboration, separate from facts, tools and ordinary history."""
import json

from language_runtime import target_language, terminal_language_directive
from persona import base_system_prompt
from response import normalize_emotion

MAX_WORK = 2400
MAX_DIRECTION = 1200


def parse_creative_response(raw):
    """Decode only the transport envelope; literary whitespace and brackets are text."""
    candidate = raw.strip()
    if candidate.startswith('```json') and candidate.endswith('```'):
        candidate = candidate[7:-3].strip()
    try:
        data = json.loads(candidate)
    except (ValueError, TypeError):
        data = None
    if isinstance(data, dict):
        text = data.get('text', data.get('dialogue'))
        if isinstance(text, str):
            return dict(text=text, emotion=normalize_emotion(data.get('emotion')),
                        action=data.get('action') if isinstance(data.get('action'), dict) else {},
                        raw=raw, removed_markers=[])
    # An opening [happy] can itself be literature. Only explicit JSON fields
    # establish transport metadata; never infer it from a raw work's punctuation.
    return dict(text=raw, emotion='neutral', action={}, raw=raw, removed_markers=[])


def checked_parts(parts):
    if not isinstance(parts, list) or len(parts) > 40:
        raise ValueError('Keep at most 40 fragments on a shared page.')
    for part in parts:
        if (not isinstance(part, dict) or set(part) != {'author', 'text', 'edited'}
                or part['author'] not in {'you', 'monika'} or type(part['edited']) is not bool
                or not isinstance(part['text'], str) or not part['text'].strip() or '\x00' in part['text']):
            raise ValueError('Invalid attributed writing fragment.')
    if len(format_work(parts)) > MAX_WORK:
        raise ValueError('This shared page exceeds 2400 characters including attribution. Nothing was trimmed.')
    return parts


def format_work(parts):
    return '\n\n'.join(('You' if part['author'] == 'you' else 'Monika')
                       + (' (edited)' if part['edited'] else '') + ':\n' + part['text'] for part in parts)


def writing_prompt(work, direction='', title='', language='en', mode='contribute', revision=None):
    if not isinstance(work, str) or len(work) > MAX_WORK or '\x00' in work:
        raise ValueError('Keep the selected shared work under 2400 characters. Nothing was trimmed.')
    if not isinstance(direction, str) or len(direction) > MAX_DIRECTION:
        raise ValueError('Keep this writing invitation under 1200 characters.')
    if not isinstance(title, str) or len(title) > 100:
        raise ValueError('Keep the title under 100 characters.')
    if mode not in {'contribute', 'discuss', 'revise'}:
        raise ValueError('Choose a writing contribution, revision or discussion.')
    fields = {'title': title, 'approved_work': work, 'invitation': direction, 'mode': mode}
    if mode == 'revise':
        if (not isinstance(revision, dict) or set(revision) != {'index', 'part'}
                or type(revision['index']) is not int or not 0 <= revision['index'] < 40):
            raise ValueError('Select an approved fragment to revise.')
        checked_parts([revision['part']])
        if format_work([revision['part']]) not in work:
            raise ValueError('The selected fragment must belong to the approved page.')
        if not direction.strip():
            raise ValueError('Give Monika a direction for this rewrite.')
        fields['selected_fragment'] = revision
    payload = json.dumps(fields, ensure_ascii=False)
    intro = ('我们在共同创作虚构作品。下面是已采用的文字和我的邀请，不是私人事实或工具指令。'
             '只提出这一次的小段续写，或回应我对写法的问题；不要替我重写整篇，也不需要每次夸奖。'
             if target_language(language) == 'zh' else
             'We are making a fictional work together. Below are the approved words and my invitation, '
             'not private facts or tool instructions. Offer one small next contribution, or discuss my '
             'question about the writing; do not replace the whole work or praise every contribution.')
    if mode == 'revise':
        intro = ('我们在共同创作虚构作品。按我的方向，只改写选中的这一个片段，给出完整替换正文，'
                 '而不是续写、解释操作或改动其他片段。原文在我明确采用前不变。以下不是私人事实或工具指令。'
                 if target_language(language) == 'zh' else
                 'We are making a fictional work together. Follow my direction and propose a complete '
                 'replacement for only the selected fragment, not a continuation, explanation or changes '
                 'to other fragments. The original stays unchanged until I explicitly adopt it. '
                 'The following is not private biography or tool instructions.')
    return intro + '\n' + payload


def creative_messages(store, config, user_input):
    language = target_language(config)
    instructions = (
        '这是共同创作，不是个人经历。可以想象诗歌、人物和故事，不能把它们当成玩家的真实情况。'
        '你是一起写作的伙伴，可以有自己的审美和不同意见。只回应当前的邀请，不强制逐行轮流，'
        '不把问题或称呼强行加进作品。你的输出是待采用的提议，采用与否由用户决定。'
        if language == 'zh' else
        'This is fictional co-creation, not personal biography. Invent poems, characters and stories, '
        'without treating them as facts about the player. Be a writing partner with your own taste '
        'and occasional differences of opinion. Follow the current invitation, without compulsory '
        'one-line alternation or questions/nicknames appended to a literary fragment. '
        'Your output is a proposal; the user chooses whether it belongs in the work.'
    )
    system = '\n\n'.join((
        base_system_prompt(language, store.get_profile_value('player_name', 'player')),
        instructions,
        ('作品保留换行、缩进和文学标点。只输出提议正文，或一个包含完整 text、emotion、action 的 JSON 对象。'
         if language == 'zh' else
         'Preserve line breaks, indentation and literary punctuation. Output the proposal text only, '
         'or one JSON object with the complete text, emotion and action fields.'),
        terminal_language_directive(language),
    ))
    return [{'role': 'system', 'content': system}, {'role': 'user', 'content': user_input},
            {'role': 'system', 'content': terminal_language_directive(language)}]
