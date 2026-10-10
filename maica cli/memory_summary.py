# -*- coding: utf-8 -*-
"""Contiguous, cancellable summary batches independent of the chat transaction."""
from contextlib import closing
import json
import threading

from client import OpenAICompatibleClient
from language_runtime import source_hash, target_language, conforms_to_language
from runtime_events import CancellationToken
from store import Store


def _fingerprint(rows):
    return source_hash(json.dumps([dict(row) for row in rows], sort_keys=True, ensure_ascii=False))


def summarize_batch(store, config, client, token=None, through_id=None):
    token = token or CancellationToken()
    limit = max(1, min(400, int(config.get('auto_memory_summary_max_messages', 40))))
    minimum = max(1, min(limit, int(config.get('auto_memory_summary_min_messages', 8))))
    with store.transaction(write=False):
        state = store.database_state()
        watermark = store.last_summary_source_end_id()
        through_id = through_id if through_id is not None else 2**63 - 1
        rows = store.conn.execute("SELECT * FROM messages WHERE purpose='chat' AND id>? AND id<=? ORDER BY id LIMIT ?",
                                  (watermark, through_id, limit)).fetchall()
    if len(rows) < minimum:
        return {'ok': True, 'summary_id': 0, 'remaining': len(rows)}
    fingerprint = _fingerprint(rows)
    language = target_language(config)
    prompt = (
        'Summarize this casual companion chat in English under four short headings: confirmed facts, recent circumstances, explicit plans, and unresolved topics. '
        'Include only supported details. Omit empty sections. Do not invent a story arc or treat guesses as facts.'
        if language == 'en' else
        '请用简体中文整理闲聊记忆，分为四个简短部分：已确认事实、近期情况、明确计划、未解决话题。'
        '只保留对话支持的信息，空部分省略。不要编造故事主线，不要把猜测记成事实。'
    )
    transcript = '\n'.join(f"{row['role']}: {row['content']}" for row in rows)
    if len(transcript) > 200_000:
        return {'ok': False, 'summary_id': 0, 'error': 'Summary batch exceeds the context budget; reduce the batch size.'}
    token.check()
    binder = getattr(client, 'set_cancel_token', None)
    if callable(binder):
        binder(token)
    try:
        text = client.chat([{'role': 'system', 'content': prompt}, {'role': 'user', 'content': transcript}],
                           overrides={'temperature': 0.1, 'max_tokens': 650}).strip()
        token.check()
        if not text or not conforms_to_language(text, language):
            return {'ok': False, 'summary_id': 0, 'error': 'Summary was empty or in the wrong language.'}
        with token._lock, store.transaction():
            token.check()
            current = store.database_state()
            current_rows = store.conn.execute("SELECT * FROM messages WHERE purpose='chat' AND id>? AND id<=? ORDER BY id",
                                               (watermark, rows[-1]['id'])).fetchall()
            if (any(current[key] != state[key] for key in ('db_id', 'epoch', 'memory_revision'))
                    or store.last_summary_source_end_id() != watermark or _fingerprint(current_rows) != fingerprint):
                return {'ok': False, 'summary_id': 0, 'error': 'Summary source changed; result discarded.'}
            identifier = store.add_summary(text, 'auto', rows[0]['id'], rows[-1]['id'], 3, language=language)
        return {'ok': True, 'summary_id': identifier, 'start_id': rows[0]['id'], 'end_id': rows[-1]['id']}
    finally:
        if callable(binder):
            binder(None)


class SummaryCoordinator:
    def __init__(self, path, config):
        self.path, self.config = path, dict(config)
        self.token = CancellationToken()
        self.thread = threading.Thread(target=self._run, name='memory-summary', daemon=True)
        self.result = {}

    def start(self):
        self.thread.start()

    def close(self):
        self.token.cancel('Application is closing')
        self.thread.join(timeout=2)

    def _run(self):
        try:
            with closing(Store(self.path)) as store:
                with store.transaction(write=False):
                    state = store.database_state()
                    turns = store.int_profile_value('total_chat_turns')
                    through_id = store.conn.execute('SELECT COALESCE(MAX(id), 0) FROM messages').fetchone()[0]
                client = OpenAICompatibleClient(self.config)
                while not self.token.cancelled:
                    self.result = summarize_batch(store, self.config, client, self.token, through_id)
                    if not self.result.get('ok'):
                        return
                    if not self.result.get('summary_id'):
                        with self.token._lock, store.transaction():
                            self.token.check()
                            if store.database_state()['epoch'] == state['epoch']:
                                store.set_profile_value('summary_completed_turn', str(turns))
                        return
        except Exception:
            self.result = {'ok': False, 'error': 'Background summary did not complete; progress was not advanced.'}
