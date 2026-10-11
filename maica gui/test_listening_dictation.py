"""Deliberate song associations with synthetic STT/audio and temporary state."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QLabel
from image_attachments import ImageAttachment
import test_listening_desk as music_tests
import test_table_dictation as voice_tests
import test_writing_revision as revision_tests


class ListeningDictationTests(unittest.TestCase):
    def wait(self, predicate):
        deadline = time.monotonic() + 8
        while not predicate() and time.monotonic() < deadline:
            QApplication.processEvents()
            # Yield to Python providers/workers instead of repeatedly holding
            # the GIL in QTest's native wait while their results are pending.
            time.sleep(0.005)
        self.assertTrue(predicate())

    @contextmanager
    def window(self):
        with tempfile.TemporaryDirectory(prefix='maica-song-voice-') as tmp:
            with revision_tests.RevisionWindowTests.window(self, Path(tmp) / 'test.db') as resources:
                yield resources

    def prepare(self, window, text='A road I remember.', *, fail=False):
        provider = voice_tests.SyntheticSTT(text, fail=fail)
        window.voice_input.provider_factory = Mock(return_value=provider)
        window.open_listening_desk()
        desk = window.listening_dialog
        desk.music.player_factory = music_tests.FakePlayer
        return desk, provider

    def start(self, window, desk, provider):
        desk.dictate_button.click()
        self.wait(provider.entered.is_set)
        self.wait(lambda: window.voice_input.phase == 'listening')
        return window.voice_input.generation

    def finish(self, window, desk):
        desk.dictate_button.click()
        self.wait(lambda: not window.voice_input.busy)

    def test_explicit_capture_and_finish_touch_only_reviewable_thought(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window, '  A spoken association / 口述感想  ')
            window.input_box.setPlainText('Keep my main draft.')
            marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
            window.image_composer.images = [marker]
            window.open_table_desk()
            window.table_dialog.thought.setPlainText('Keep my table thought.')
            window.open_reading_desk()
            writing = window.reading_dialog.writing
            writing.draft.setPlainText('Keep my unapplied fragment.')
            desk.title.setText('My own title')
            desk.note.setPlainText('A beginning.')
            affection = engine.store.affection()
            legacy = QSignalSpy(window.voice_input.finished)
            self.assertTrue(any('STT (possibly cloud)' in label.text() for label in desk.findChildren(QLabel)))
            self.assertIs(desk.dictate_button.menu(), desk.dictation_menu)
            self.assertFalse(window.voice_input.busy)
            window.voice_input.provider_factory.assert_not_called()
            self.start(window, desk, provider)
            self.assertTrue(desk.note.isReadOnly())
            self.assertTrue(desk.title.isReadOnly())
            self.assertFalse(desk.choose_button.isEnabled())
            self.assertFalse(desk.ask_button.isEnabled())
            self.assertEqual(desk.note.toPlainText(), 'A beginning.')  # No partial transcript adoption.
            desk.ask()
            window.discuss_song()
            engine.client.chat_with_usage.assert_not_called()
            self.finish(window, desk)
            self.assertEqual(desk.note.toPlainText(), 'A beginning.\n' + provider.text)
            self.assertEqual(desk.title.text(), 'My own title')
            self.assertFalse(desk.note.isReadOnly())
            self.assertTrue(desk.ask_button.isEnabled())
            self.assertEqual(window.input_box.toPlainText(), 'Keep my main draft.')
            self.assertIs(window.image_composer.images[0], marker)
            self.assertEqual(window.table_dialog.thought.toPlainText(), 'Keep my table thought.')
            self.assertEqual(writing.draft.canonicalText(), 'Keep my unapplied fragment.')
            self.assertEqual(writing.parts, [])
            self.assertEqual(legacy.count(), 0)
            self.assertFalse(window.voice_conversation)
            self.assertFalse(window.voice_input.provider_factory.call_args.args[0]['stt_auto_finish'])
            self.assertEqual(engine.store.recent_messages(), [])
            self.assertEqual(engine.store.all_memories(), [])
            self.assertEqual(engine.store.affection(), affection)
            engine.client.chat_with_usage.assert_not_called()

    def test_music_yields_before_provider_admission_and_manual_stop_is_respected(self):
        with self.window() as (window, engine), tempfile.TemporaryDirectory(prefix='maica-voice-music-') as tmp:
            desk, provider = self.prepare(window)
            desk.music.select(music_tests.wav_file(tmp))
            desk.play_button.click()
            player = desk.music.player
            observed = []
            def admit(_config):
                observed.append((player.state, dict(desk.music.focus)))
                return provider
            window.voice_input.provider_factory.side_effect = admit
            window.stop_tts = Mock(wraps=window.stop_tts)
            self.start(window, desk, provider)
            self.assertEqual(observed[0][0], QMediaPlayer.PlaybackState.PausedState)
            self.assertIn('input', observed[0][1])
            window.stop_tts.assert_called_once()
            self.assertEqual(player.play_count, 1)
            self.finish(window, desk)
            self.assertEqual(player.play_count, 2)
            next_provider = voice_tests.SyntheticSTT('A second thought.')
            window.voice_input.provider_factory.side_effect = None
            window.voice_input.provider_factory.return_value = next_provider
            self.start(window, desk, next_provider)
            self.assertTrue(desk.stop_button.isEnabled())
            desk.stop_button.click()
            self.finish(window, desk)
            self.assertEqual(player.play_count, 2)
            self.assertFalse(desk.music.want_playing)
            self.assertFalse(desk.music.focus)
            engine.client.chat_with_usage.assert_not_called()

    def test_ime_and_changed_draft_hold_complete_words_for_insert_or_discard(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window, '😀 An entire thought / 一整句想法')
            for editor in (desk.title, desk.note, window.input_box):
                QApplication.sendEvent(editor, QInputMethodEvent('组合', []))
                desk.dictate_button.click()
                window.voice_input.provider_factory.assert_not_called()
                QApplication.sendEvent(editor, QInputMethodEvent('', []))
            self.start(window, desk, provider)
            desk.note.setPlainText('Changed draft.')
            QApplication.sendEvent(desk.note, QInputMethodEvent('组合', []))
            self.finish(window, desk)
            self.assertEqual(desk.dictation_phase, 'pending')
            self.assertEqual(desk.note.toPlainText(), 'Changed draft.')
            desk.ask()
            window.discuss_song()
            desk.dictate_button.click()
            self.assertEqual(desk.note.toPlainText(), 'Changed draft.')
            QApplication.sendEvent(desk.note, QInputMethodEvent('', []))
            desk.dictate_button.click()
            combined = 'Changed draft.\n' + provider.text
            self.assertEqual(desk.note.toPlainText(), combined)
            desk.note.undo()
            self.assertEqual(desk.note.toPlainText(), 'Changed draft.')
            desk.note.redo()
            self.assertEqual(desk.note.toPlainText(), combined)
            next_provider = voice_tests.SyntheticSTT('Discard only these words.')
            window.voice_input.provider_factory.return_value = next_provider
            self.start(window, desk, next_provider)
            desk.note.setPlainText('Keep this typed edit.')
            self.finish(window, desk)
            self.assertTrue(desk.discard_dictation_action.isEnabled())
            desk.discard_dictation_action.trigger()
            self.assertEqual(desk.note.toPlainText(), 'Keep this typed edit.')
            self.assertEqual(desk.dictation_phase, '')
            self.assertFalse(window.listening_dictation.pending)
            engine.client.chat_with_usage.assert_not_called()

    def test_oversized_recognition_is_preserved_for_editing_not_silently_shared(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window, '大' * 1601)
            self.start(window, desk, provider)
            self.finish(window, desk)
            self.assertEqual(desk.note.toPlainText(), provider.text)
            self.assertIn('Shorten it to 1600', desk.status.text())
            desk.ask_button.click()
            engine.client.chat_with_usage.assert_not_called()
            self.assertEqual(engine.store.recent_messages(), [])

    def test_canonical_direct_append_and_pending_insert_have_one_step_undo(self):
        for pending in (False, True):
            with self.subTest(pending=pending), self.window() as (window, engine):
                spoken = '𐐀 Another\u00a0thought\r\nnext\u2028still\u2029end'
                desk, provider = self.prepare(window, spoken)
                original = '😀 Keep\u00a0this\r\nsource\u2028still\u2029end'
                desk.note.setPlainText(original)
                self.start(window, desk, provider)
                before = 'Changed\u00a0draft\r\nnext\u2028line\u2029end' if pending else original
                if pending:
                    desk.note.setPlainText(before)
                self.finish(window, desk)
                if pending:
                    self.assertEqual(desk.dictation_phase, 'pending')
                    self.assertEqual(desk.note.canonicalText(), before)
                    desk.dictate_button.click()
                combined = before + '\n' + spoken
                self.assertEqual(desk.note.canonicalText(), combined)
                self.assertNotEqual(desk.note.toPlainText(), combined)
                self.assertEqual(json.loads(desk.prompt('en').split('\n', 1)[1])['my_association'], combined)
                desk.note.undo()
                self.assertEqual(desk.note.canonicalText(), before)
                desk.note.redo()
                self.assertEqual(desk.note.canonicalText(), combined)
                engine.client.chat_with_usage.assert_not_called()

    def test_canonical_and_non_bmp_length_limits_use_actual_share_and_direct_path(self):
        with self.window() as (window, engine):
            desk, _provider = self.prepare(window)
            calls = 0
            results = QSignalSpy(window.worker.finished)
            for text, allowed in (('x' * 799 + '\r\n' + 'x' * 800, False),
                                  ('x' * 799 + '\r\n' + 'x' * 799, True),
                                  ('😀' * 1601, False), ('😀' * 1600, True)):
                with self.subTest(length=len(text), allowed=allowed):
                    desk.note.clear()
                    provider = voice_tests.SyntheticSTT(text)
                    window.voice_input.provider_factory.return_value = provider
                    self.start(window, desk, provider)
                    self.finish(window, desk)
                    self.assertEqual(desk.note.canonicalText(), text)
                    engine.client.chat_with_usage.return_value = dict(
                        content=json.dumps(dict(text='A synthetic reply.', emotion='gentle', action={})),
                        complete=True, usage={})
                    desk.ask_button.click()
                    if allowed:
                        calls += 1
                        turn_id = desk.turn_id
                        self.assertTrue(turn_id)
                        self.wait(lambda: not desk.turn_id and results.count() == calls)
                        result = results.at(calls - 1)[0]
                        self.assertEqual(result['turn_id'], turn_id)
                        self.assertTrue(result['ok'], result.get('error'))
                        self.assertEqual(result['text'], 'A synthetic reply.')
                        self.assertEqual(engine.client.chat_with_usage.call_count, calls,
                                         (len(text), text[:10], desk.status.text()))
                        sent = engine.client.chat_with_usage.call_args.args[0]
                        prompt = next(item['content'] for item in reversed(sent) if item['role'] == 'user')
                        self.assertEqual(json.loads(prompt.split('\n', 1)[1])['my_association'], text)
                    else:
                        window.discuss_song()
                        self.assertEqual(desk.turn_id, '')
                        self.assertEqual(engine.client.chat_with_usage.call_count, calls)
                        with self.assertRaises(ValueError):
                            desk.prompt('en')

    def test_failed_then_cancelled_capture_retries_on_new_same_title_song_without_stale_focus(self):
        with self.window() as (window, engine), tempfile.TemporaryDirectory(prefix='maica-song-retry-') as tmp:
            desk, provider = self.prepare(window, fail=True)
            desk.title.setText('The same user title')
            path_a = music_tests.wav_file(tmp, 'a.wav')
            path_b = music_tests.wav_file(tmp, 'b.wav')
            desk.music.select(path_a)
            desk.play_button.click()
            self.start(window, desk, provider)
            self.finish(window, desk)
            self.assertEqual(desk.note.canonicalText(), '')
            self.assertIn('No dictated thought', desk.status.text())
            cancelled = voice_tests.SyntheticSTT('Do not insert the old A thought.')
            window.voice_input.provider_factory.return_value = cancelled
            old = self.start(window, desk, cancelled)
            recipient = window.listening_dictation.recipient
            window.cancel_voice_input()
            with patch('listening_desk.QFileDialog.getOpenFileName', return_value=(str(path_b), '')):
                desk.choose_button.click()
            self.assertEqual(desk.music.path, path_b)
            self.assertEqual(desk.title.text(), 'The same user title')
            desk.play_button.click()
            player_b = desk.music.player
            fresh = voice_tests.SyntheticSTT('Only the new B association.')
            window.voice_input.provider_factory.return_value = fresh
            self.start(window, desk, fresh)
            new_recipient = window.listening_dictation.recipient
            self.assertNotEqual(recipient, new_recipient)
            for result in (dict(ok=True, text='Late A thought'), dict(ok=False, cancelled=True)):
                window.voice_input._complete(old, result)
                window.voice_input.routed_finished.emit(recipient, old, result)
            window.voice_input._receive(old, dict(kind='cancelled'))
            self.assertTrue(window.voice_input.busy)
            self.assertEqual(window.listening_dictation.recipient, new_recipient)
            self.assertEqual(player_b.state, QMediaPlayer.PlaybackState.PausedState)
            self.assertEqual(player_b.play_count, 1)
            self.assertIn('input', desk.music.focus)
            self.assertEqual(desk.note.canonicalText(), '')
            self.finish(window, desk)
            self.assertEqual(desk.note.canonicalText(), fresh.text)
            self.assertEqual(player_b.play_count, 2)
            self.assertEqual(player_b.state, QMediaPlayer.PlaybackState.PlayingState)
            engine.client.chat_with_usage.assert_not_called()
            engine.client.chat_with_usage.return_value = dict(
                content=json.dumps(dict(text='A fresh synthetic reply.', emotion='gentle', action={})),
                complete=True, usage={})
            desk.ask_button.click()
            self.wait(lambda: not desk.turn_id and desk.reply.toPlainText() == 'A fresh synthetic reply.')
            engine.client.chat_with_usage.assert_called_once()

    def test_track_or_title_changes_retire_capture_and_waiting_insertion(self):
        for change in ('song', 'title'):
            for pending in (False, True):
                with self.subTest(change=change, pending=pending), self.window() as (window, engine):
                    desk, provider = self.prepare(window)
                    old = self.start(window, desk, provider)
                    recipient = window.listening_dictation.recipient
                    desk.note.setPlainText('Keep this edit.')
                    if pending:
                        self.finish(window, desk)
                        self.assertTrue(window.listening_dictation.pending)
                    if change == 'title':
                        desk.title.setText('A different context')
                    else:
                        desk.music.select(music_tests.wav_file(engine.db_path.parent))
                    self.assertFalse(window.voice_input.busy)
                    self.assertFalse(window.listening_dictation.pending)
                    self.assertEqual(desk.dictation_phase, '')
                    window.voice_input._complete(old, dict(ok=True, text='Late old context'))
                    window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Late routed context'))
                    self.assertEqual(desk.note.toPlainText(), 'Keep this edit.')
                    engine.client.chat_with_usage.assert_not_called()

    def test_hide_close_escape_settings_and_shutdown_reject_old_results_and_autorestart(self):
        for action in ('hide', 'close', 'escape', 'settings', 'shutdown'):
            with self.subTest(action=action), self.window() as (window, engine):
                desk, provider = self.prepare(window)
                desk.music.select(music_tests.wav_file(engine.db_path.parent))
                desk.play_button.click()
                player = desk.music.player
                desk.note.setPlainText('Keep my association.')
                old = self.start(window, desk, provider)
                recipient = window.listening_dictation.recipient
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
                window.voice_input._complete(old, dict(ok=True, text='Late words'))
                window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Late routed words'))
                self.assertEqual(desk.note.toPlainText(), 'Keep my association.')
                if action != 'shutdown':
                    plays = player.play_count
                    window.open_listening_desk()
                    self.assertEqual(player.play_count, plays)
                    self.assertEqual(window.voice_input.provider_factory.call_count, 1)
                    if action != 'settings':
                        self.assertFalse(desk.music.want_playing)
                engine.client.chat_with_usage.assert_not_called()

    def test_other_recipient_and_old_generation_cannot_be_stolen(self):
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
            provider = voice_tests.SyntheticSTT('Only this association.')
            window.voice_input.provider_factory.return_value = provider
            self.start(window, desk, provider)
            window.voice_input._complete(old, dict(ok=True, text='Old table words'))
            window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Old routed table words'))
            self.finish(window, desk)
            self.assertEqual(desk.note.toPlainText(), provider.text)
            self.assertEqual(table.thought.toPlainText(), '')
            self.assertEqual(window.input_box.toPlainText(), '')
            engine.client.chat_with_usage.assert_not_called()

    def test_provider_failure_and_explicit_cancel_preserve_typed_association(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window, fail=True)
            desk.note.setPlainText('My own typed thought.')
            self.start(window, desk, provider)
            self.finish(window, desk)
            self.assertIn('No dictated thought', desk.status.text())
            self.assertEqual(desk.note.toPlainText(), 'My own typed thought.')
            provider = voice_tests.SyntheticSTT('Do not insert this.')
            window.voice_input.provider_factory.return_value = provider
            self.start(window, desk, provider)
            window.cancel_voice_input()
            self.assertEqual(desk.dictation_phase, '')
            self.assertEqual(desk.note.toPlainText(), 'My own typed thought.')
            self.assertFalse(window.voice_conversation)
            self.assertEqual(window.voice_input.provider_factory.call_count, 2)
            engine.client.chat_with_usage.assert_not_called()

    def test_explicit_dictation_retires_paused_manual_reading_without_resuming_it(self):
        with self.window() as (window, engine):
            window.open_reading_desk()
            reading = window.reading_dialog
            reading.source.setPlainText('Keep this selected source.')
            window.speech.begin('reading-owned')  # No queued audio, synthesis or device.
            window._reading_speech_turn = 'reading-owned'
            reading.set_reading(True)
            self.assertTrue(window.speech.pause('reading-owned'))
            self.assertTrue(reading.reading_paused)
            desk, provider = self.prepare(window)
            self.assertEqual(window.speech.active_turn_id, 'reading-owned')
            self.start(window, desk, provider)
            self.assertEqual(window.speech.active_turn_id, '')
            self.assertFalse(reading.reading)
            self.finish(window, desk)
            self.assertEqual(reading.source.toPlainText(), 'Keep this selected source.')
            self.assertEqual(window.speech.active_turn_id, '')
            self.assertFalse(reading.reading)
            self.assertFalse(window.voice_input.busy)
            self.assertEqual(desk.note.toPlainText(), provider.text)
            engine.client.chat_with_usage.assert_not_called()

    def test_two_bilingual_spoken_associations_only_share_on_explicit_invitation(self):
        with self.window() as (window, engine):
            desk, _provider = self.prepare(window)
            window.input_box.setPlainText('Unsent main draft / 草稿')
            marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
            window.image_composer.images = [marker]
            desk.title.setText('My chosen title')
            for index, language, thought, text in (
                (0, 'en', 'It brings back a road near home.', 'What did you notice along that road?'),
                (1, 'zh', '让我想起放学回家那条路。', '那条路上，有没有一个让你停下来的地方？'),
            ):
                window.current_config['language'] = engine.config['language'] = language
                window.voice_input.configure(dict(language=language))
                desk.note.clear()
                provider = voice_tests.SyntheticSTT(thought)
                window.voice_input.provider_factory.return_value = provider
                self.start(window, desk, provider)
                self.finish(window, desk)
                self.assertEqual(desk.note.toPlainText(), thought)
                self.assertEqual(engine.client.chat_with_usage.call_count, index)
                self.assertEqual(len(engine.store.recent_messages()), index * 2)
                engine.client.chat_with_usage.return_value = dict(
                    content=json.dumps(dict(text=text, emotion='gentle', action={})), complete=True, usage={})
                desk.ask_button.click()
                self.wait(lambda: not desk.turn_id and desk.reply.toPlainText() == text)
                sent = engine.client.chat_with_usage.call_args.args[0]
                prompt = next(item['content'] for item in reversed(sent) if item['role'] == 'user')
                self.assertEqual(json.loads(prompt.splitlines()[1]),
                                 dict(chosen_title='My chosen title', my_association=thought))
                self.assertNotIn(str(engine.db_path.parent), prompt)
                self.assertEqual(window.input_box.toPlainText(), 'Unsent main draft / 草稿')
                self.assertIs(window.image_composer.images[0], marker)
                self.assertTrue(desk.dictate_button.isEnabled())
            self.assertEqual(engine.client.chat_with_usage.call_count, 2)
            self.assertEqual(len(engine.store.recent_messages()), 4)


if __name__ == '__main__':
    unittest.main()
