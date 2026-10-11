"""Owned reading questions with synthetic STT/audio and temporary state only."""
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
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent, QTextCursor
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QLabel
from image_attachments import ImageAttachment
import test_listening_desk as music_tests
import test_listening_dictation as song_tests
import test_table_dictation as voice_tests
import test_writing_revision as revision_tests


class ReadingDictationTests(unittest.TestCase):
    wait = song_tests.ListeningDictationTests.wait

    @contextmanager
    def window(self):
        with tempfile.TemporaryDirectory(prefix='maica-reading-voice-') as tmp:
            with revision_tests.RevisionWindowTests.window(self, Path(tmp) / 'test.db') as resources:
                yield resources

    def prepare(self, window, text='What makes this little detail stand out?', *, fail=False):
        provider = voice_tests.SyntheticSTT(text, fail=fail)
        window.voice_input.provider_factory = Mock(return_value=provider)
        window.open_reading_desk()
        desk = window.reading_dialog
        desk.source.setPlainText('A lamp by the window.\nAnother page stays local.')
        desk.title.setText('A little page')
        return desk, provider

    def select(self, desk, fragment, occurrence=0):
        text = desk.source.toPlainText()
        start = -1
        for _ in range(occurrence + 1):
            start = text.index(fragment, start + 1)
        # QTextCursor offsets count UTF-16 units, not Python code points.
        begin = len(text[:start].encode('utf-16-le')) // 2
        end = begin + len(fragment.encode('utf-16-le')) // 2
        cursor = desk.source.textCursor()
        cursor.setPosition(begin)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        desk.source.setTextCursor(cursor)
        self.assertEqual(desk.selected_passage(), fragment)
        return begin, end

    def start(self, window, desk, provider):
        desk.dictate_button.click()
        self.wait(provider.entered.is_set)
        self.wait(lambda: window.voice_input.phase == 'listening')
        return window.voice_input.generation

    def finish(self, window, desk):
        desk.dictate_button.click()
        self.wait(lambda: not window.voice_input.busy)

    def reply(self, engine, text='A synthetic interpretation.'):
        engine.client.chat_with_usage.return_value = dict(
            content=json.dumps(dict(text=text, emotion='gentle', action={})), complete=True, usage={})

    def test_deliberate_capture_is_only_a_reviewable_question(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window)
            self.select(desk, 'A lamp by the window.')
            window.input_box.setPlainText('Keep the main draft / 草稿')
            image = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
            window.image_composer.images = [image]
            desk.writing.draft.setPlainText('Keep the unapplied fragment.')
            window.open_table_desk()
            window.table_dialog.thought.setPlainText('Keep the cup thought.')
            window.open_listening_desk()
            window.listening_dialog.note.setPlainText('Keep the song association.')
            desk.question.setPlainText('My first question.')
            legacy = QSignalSpy(window.voice_input.finished)
            affection = engine.store.affection()
            before = (desk.source.toPlainText(), desk.dictation_identity())
            self.assertTrue(any('STT (possibly cloud)' in label.text() for label in desk.findChildren(QLabel)))
            self.assertIs(desk.dictate_button.menu(), desk.dictation_menu)
            window.voice_input.provider_factory.assert_not_called()
            self.start(window, desk, provider)
            self.assertTrue(desk.question.isReadOnly())
            self.assertFalse(desk.ask_button.isEnabled())
            self.assertEqual(desk.question.canonicalText(), 'My first question.')
            desk.ask()
            window.discuss_reading('A line.', 'Must not send.', '')
            engine.client.chat_with_usage.assert_not_called()
            self.finish(window, desk)
            self.assertEqual(desk.question.canonicalText(), 'My first question.\n' + provider.text)
            self.assertEqual((desk.source.toPlainText(), desk.dictation_identity()), before)
            self.assertTrue(desk.ask_button.isEnabled())
            self.assertEqual(legacy.count(), 0)
            self.assertFalse(window.voice_input.provider_factory.call_args.args[0]['stt_auto_finish'])
            self.assertEqual(window.input_box.toPlainText(), 'Keep the main draft / 草稿')
            self.assertIs(window.image_composer.images[0], image)
            self.assertEqual(desk.writing.draft.canonicalText(), 'Keep the unapplied fragment.')
            self.assertEqual(window.table_dialog.thought.toPlainText(), 'Keep the cup thought.')
            self.assertEqual(window.listening_dialog.note.canonicalText(), 'Keep the song association.')
            self.assertEqual(engine.store.recent_messages(), [])
            self.assertEqual(engine.store.all_memories(), [])
            self.assertEqual(engine.store.affection(), affection)
            engine.client.chat_with_usage.assert_not_called()

    def test_bilingual_selected_questions_use_owned_successful_worker_engine_roundtrips(self):
        with self.window() as (window, engine):
            desk, _provider = self.prepare(window)
            results = QSignalSpy(window.worker.finished)
            for index, language, excerpt, spoken, answer in (
                (0, 'en', 'A lamp😀 waits.', ' \u00a0Why this lamp?\r\nAnother\u2028detail\u2029𐐀? \r\n',
                 'The lamp leaves a small point of warmth.'),
                (1, 'zh', '一盏灯😀还亮着。', ' \u00a0为什么选这盏灯？\r\n还有\u2028这个\u2029𐐀细节。 \r\n',
                 '这盏灯让夜里的等待有了一个很小的落点。'),
            ):
                window.current_config['language'] = engine.config['language'] = language
                window.voice_input.configure(dict(language=language))
                desk.source.setPlainText('😀 Before.\n' + excerpt + '\n𐐀 between.\n' + excerpt + '\nUNSENT DOCUMENT TAIL')
                selected_range = self.select(desk, excerpt, index)
                self.assertEqual(desk.dictation_identity()[1], selected_range)
                desk.question.clear()
                provider = voice_tests.SyntheticSTT(spoken)
                window.voice_input.provider_factory.return_value = provider
                self.start(window, desk, provider)
                self.finish(window, desk)
                self.assertEqual(desk.question.canonicalText(), spoken)
                self.assertEqual(engine.client.chat_with_usage.call_count, index)
                self.reply(engine, answer)
                desk.ask_button.click()
                turn_id = desk.turn_id
                self.assertTrue(turn_id)
                self.wait(lambda: not desk.turn_id and results.count() == index + 1)
                result = results.at(index)[0]
                self.assertTrue(result['ok'], result.get('error'))
                self.assertEqual(result['turn_id'], turn_id)
                self.assertEqual(result['text'], answer)
                self.assertEqual(desk.reply.toPlainText(), answer)
                self.assertEqual(engine.client.chat_with_usage.call_count, index + 1)
                messages = engine.client.chat_with_usage.call_args.args[0]
                prompt = next(item['content'] for item in reversed(messages) if item['role'] == 'user')
                self.assertEqual(json.loads(prompt.split('\n', 2)[1])['source_excerpt'], excerpt)
                self.assertNotIn('UNSENT DOCUMENT TAIL', prompt)
                self.assertTrue(prompt.endswith(('我的问题：' if language == 'zh' else 'My question: ') + spoken))
                self.assertEqual(desk.question.canonicalText(), spoken)
            self.assertEqual(len(engine.store.recent_messages()), 4)

    def test_canonical_direct_and_pending_insert_keep_undo_redo_and_complete_words(self):
        for pending in (False, True):
            with self.subTest(pending=pending), self.window() as (window, engine):
                spoken = '𐐀 Why\u00a0this?\r\nnext\u2028still\u2029end'
                desk, provider = self.prepare(window, spoken)
                original = '😀 Typed\u00a0question\r\nnext\u2028line\u2029end'
                desk.question.setPlainText(original)
                self.start(window, desk, provider)
                before = 'Edited\u00a0question\r\nnext\u2028still\u2029end' if pending else original
                if pending:
                    desk.question.setPlainText(before)
                    QApplication.sendEvent(desk.question, QInputMethodEvent('组合输入', []))
                self.finish(window, desk)
                if pending:
                    self.assertEqual(desk.dictation_phase, 'pending')
                    desk.dictate_button.click()
                    desk.ask()
                    window.discuss_reading('A line.', 'Must not send.', '')
                    self.assertEqual(desk.question.canonicalText(), before)
                    self.assertTrue(window.reading_dictation.pending)
                    QApplication.sendEvent(desk.question, QInputMethodEvent('', []))
                    desk.dictate_button.click()
                combined = before + '\n' + spoken
                self.assertEqual(desk.question.canonicalText(), combined)
                self.assertFalse(window.reading_dictation.pending)
                desk.question.undo()
                self.assertEqual(desk.question.canonicalText(), before)
                desk.question.redo()
                self.assertEqual(desk.question.canonicalText(), combined)
                engine.client.chat_with_usage.assert_not_called()

    def test_source_length_boundaries_use_actual_ask_and_direct_entry(self):
        with self.window() as (window, engine):
            desk, _provider = self.prepare(window)
            results = QSignalSpy(window.worker.finished)
            calls = 0
            for text, allowed in (('x' * 599 + '\r\n' + 'x' * 600, False),
                                  ('x' * 599 + '\r\n' + 'x' * 599, True),
                                  ('😀' * 1201, False), ('😀' * 1200, True)):
                with self.subTest(length=len(text), allowed=allowed):
                    desk.question.clear()
                    provider = voice_tests.SyntheticSTT(text)
                    window.voice_input.provider_factory.return_value = provider
                    self.start(window, desk, provider)
                    self.finish(window, desk)
                    self.assertEqual(desk.question.canonicalText(), text)
                    self.reply(engine)
                    desk.ask_button.click()
                    if allowed:
                        calls += 1
                        turn_id = desk.turn_id
                        self.assertTrue(turn_id)
                        self.wait(lambda: not desk.turn_id and results.count() == calls)
                        result = results.at(calls - 1)[0]
                        self.assertTrue(result['ok'], result.get('error'))
                        self.assertEqual(result['turn_id'], turn_id)
                        self.assertEqual(result['text'], 'A synthetic interpretation.')
                        prompt = next(item['content'] for item in reversed(
                            engine.client.chat_with_usage.call_args.args[0]) if item['role'] == 'user')
                        self.assertTrue(prompt.endswith('My question: ' + text))
                    else:
                        window.discuss_reading(desk.selected_passage(), text, desk.title.text())
                        self.assertEqual(desk.turn_id, '')
                        self.assertIn('1200', desk.status.text())
                    self.assertEqual(engine.client.chat_with_usage.call_count, calls)
                    self.assertEqual(desk.question.canonicalText(), text)

    def test_source_range_title_file_or_tab_changes_retire_capture_and_pending(self):
        for change in ('source', 'same_source', 'range', 'whole', 'title', 'file', 'tab'):
            for pending in (False, True):
                with self.subTest(change=change, pending=pending), self.window() as (window, engine):
                    desk, provider = self.prepare(window)
                    text = '😀 first\nSame😀 words.\n𐐀 middle\nSame😀 words.\nEnd.'
                    desk.source.setPlainText(text)
                    desk.title.setText('book')
                    if change != 'file':
                        first = self.select(desk, 'Same😀 words.')
                    desk.question.setPlainText('Keep the typed question.')
                    old = self.start(window, desk, provider)
                    recipient = window.reading_dictation.recipient
                    generation = desk.source_generation
                    if pending:
                        desk.question.setPlainText('Keep this edited question.')
                        self.finish(window, desk)
                        self.assertTrue(window.reading_dictation.pending)
                    before = desk.question.canonicalText()
                    if change in {'source', 'same_source'}:
                        desk.source.setPlainText(text + ('New text' if change == 'source' else ''))
                        self.assertGreater(desk.source_generation, generation)
                    elif change == 'range':
                        second = self.select(desk, 'Same😀 words.', 1)
                        self.assertNotEqual(first, second)
                    elif change == 'whole':
                        cursor = desk.source.textCursor()
                        cursor.clearSelection()
                        desk.source.setTextCursor(cursor)
                    elif change == 'title':
                        desk.title.setText('Another title')
                    elif change == 'file':
                        path = engine.db_path.parent / 'another' / 'book.txt'
                        path.parent.mkdir()
                        path.write_text(text, encoding='utf-8')
                        with patch('reading_desk.QFileDialog.getOpenFileName', return_value=(str(path), '')):
                            desk.open_button.click()
                        self.assertGreater(desk.source_generation, generation)
                        self.assertEqual(desk.title.text(), 'book')
                    else:
                        desk.tabs.setCurrentIndex(1)
                    self.assertFalse(window.voice_input.busy)
                    self.assertFalse(window.reading_dictation.pending)
                    self.assertEqual(desk.dictation_phase, '')
                    window.voice_input._complete(old, dict(ok=True, text='Late old question'))
                    window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Late routed question'))
                    self.assertEqual(desk.question.canonicalText(), before)
                    self.assertEqual(desk.writing.draft.canonicalText(), '')
                    engine.client.chat_with_usage.assert_not_called()

    def test_cursor_movement_in_whole_text_and_reverse_selection_keep_same_context(self):
        for scope in ('whole', 'selected'):
            with self.subTest(scope=scope), self.window() as (window, engine):
                desk, provider = self.prepare(window)
                if scope == 'selected':
                    self.select(desk, 'A lamp by the window.')
                before = desk.dictation_identity()
                self.start(window, desk, provider)
                cursor = desk.source.textCursor()
                if scope == 'whole':
                    cursor.setPosition(5)
                else:
                    start, end = cursor.selectionStart(), cursor.selectionEnd()
                    cursor.setPosition(end)
                    cursor.setPosition(start, QTextCursor.MoveMode.KeepAnchor)
                desk.source.setTextCursor(cursor)
                self.assertEqual(desk.dictation_identity(), before)
                self.assertTrue(window.voice_input.busy)
                self.finish(window, desk)
                self.assertEqual(desk.question.canonicalText(), provider.text)
                engine.client.chat_with_usage.assert_not_called()

    def test_composition_in_every_editor_blocks_recording_and_both_ask_paths(self):
        with self.window() as (window, engine):
            desk, _provider = self.prepare(window)
            for editor in (desk.question, desk.source, desk.title, window.input_box):
                QApplication.sendEvent(editor, QInputMethodEvent('组合输入', []))
                desk.dictate_button.click()
                desk.ask_button.click()
                window.discuss_reading('A line.', 'Do not send.', '')
                self.assertFalse(window.voice_input.busy)
                window.voice_input.provider_factory.assert_not_called()
                engine.client.chat_with_usage.assert_not_called()
                QApplication.sendEvent(editor, QInputMethodEvent('', []))

    def test_explicit_pending_discard_keeps_the_edited_question(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window)
            self.start(window, desk, provider)
            desk.question.setPlainText('Keep this question instead.')
            self.finish(window, desk)
            self.assertTrue(window.reading_dictation.pending)
            desk.discard_dictation_action.trigger()
            self.assertFalse(window.reading_dictation.pending)
            self.assertEqual(desk.question.canonicalText(), 'Keep this question instead.')
            self.assertTrue(desk.ask_button.isEnabled())
            engine.client.chat_with_usage.assert_not_called()

    def test_hide_close_escape_settings_shutdown_retire_old_capture_without_restart(self):
        for action in ('hide', 'close', 'escape', 'settings', 'shutdown'):
            with self.subTest(action=action), self.window() as (window, engine):
                desk, provider = self.prepare(window)
                desk.question.setPlainText('Keep my question.')
                old = self.start(window, desk, provider)
                recipient = window.reading_dictation.recipient
                if action == 'hide':
                    desk.hide()
                elif action == 'close':
                    desk.close()
                elif action == 'escape':
                    QTest.keyClick(desk, Qt.Key.Key_Escape)
                elif action == 'settings':
                    window.voice_input.configure(dict(language='zh'))
                else:
                    window.close()
                self.assertFalse(window.voice_input.busy)
                window.voice_input._complete(old, dict(ok=True, text='Late old question'))
                window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Late routed question'))
                self.assertEqual(desk.question.canonicalText(), 'Keep my question.')
                if action != 'shutdown':
                    window.open_reading_desk()
                    self.assertIs(window.reading_dialog, desk)
                    self.assertFalse(window.voice_input.busy)
                    self.assertEqual(window.voice_input.provider_factory.call_count, 1)
                engine.client.chat_with_usage.assert_not_called()

    def test_failure_cancel_retry_retire_paused_reading_and_preserve_music_stop(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window, fail=True)
            window.open_listening_desk()
            music = window.listening_dialog.music
            music.player_factory = music_tests.FakePlayer
            music.select(music_tests.wav_file(engine.db_path.parent))
            window.listening_dialog.play_button.click()
            window.speech.begin('reading-owned')
            window._reading_speech_turn = 'reading-owned'
            desk.set_reading(True)
            self.assertTrue(window.speech.pause('reading-owned'))
            admission = []
            def admit(_config):
                admission.append((window.speech.active_turn_id, music.player.state, dict(music.focus)))
                return provider
            window.voice_input.provider_factory.side_effect = admit
            self.start(window, desk, provider)
            self.assertEqual(admission[0][0], '')
            self.assertEqual(admission[0][1], QMediaPlayer.PlaybackState.PausedState)
            self.assertIn('input', admission[0][2])
            self.assertFalse(desk.reading)
            window.listening_dialog.stop_button.click()
            self.finish(window, desk)
            self.assertEqual(desk.question.canonicalText(), '')
            self.assertIn('No dictated question', desk.status.text())
            self.assertFalse(music.want_playing)
            self.assertEqual(music.player.play_count, 1)
            window.voice_input.provider_factory.side_effect = None
            cancelled = voice_tests.SyntheticSTT('Never insert this cancelled question.')
            window.voice_input.provider_factory.return_value = cancelled
            old = self.start(window, desk, cancelled)
            recipient = window.reading_dictation.recipient
            window.cancel_voice_input()
            window.listening_dialog.play_button.click()
            fresh = voice_tests.SyntheticSTT('Only the fresh question?')
            window.voice_input.provider_factory.return_value = fresh
            self.start(window, desk, fresh)
            for result in (dict(ok=True, text='Old question'), dict(ok=False, cancelled=True)):
                window.voice_input._complete(old, result)
                window.voice_input.routed_finished.emit(recipient, old, result)
            window.voice_input._receive(old, dict(kind='cancelled'))
            self.assertTrue(window.voice_input.busy)
            self.assertEqual(music.player.state, QMediaPlayer.PlaybackState.PausedState)
            window.listening_dialog.hide()
            plays = music.player.play_count
            self.finish(window, desk)
            self.assertEqual(desk.question.canonicalText(), fresh.text)
            self.assertEqual(music.player.play_count, plays)
            self.assertFalse(music.want_playing)
            self.assertEqual(window.speech.active_turn_id, '')
            self.assertFalse(desk.reading)
            engine.client.chat_with_usage.assert_not_called()
            self.reply(engine)
            desk.ask_button.click()
            self.wait(lambda: not desk.turn_id and desk.reply.toPlainText() == 'A synthetic interpretation.')
            engine.client.chat_with_usage.assert_called_once()

    def test_other_recipient_cannot_be_stolen_or_reenter_the_reading_question(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window)
            window.open_table_desk()
            table = window.table_dialog
            table.place()
            table.back()
            table.dictate_button.click()
            self.wait(provider.entered.is_set)
            old, recipient = window.voice_input.generation, window.table_dictation.recipient
            desk.dictate_button.click()
            self.assertEqual(window.voice_input.provider_factory.call_count, 1)
            window.cancel_voice_input()
            fresh = voice_tests.SyntheticSTT('Only the reading question?')
            window.voice_input.provider_factory.return_value = fresh
            self.start(window, desk, fresh)
            window.voice_input._complete(old, dict(ok=True, text='Old table words'))
            window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Old routed words'))
            self.finish(window, desk)
            self.assertEqual(desk.question.canonicalText(), fresh.text)
            self.assertEqual(table.thought.toPlainText(), '')
            engine.client.chat_with_usage.assert_not_called()


if __name__ == '__main__':
    unittest.main()
