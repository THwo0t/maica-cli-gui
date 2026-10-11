"""Spoken return-thread questions; synthetic providers and temporary state only."""
from copy import deepcopy
from contextlib import closing
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication
from creative_writing import format_work
from data_portability import export_user_data
from image_composer import prepare_image
from return_threads import PROFILE_KEY, change_thread, encode_threads, snapshot
from store import Store
import test_daily_flow as daily_tests
import test_listening_desk as music_tests
import test_table_dictation as voice_tests


class ThreadDictationTests(unittest.TestCase):
    window = daily_tests.DailyFlowTests.window
    wait = daily_tests.DailyFlowTests.wait

    def prepare(self, window, engine, text='A spoken question.', *, creative=False, fail=False):
        fields = dict(title='A saved window', text='A lamp waits by the window.', note='A saved note.')
        if creative:
            work = [dict(author='you', text='A\u00a0window\r\nwaits\u2028here\u2029.', edited=False),
                    dict(author='monika', text='A small leaf.', edited=True)]
            fields.update(work=work, text=format_work(work), purpose='creative')
        state = snapshot(engine.store)
        saved = change_thread(engine.store, 'save', fields, state['state'])
        window.open_return_threads()
        desk = window.return_threads_dialog
        self.wait(lambda: not desk.pending and desk.state is not None)
        desk.load_item(saved['selected_id'])
        provider = voice_tests.SyntheticSTT(text, fail=fail)
        window.voice_input.provider_factory = Mock(return_value=provider)
        return desk, provider

    def start(self, window, desk, provider):
        desk.dictate_button.click()
        self.wait(provider.entered.is_set)
        self.wait(lambda: window.voice_input.phase == 'listening')
        return window.voice_input.generation

    def finish(self, window, desk):
        desk.dictate_button.click()
        self.wait(lambda: not window.voice_input.busy)

    def test_explicit_capture_targets_only_question_and_never_saves_or_continues(self):
        with self.window() as (window, engine, base, _player, _calls):
            desk, provider = self.prepare(window, engine, '  Why\u00a0here?\r\nNext\u2028still\u2029end  ')
            saved = snapshot(engine.store)
            window.input_box.setPlainText('Keep the main draft / \u8349\u7a3f')
            from PySide6.QtGui import QImage
            image = QImage(2, 2, QImage.Format.Format_RGB32)
            image.fill(Qt.GlobalColor.white)
            image_path = base / 'synthetic-draft.jpg'
            self.assertTrue(image.save(str(image_path), 'JPEG'))
            attachment = prepare_image(image_path)
            window.image_composer.images = [attachment]
            original = 'Typed\u00a0question\r\nnext\u2028end\u2029.'
            desk.question.setPlainText(original)
            legacy = QSignalSpy(window.voice_input.finished)
            requests = QSignalSpy(window.thread_storage_requested)
            window.voice_input.provider_factory.assert_not_called()
            self.start(window, desk, provider)
            self.assertIn('saved-thread question', window.listen_button.toolTip())
            self.assertIn('saved-thread question', window.root_widget.voice_status.text())
            self.assertTrue(desk.question.isReadOnly())
            for button in (desk.save_button, desk.delete_button, desk.continue_button, desk.write_button):
                self.assertFalse(button.isEnabled())
            desk.request_discussion()
            window.discuss_return_thread()
            desk.request_storage('save')
            self.assertEqual(requests.count(), 0)
            self.assertIs(window.voice_input.provider_factory.call_args.args[0]['stt_auto_finish'], False)
            window.listen_button.click()
            self.wait(lambda: not window.voice_input.busy)
            self.assertEqual(desk.question.canonicalText(), original + '\n' + provider.text)
            self.assertFalse(desk.question.isReadOnly())
            self.assertEqual(snapshot(engine.store), saved)
            self.assertEqual(legacy.count(), 0)
            self.assertEqual(window.input_box.toPlainText(), 'Keep the main draft / \u8349\u7a3f')
            self.assertIs(window.image_composer.images[0], attachment)
            self.assertIn('main chat draft', window.listen_button.toolTip())
            engine.client.chat_with_usage.assert_not_called()

    def test_pending_ime_insert_discard_and_undo_preserve_complete_source(self):
        for pending in (False, True):
            with self.subTest(pending=pending), self.window() as (window, engine, *_):
                spoken = '\U00010400 Why\u00a0here?\r\nNext\u2028still\u2029end'
                desk, provider = self.prepare(window, engine, spoken)
                before = '\U0001f600 Typed\u00a0question\r\nnext\u2028end\u2029.'
                desk.question.setPlainText(before)
                self.start(window, desk, provider)
                if pending:
                    before = 'Edited ' + before
                    desk.question.setPlainText(before)
                    QApplication.sendEvent(desk.question, QInputMethodEvent('\u7ec4\u5408\u8f93\u5165', []))
                self.finish(window, desk)
                if pending:
                    self.assertEqual(desk.dictation_phase, 'pending')
                    desk.dictate_button.click()
                    self.assertEqual(desk.question.canonicalText(), before)
                    self.assertFalse(desk.continue_button.isEnabled())
                    QApplication.sendEvent(desk.question, QInputMethodEvent('', []))
                    desk.dictate_button.click()
                self.assertEqual(desk.question.canonicalText(), before + '\n' + spoken)
                desk.question.undo()
                self.assertEqual(desk.question.canonicalText(), before)
                desk.question.redo()
                self.assertEqual(desk.question.canonicalText(), before + '\n' + spoken)
                self.start(window, desk, provider)
                desk.question.setPlainText('A changed draft.')
                self.finish(window, desk)
                self.assertTrue(window.thread_dictation.pending)
                desk.discard_dictation_action.trigger()
                self.assertFalse(window.thread_dictation.pending)
                self.assertEqual(desk.question.canonicalText(), 'A changed draft.')
                engine.client.chat_with_usage.assert_not_called()

    def test_context_changes_retire_capture_and_pending_with_no_late_insertion(self):
        for pending in (False, True):
            for change in ('source', 'title', 'note', 'same_entry', 'other_entry', 'new', 'filter', 'hide'):
                with self.subTest(pending=pending, change=change), self.window() as (window, engine, *_):
                    desk, provider = self.prepare(window, engine)
                    if change == 'other_entry':
                        # Same title/body/note, different UUID: identity is not text similarity.
                        added = change_thread(engine.store, 'save', desk.fields(), snapshot(engine.store)['state'])
                        other_id = added['selected_id']
                        desk.reload_button.click()
                        self.wait(lambda: not desk.pending)
                    old = self.start(window, desk, provider)
                    recipient = window.thread_dictation.recipient
                    desk.question.setPlainText('Review my changed question.')
                    if pending:
                        self.finish(window, desk)
                        self.assertTrue(window.thread_dictation.pending)
                    if change in {'source', 'note'}:
                        getattr(desk, change).insertPlainText('Changed ')
                    elif change == 'title':
                        desk.title.setText('Another title')
                    elif change == 'same_entry':
                        desk.load_item(desk.selected_id)
                    elif change == 'other_entry':
                        entry = next(desk.list.item(i) for i in range(desk.list.count())
                                     if desk.list.item(i).data(Qt.ItemDataRole.UserRole) == other_id)
                        QTest.mouseClick(desk.list.viewport(), Qt.MouseButton.LeftButton,
                                         pos=desk.list.visualItemRect(entry).center())
                        self.assertEqual(desk.selected_id, other_id)
                    elif change == 'new':
                        desk.new_button.click()
                    elif change == 'filter':
                        desk.filter.setCurrentIndex(1)
                    else:
                        desk.hide()
                    expected = desk.question.canonicalText()
                    self.assertFalse(window.voice_input.busy)
                    self.assertFalse(window.thread_dictation.pending)
                    window.voice_input._complete(old, dict(ok=True, text='Late wrong words'))
                    window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Late routed words'))
                    self.assertEqual(desk.question.canonicalText(), expected)
                    engine.client.chat_with_usage.assert_not_called()

    def test_unsaved_closed_dirty_or_loading_thread_cannot_start(self):
        with self.window() as (window, engine, *_):
            desk, provider = self.prepare(window, engine)
            identifier = desk.selected_id
            desk.title.setText('Unsaved change')
            window.thread_dictation.toggle()
            window.voice_input.provider_factory.assert_not_called()
            desk.load_item(identifier)
            desk.pending = 'loading'
            window.thread_dictation.toggle()
            desk.pending = ''
            desk.new_thread('An unsaved thread')
            window.thread_dictation.toggle()
            desk.load_item(identifier)
            desk.items[0]['closed'] = True
            desk.update_controls()
            window.thread_dictation.toggle()
            window.voice_input.provider_factory.assert_not_called()
            engine.client.chat_with_usage.assert_not_called()

    def test_close_escape_settings_shutdown_cancel_old_capture(self):
        for change in ('close', 'escape', 'settings', 'shutdown'):
            with self.subTest(change=change), self.window() as (window, engine, *_):
                desk, provider = self.prepare(window, engine)
                desk.question.setPlainText('Keep this question.')
                old = self.start(window, desk, provider)
                recipient = window.thread_dictation.recipient
                if change == 'close':
                    desk.close()
                elif change == 'escape':
                    QTest.keyClick(desk, Qt.Key.Key_Escape)
                elif change == 'settings':
                    window.voice_input.configure(dict(language='zh'))
                else:
                    window.close()
                self.assertFalse(window.voice_input.busy)
                window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Late old question'))
                self.assertEqual(desk.question.canonicalText(), 'Keep this question.')
                engine.client.chat_with_usage.assert_not_called()

    def test_actual_preview_replace_reload_retires_capture_or_pending_even_for_identical_words(self):
        for pending in (False, True):
            with self.subTest(pending=pending), self.window() as (window, engine, base, *_):
                desk, provider = self.prepare(window, engine, creative=True)
                original = deepcopy(desk.items[0])
                incoming = base / 'incoming.zip'
                with closing(Store(base / 'incoming.db')) as donor:
                    fields = {key: original[key] for key in ('title', 'text', 'note', 'work', 'purpose')}
                    saved = change_thread(donor, 'save', fields, snapshot(donor)['state'])
                    if pending:
                        # Identical UUID/words must still belong to the new DB epoch.
                        saved['items'][0]['id'] = original['id']
                        donor.set_profile_value(PROFILE_KEY, encode_threads(saved['items']))
                    imported_id = saved['items'][0]['id']
                    export_user_data(donor, incoming)
                engine.config['database_reset_password'] = 'temporary-review-password'
                old = self.start(window, desk, provider)
                recipient = window.thread_dictation.recipient
                desk.question.setPlainText('Keep this reviewable question.')
                if pending:
                    self.finish(window, desk)
                    self.assertTrue(window.thread_dictation.pending)
                with patch.object(window, 'confirm_import_preview') as confirm:
                    window.user_data_preview_requested.emit(str(incoming))
                    self.wait(lambda: confirm.call_count == 1)
                    preview = confirm.call_args.args[0]['import_preview']
                replies = QSignalSpy(window.worker.data_ready)
                refresh = QSignalSpy(window.thread_storage_requested)
                loads = QSignalSpy(window.worker.threads_ready)
                window.user_data_import_requested.emit(str(incoming), dict(
                    fingerprint=preview['fingerprint'], replace=True,
                    replacement_confirmed=True, password='temporary-review-password'))
                self.wait(lambda: any(replies.at(i)[0].get('action') == 'import_user_data'
                                      for i in range(replies.count())))
                result = next(replies.at(i)[0] for i in range(replies.count())
                              if replies.at(i)[0].get('action') == 'import_user_data')
                self.assertTrue(result['ok'], result.get('error'))
                # data_ready is emitted in the worker; wait for the actual GUI
                # callback's refresh request before inspecting main-thread state.
                self.wait(lambda: refresh.count() == 1)
                self.assertEqual(refresh.at(0)[0], 'load')
                self.assertFalse(window.voice_input.busy)
                self.assertFalse(window.thread_dictation.pending)
                self.wait(lambda: not desk.pending and loads.count() == 1)
                loaded = loads.at(0)[0]
                self.assertTrue(loaded['ok'], loaded.get('error'))
                self.assertEqual(loaded['request_id'], refresh.at(0)[1]['request_id'])
                self.assertEqual(desk.items[0]['id'], imported_id)
                self.assertEqual(desk.state, snapshot(engine.store)['state'])
                self.assertNotEqual(desk.state['epoch'], preview['database_state']['epoch'])
                expected = desk.question.canonicalText()
                window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Late pre-import words'))
                self.assertEqual(desk.question.canonicalText(), expected)
                self.assertEqual(desk.items[0]['work'], original['work'])
                self.assertEqual(snapshot(engine.store)['items'][0]['id'], imported_id)
                engine.client.chat_with_usage.assert_not_called()

    def test_successful_import_with_failed_shelf_load_waits_for_owned_reload_before_capture(self):
        with self.window() as (window, engine, base, *_):
            desk, provider = self.prepare(window, engine, creative=True)
            incoming = base / 'same-page.zip'
            export_user_data(engine.store, incoming)
            engine.config['database_reset_password'] = 'temporary-review-password'
            self.start(window, desk, provider)
            desk.question.setPlainText('Keep my question after import.')
            self.finish(window, desk)
            self.assertTrue(window.thread_dictation.pending)
            with patch.object(window, 'confirm_import_preview') as confirm:
                window.user_data_preview_requested.emit(str(incoming))
                self.wait(lambda: confirm.call_count == 1)
                preview = confirm.call_args.args[0]['import_preview']
            loads = QSignalSpy(window.worker.threads_ready)
            with patch('engine_worker.thread_snapshot', side_effect=ValueError('Synthetic shelf load failure')):
                window.user_data_import_requested.emit(str(incoming), dict(
                    fingerprint=preview['fingerprint'], replace=True,
                    replacement_confirmed=True, password='temporary-review-password'))
                self.wait(lambda: loads.count() == 1 and not desk.pending)
            self.assertFalse(loads.at(0)[0]['ok'])
            self.assertIsNone(desk.state)
            self.assertFalse(window.thread_dictation.pending)
            self.assertFalse(desk.dictate_button.isEnabled())
            self.assertFalse(desk.continue_button.isEnabled())
            self.assertEqual(desk.question.canonicalText(), 'Keep my question after import.')
            calls = window.voice_input.provider_factory.call_count
            window.thread_dictation.toggle()
            window.discuss_return_thread()
            self.assertEqual(window.voice_input.provider_factory.call_count, calls)
            engine.client.chat_with_usage.assert_not_called()
            requests = QSignalSpy(window.thread_storage_requested)
            desk.reload_button.click()
            self.wait(lambda: loads.count() == 2 and not desk.pending)
            self.assertTrue(loads.at(1)[0]['ok'])
            self.assertEqual(loads.at(1)[0]['request_id'], requests.at(0)[1]['request_id'])
            self.assertEqual(desk.state, snapshot(engine.store)['state'])
            self.assertTrue(desk.dictate_button.isEnabled())
            self.assertEqual(desk.question.canonicalText(), 'Keep my question after import.')
            self.start(window, desk, provider)
            window.cancel_voice_input()

    def test_failure_retry_takes_audio_focus_before_provider_and_respects_music_stop(self):
        with self.window() as (window, engine, *_):
            desk, provider = self.prepare(window, engine, fail=True)
            window.open_reading_desk()
            window.open_listening_desk()
            music = window.listening_dialog.music
            music.player_factory = music_tests.FakePlayer
            music.select(music_tests.wav_file(engine.db_path.parent))
            window.listening_dialog.play_button.click()
            window.speech.begin('reading-old')
            window._reading_speech_turn = 'reading-old'
            window.reading_dialog.set_reading(True)
            self.assertTrue(window.speech.pause('reading-old'))
            self.assertTrue(window.speech.paused)
            admission = []
            def admit(config):
                admission.append((window.speech.active_turn_id, music.player.state, dict(music.focus)))
                return provider
            window.voice_input.provider_factory.side_effect = admit
            self.start(window, desk, provider)
            self.assertEqual(admission[0][0], '')
            self.assertEqual(admission[0][1], QMediaPlayer.PlaybackState.PausedState)
            self.assertIn('input', admission[0][2])
            window.listening_dialog.stop_button.click()
            self.finish(window, desk)
            self.assertEqual(desk.question.canonicalText(), '')
            self.assertFalse(music.want_playing)
            provider.fail = False
            self.start(window, desk, provider)
            self.finish(window, desk)
            self.assertEqual(desk.question.canonicalText(), provider.text)
            self.assertFalse(music.want_playing)
            engine.client.chat_with_usage.assert_not_called()

    def test_question_length_is_reviewed_not_trimmed_and_only_valid_continue_calls(self):
        with self.window() as (window, engine, *_):
            desk, provider = self.prepare(window, engine)
            before = snapshot(engine.store)
            engine.client.chat_with_usage.return_value = dict(
                content=json.dumps(dict(text='A quiet thought.', emotion='gentle', action={})), complete=True, usage={})
            results = QSignalSpy(window.worker.finished)
            raw = '  \U0001f600\u00a0Why?\r\nNext\u2028still\u2029end  '
            unicode_limit = raw[:-2] + 'x' * (1200 - len(raw)) + raw[-2:]
            calls = 0
            for spoken, allowed in (('x' * 1201, False), ('x' * 1200, True),
                                    (unicode_limit + ' ', False), (unicode_limit, True)):
                with self.subTest(raw_length=len(spoken), allowed=allowed):
                    desk.question.clear()
                    provider.text = spoken
                    self.start(window, desk, provider)
                    self.finish(window, desk)
                    self.assertEqual(desk.question.canonicalText(), spoken)
                    desk.continue_button.click()
                    if not allowed:
                        window.discuss_return_thread()
                        self.assertEqual(engine.client.chat_with_usage.call_count, calls)
                        self.assertIn('1200', desk.status.text())
                        continue
                    turn = desk.turn_id
                    calls += 1
                    self.wait(lambda: results.count() == calls and not desk.turn_id and window.input_box.isEnabled())
                    result = results.at(calls - 1)[0]
                    self.assertTrue(result['ok'], result.get('error'))
                    self.assertEqual(result['turn_id'], turn)
                    self.assertEqual(engine.client.chat_with_usage.call_count, calls)
                    messages = engine.client.chat_with_usage.call_args.args[0]
                    user = next(message for message in reversed(messages) if message['role'] == 'user')
                    payload = json.loads(user['content'].split('\n', 1)[1])
                    self.assertEqual(payload['what_I_want_to_discuss_now'], spoken)
            self.assertEqual(snapshot(engine.store), before)

    def test_two_languages_continue_shared_work_without_saving_or_factual_side_effects(self):
        for language, question, reply in (('en', 'Why leave the window open?', 'Let the leaf have somewhere to land.'),
                                           ('zh', '\u4e3a\u4ec0\u4e48\u7a97\u8fd8\u5f00\u7740\uff1f', '\u4e5f\u8bb8\u662f\u4e3a\u4e86\u8ba9\u53f6\u5b50\u6709\u4e2a\u843d\u811a\u5904\u3002')):
            with self.subTest(language=language), self.window() as (window, engine, *_):
                window.current_config['language'] = engine.config['language'] = language
                desk, provider = self.prepare(window, engine, question, creative=True)
                before = snapshot(engine.store)
                self.start(window, desk, provider)
                self.finish(window, desk)
                self.assertEqual(snapshot(engine.store), before)
                engine.client.chat_with_usage.return_value = dict(content=reply, complete=True, usage={})
                results = QSignalSpy(window.worker.finished)
                desk.continue_button.click()
                turn = desk.turn_id
                self.wait(lambda: results.count() == 1 and not desk.turn_id and window.input_box.isEnabled())
                result = deepcopy(results.at(0)[0])
                self.assertTrue(result['ok'], result.get('error'))
                self.assertEqual(result['turn_id'], turn)
                self.assertEqual(desk.reply.toPlainText(), reply)
                self.assertEqual(engine.client.chat_with_usage.call_count, 1)
                payload = json.loads(engine.client.chat_with_usage.call_args.args[0][1]['content'].split('\n', 1)[1])
                self.assertEqual(payload['approved_work'], before['items'][0]['text'])
                self.assertEqual(payload['invitation'], question)
                self.assertEqual(snapshot(engine.store), before)
                self.assertEqual(engine.store.all_memories(), [])
                self.assertEqual(engine.store.recent_messages(), [])
                self.assertEqual(engine.store.get_profile_value('total_chat_turns'), '0')


if __name__ == '__main__':
    unittest.main()
