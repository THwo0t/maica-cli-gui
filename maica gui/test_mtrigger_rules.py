"""MTrigger reads only the user's own words and respects negation; synthetic data only."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from config_defaults import DEFAULT_CONFIG
from engine import MaicaEngine
from mtrigger import rule_mtrigger_actions
from reading_desk import reading_prompt
import test_writing_revision as revision_tests

LETTER = '他在信里写：“我永远爱你。”\n记住：明天带伞。'


def affection(text):
    return sum(action['value'] for action in rule_mtrigger_actions(text) if action['type'] == 'alter_affection')


def remembered(text):
    return [action['text'] for action in rule_mtrigger_actions(text) if action['type'] == 'remember']


def reply(engine, text):
    engine.client.chat_with_usage.return_value = dict(
        content=json.dumps(dict(text=text, emotion='gentle', action={})), complete=True, usage={})


class RuleTests(unittest.TestCase):
    def test_negated_cues_never_add_affection(self):
        for text in ('我不爱你了', '我一点也不喜欢你', "I don't love you anymore", '你不可爱',
                     '我没有那么想你', '别抱抱', '我不再喜欢你', '我再也不想你了', '我不会永远爱你',
                     '我并不是真的很喜欢你', '你都不陪我', 'I do not love you', 'I will never love you',
                     "You're not cute", "I don't think I love you", 'i dont miss you', 'I don\u2019t love you'):
            with self.subTest(text=text):
                self.assertEqual(affection(text), 0.0)
                self.assertEqual(remembered(text), [])

    def test_affirmed_cues_keep_existing_points(self):
        for text, points in (('爱你', 1.5), ('我永远爱你', 3.0), ('I love you', 1.5), ('I will always love you', 3.0),
                             ('你真可爱', 0.8), ('谢谢', 1.0), ('忍不住想你', 1.5), ('特别喜欢你', 1.5),
                             ('要不要抱抱', 1.5), ('对不起，我爱你', 1.5), ('没有一天不想你', 1.5),
                             ('别担心我爱你', 1.5), ('不哭抱抱', 1.5), ('我不爱你，开玩笑的，我爱你', 1.5),
                             ("Don't worry, I love you", 1.5), ("Don't forget I love you", 1.5),
                             ("I can't thank you enough", 1.0), ("You're not just cute", 0.8)):
            with self.subTest(text=text):
                self.assertEqual(affection(text), points)

    def test_negation_also_denies_unkind_cues_and_the_turn_clamp_is_unchanged(self):
        for text, points in (('我不讨厌你', 0.0), ("I don't hate you", 0.0), ('别说你只是程序', 0.0),
                             ('我讨厌你', -1.5), ('我不要你了', -3.0), ('我永远爱你，你真可爱，谢谢你陪我', 3.0)):
            with self.subTest(text=text):
                self.assertEqual(affection(text), points)

    def test_explicit_remember_still_uses_the_rest_of_the_line(self):
        self.assertEqual(remembered('记住：明天带伞。'), ['明天带伞。'])
        self.assertEqual(remembered('Remember: my cat is called Momo\nThanks!'), ['my cat is called Momo'])

    def test_english_cues_match_complete_words(self):
        for text in ("I'd love your opinion.", 'I love your voice.', 'I miss your jokes.',
                     'That is an acute angle.', 'Execute the command.', 'A beautifully written page.',
                     'A cuter character.', 'love_your', 'cute123', 'I hate your assumptions.'):
            with self.subTest(text=text):
                self.assertEqual(affection(text), 0.0)
        for text, points in (('I love you!', 1.5), ('I will always love you.', 3.0),
                             ("You're cute.", 0.8), ('你很cute。', 0.8),
                             ('I hate you.', -1.5), ('I do not hate you.', 0.0)):
            with self.subTest(text=text):
                self.assertEqual(affection(text), points)

    def test_roll_cue_requires_a_dismissal(self):
        for text in ('我喜欢摇滚音乐', '页面正在滚动', '这杯茶滚烫', '小猫在地上翻滚',
                     '一起滚雪球', '翻滚吧', '打滚', '滚筒洗衣机', '别滚开'):
            with self.subTest(text=text):
                self.assertEqual(affection(text), 0.0)
        for text in ('滚', '滚！', '你滚开', '给我滚', '快滚', '你给我滚出去！',
                     '你滚远点。', '滚开吧', '给我滚蛋啊'):
            with self.subTest(text=text):
                self.assertEqual(affection(text), -1.5)
        self.assertEqual(affection('不要给我滚'), 0.0)
        self.assertEqual(affection('我不喜欢摇滚音乐，但我爱你'), 1.5)


class EngineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='maica-mtrigger-')
        self.addCleanup(temporary.cleanup)
        guard = patch('urllib.request.urlopen', side_effect=AssertionError('No cloud in MTrigger tests'))
        guard.start()
        self.addCleanup(guard.stop)
        config = dict(DEFAULT_CONFIG, jsonl_logs_enabled=False, auto_backup_enabled=False,
                      metadata_extract_enabled=False, embedding_enabled=False, memory_embedding_enabled=False,
                      embedding_service_enabled=False, style_enabled=False, example_bank_enabled=False,
                      agent_tools_enabled=False, mfocus_mode='rule', mtrigger_mode='rule', streaming_enabled=False,
                      language='zh', auto_memory_summary_enabled=False, special_events=[])
        self.engine = MaicaEngine(config=config, db_path=Path(temporary.name) / 'test.db', app_dir=Path(temporary.name))
        self.addCleanup(self.engine.close)
        self.engine.client = Mock()
        reply(self.engine, '我们慢慢读。')
        self.store = self.engine.store

    def chat(self, text, **options):
        before = self.store.affection()
        result = self.engine.chat(text, **options)
        self.assertTrue(result['ok'], result.get('error'))
        return round(self.store.affection() - before, 6)

    def test_reading_source_and_envelope_are_not_scanned(self):
        prompt = reading_prompt(LETTER, '', '一封旧信', 'zh')
        self.assertEqual(self.chat(prompt, mtrigger_text=''), 0.0)
        self.assertEqual(self.store.all_memories(), [])
        self.assertEqual(self.store.recent_messages()[0]['content'], prompt)  # history keeps the full request
        question = '谢谢你陪我读。记住：周五还书。'
        self.assertEqual(self.chat(reading_prompt(LETTER, question, '一封旧信', 'zh'), mtrigger_text=question), 1.0)
        self.assertEqual([memory['text'] for memory in self.store.all_memories()], ['周五还书。'])

    def test_ordinary_chat_still_reads_the_whole_message(self):
        self.assertEqual(self.chat('我爱你'), 1.5)
        self.assertEqual(self.chat('我不爱你了'), 0.0)
        self.assertEqual(self.chat('记住：明天带伞。'), 0.0)
        self.assertEqual([memory['text'] for memory in self.store.all_memories()], ['明天带伞。'])

    def test_unrelated_words_leave_ordinary_chat_state_unchanged(self):
        for text in ('我喜欢摇滚音乐', 'I would love your opinion.', 'That is an acute angle.'):
            with self.subTest(text=text):
                self.assertEqual(self.chat(text), 0.0)
        self.assertEqual(self.store.all_memories(), [])
        self.assertEqual(self.chat('你真可爱'), 0.8)
        self.assertEqual(self.chat('滚开'), -1.5)

    def test_turn_clamp_and_daily_cap_are_unchanged(self):
        self.engine.config['affection_daily_positive_cap'] = 4.0
        self.assertEqual(self.chat('我永远爱你，你真可爱，谢谢你陪我'), 3.0)
        self.assertEqual(self.chat('我永远爱你'), 1.0)
        self.assertEqual(self.chat('I love you', mtrigger_text='I love you'), 0.0)
        capped = self.store.conn.execute("SELECT COUNT(*) FROM events WHERE type = 'mtrigger_affection_cap'").fetchone()[0]
        self.assertEqual(capped, 1)

    def test_invalid_trigger_text_fails_before_any_model_call(self):
        result = self.engine.chat('你好', mtrigger_text=b'bytes')
        self.assertFalse(result['ok'])
        self.engine.client.chat_with_usage.assert_not_called()
        self.assertEqual(self.store.recent_messages(), [])


class ActivityWindowTests(unittest.TestCase):
    wait = revision_tests.RevisionWindowTests.wait

    @contextmanager
    def window(self):
        with tempfile.TemporaryDirectory(prefix='maica-mtrigger-window-') as tmp:
            with revision_tests.RevisionWindowTests.window(self, Path(tmp) / 'test.db') as (window, engine):
                yield window, engine

    def exchange(self, engine, desk, send, text):
        before = engine.store.affection()
        reply(engine, text)
        send()
        self.wait(lambda: not desk.turn_id and desk.reply.toPlainText() == text)
        return round(engine.store.affection() - before, 6)

    def memories(self, engine):
        return [memory['text'] for memory in engine.store.all_memories()]

    def test_reading_desk_sends_the_passage_but_triggers_only_on_the_question(self):
        with self.window() as (window, engine):
            window.current_config['language'] = engine.config['language'] = 'zh'
            window.open_reading_desk()
            desk = window.reading_dialog
            desk.source.setPlainText(LETTER)
            self.assertEqual(self.exchange(engine, desk, desk.ask_button.click, '这封信很温柔。'), 0.0)
            sent = engine.client.chat_with_usage.call_args.args[0]
            prompt = next(message['content'] for message in reversed(sent) if message['role'] == 'user')
            self.assertEqual(json.loads(prompt.splitlines()[1])['source_excerpt'], LETTER)
            self.assertEqual(self.memories(engine), [])
            desk.question.setPlainText('谢谢你陪我读。记住：周五还书。')
            self.assertEqual(self.exchange(engine, desk, desk.ask_button.click, '好，周五一起还。'), 1.0)
            self.assertEqual(self.memories(engine), ['周五还书。'])

    def test_song_title_and_quiet_activity_are_context_not_the_users_words(self):
        with self.window() as (window, engine):
            window.open_listening_desk()
            song = window.listening_dialog
            song.title.setText('I Will Always Love You')
            song.note.setPlainText('It sounds like rain on the window.')
            self.assertEqual(self.exchange(engine, song, song.ask_button.click, 'Rain slows everything down.'), 0.0)
            song.note.setPlainText("I don't love rainy days, but I love you.")
            self.assertEqual(self.exchange(engine, song, song.ask_button.click, 'Then rain is welcome.'), 1.5)
            song.close()
            window.current_config['language'] = engine.config['language'] = 'zh'
            window.open_quiet_company()
            quiet = window.quiet_dialog
            quiet.activity.setPlainText('读《永远爱你》')
            quiet.start_or_finish()
            self.assertTrue(quiet.active)
            quiet.reflection.setPlainText('读完了一章。记住：明天带伞。')
            self.assertEqual(self.exchange(engine, quiet, quiet.request_discussion, '读完一章，真好。'), 0.0)
            self.assertEqual(self.memories(engine), ['明天带伞。'])

    def test_saved_thread_continuation_triggers_only_on_the_new_question(self):
        with self.window() as (window, engine):
            window.open_return_threads()
            shelf = window.return_threads_dialog
            self.wait(lambda: not shelf.pending and shelf.state is not None)
            shelf.source.setPlainText('I will always love you. Remember: buy flowers.')
            shelf.note.setPlainText('A line I saved from a film.')
            shelf.request_storage('save')
            self.wait(lambda: not shelf.pending and bool(shelf.selected_id))
            self.assertEqual(self.exchange(engine, shelf, shelf.request_discussion, 'It is a gentle line.'), 0.0)
            self.assertEqual(self.memories(engine), [])
            shelf.question.setPlainText('Thank you for keeping it with me.')
            self.assertEqual(self.exchange(engine, shelf, shelf.request_discussion, 'Of course.'), 1.0)
            self.assertEqual(self.memories(engine), [])


if __name__ == '__main__':
    unittest.main()
