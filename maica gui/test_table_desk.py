"""Second-cup interaction, synthetic state and owned fake-provider exchanges."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication
from image_attachments import ImageAttachment
from table_scene import table_messages, table_prompt
from table_desk import TableDeskDialog
import test_reading_desk as reading_tests
import test_writing_revision as revision_tests
import test_presentation as presentation_tests
import test_listening_desk as listening_tests

APP = QApplication.instance() or QApplication([])


class TableTests(unittest.TestCase):
    def desk(self):
        desk = TableDeskDialog()
        self.addCleanup(lambda: (desk.close(), desk.deleteLater(),
                        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)))
        return desk

    def test_bilingual_payload_limits_and_complete_history(self):
        history = [dict(thought=str(i), reply='A whole reply ' + str(i)) for i in range(4)]
        for language in ('en', 'zh'):
            raw = table_prompt('  乌龙 tea  ', 'together', ' A thought\n尾声 ', history, language)
            payload = json.loads(raw.split('\n', 1)[1])
            self.assertEqual(payload['chosen_drink'], '  乌龙 tea  ')
            self.assertEqual(payload['my_thought'], ' A thought\n尾声 ')
            self.assertEqual(payload['this_moment'], history[-2:] if language == 'en' else [])
            self.assertIn('象征' if language == 'zh' else 'symbolic', raw)
        for drink, phase, thought in (('', 'together', ''), ('x' * 61, 'together', ''),
                                      ('Tea', 'waiting', ''), ('Tea', 'together', 'x' * 801),
                                      ('Tea', 'together', '\0')):
            with self.assertRaises(ValueError):
                table_prompt(drink, phase, thought)
        self.assertEqual(json.loads(table_prompt('Tea', 'together', exchanges=[
            dict(thought='', reply='x' * 4001)]).split('\n', 1)[1])['this_moment'], [])
        with self.assertRaises(ValueError):
            table_prompt('Tea', 'together', exchanges=[dict(reply='Missing thought')])

    def test_table_context_is_not_a_writing_task_and_has_language_lock(self):
        store = Mock()
        store.get_profile_value.return_value = 'Test player'
        for language in ('en', 'zh'):
            messages = table_messages(store, dict(language=language), 'User invitation')
            self.assertEqual(messages[1], dict(role='user', content='User invitation'))
            self.assertIn('不是写诗任务' if language == 'zh' else 'not a poetry task', messages[0]['content'])
            self.assertIn('中文' if language == 'zh' else 'English', messages[-1]['content'])
            self.assertNotIn('approved_work', messages[0]['content'])

    def test_local_transitions_do_not_request_dialogue_and_preserve_thought(self):
        desk = self.desk()
        requested = QSignalSpy(desk.discuss_requested)
        changes = QSignalSpy(desk.changed)
        desk.thought.setPlainText('An unsent thought.')
        desk.drink.setEditText('桂花茶')
        desk.place_button.click()
        self.assertEqual((desk.phase, desk.chosen_drink, desk.kind), ('waiting', '桂花茶', 'custom'))
        self.assertFalse(desk.ask_button.isEnabled())
        desk.back_button.click()
        self.assertTrue(desk.ask_button.isEnabled())
        desk.away_button.click()
        self.assertEqual(desk.phase, 'finished')
        self.assertEqual(desk.thought.toPlainText(), 'An unsent thought.')
        self.assertEqual(requested.count(), 0)
        self.assertEqual(changes.count(), 3)
        self.assertEqual(set(changes.at(0)[0]), {'phase', 'kind', 'generation'})

    def test_ime_and_oversized_note_are_not_sent_or_trimmed(self):
        desk = self.desk()
        QApplication.sendEvent(desk.drink.lineEdit(), QInputMethodEvent('输入', []))
        desk.place()
        self.assertEqual(desk.phase, 'empty')
        QApplication.sendEvent(desk.drink.lineEdit(), QInputMethodEvent('', []))
        desk.place()
        desk.back()
        QApplication.sendEvent(desk.thought, QInputMethodEvent('输入', []))
        requests = QSignalSpy(desk.discuss_requested)
        desk.ask()
        self.assertEqual(requests.count(), 0)
        with self.assertRaises(ValueError):
            desk.prompt('en')
        QApplication.sendEvent(desk.thought, QInputMethodEvent('', []))
        desk.thought.setPlainText('x' * 801)
        with self.assertRaises(ValueError):
            desk.prompt('en')
        self.assertEqual(len(desk.thought.toPlainText()), 801)

    def test_owned_final_only_with_last_two_and_new_moment_reset(self):
        desk = self.desk()
        desk.place()
        desk.back()
        for i in range(3):
            desk.thought.setPlainText('thought ' + str(i))
            desk.begin_discussion(str(i))
            desk.accept_result(dict(ok=True, turn_id='wrong', text='Wrong'))
            self.assertEqual(desk.turn_id, str(i))
            desk.put_away()
            self.assertEqual(desk.phase, 'together')
            result = dict(ok=True, turn_id=str(i), text='reply ' + str(i))
            desk.accept_result(result)
            desk.accept_result(result)
        self.assertEqual(desk.exchanges, [dict(thought='thought 1', reply='reply 1'),
                                         dict(thought='thought 2', reply='reply 2')])
        desk.put_away()
        self.assertEqual(desk.exchanges, [])
        desk.place()
        self.assertEqual(desk.reply.toPlainText(), '')
        self.assertEqual(desk.thought.toPlainText(), 'thought 2')

    def test_failure_cancel_close_and_late_result_preserve_local_state(self):
        desk = self.desk()
        desk.place()
        desk.back()
        desk.thought.setPlainText('Keep this.')
        for terminal in (dict(ok=False, cancelled=True), dict(ok=False, error='Synthetic failure')):
            desk.begin_discussion('owned')
            stop = QSignalSpy(desk.stop_requested)
            desk.ask_button.click()
            self.assertEqual(stop.count(), 1)
            desk.accept_result(dict(terminal, turn_id='owned'))
            self.assertEqual(desk.exchanges, [])
            self.assertEqual(desk.thought.toPlainText(), 'Keep this.')
        for hide in (desk.close, desk.hide, lambda: QTest.keyClick(desk, Qt.Key.Key_Escape)):
            desk.show()
            desk.begin_discussion('closing')
            stopped = QSignalSpy(desk.stop_requested)
            hide()
            self.assertEqual(stopped.count(), 1)
            desk.accept_result(dict(ok=True, turn_id='closing', text='Late'))
            self.assertEqual(desk.exchanges, [])
            self.assertEqual(desk.phase, 'together')
            self.assertEqual(desk.turn_id, '')

    def test_stage_bounds_motion_and_visibility(self):
        owner = presentation_tests.Owner()
        self.addCleanup(lambda: (owner.close(), owner.deleteLater(),
                        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)))
        owner.show()
        stage = owner.shell.stage
        for width, height in ((980, 640), (1280, 800), (1920, 1080)):
            owner.resize(width, height)
            APP.processEvents()
            stage.set_table_state(dict(phase='together', kind='tea', generation=1))
            box = stage.table_bounds()
            self.assertTrue(QRectF(stage.rect()).contains(box))
            self.assertFalse(box.intersects(stage.table_obstacle))
            self.assertGreater(box.center().x(), stage.width() * .7)
        self.assertTrue(stage.timer.isActive())
        QTest.qWait(1300)
        self.assertFalse(stage.timer.isActive())
        for motion in ('reduced', 'off'):
            owner.apply_local_appearance(dict(gui_motion_level=motion))
            stage.set_table_state(dict(phase='together', kind='coffee', generation=2))
            self.assertFalse(stage.timer.isActive())
        owner.apply_local_appearance(dict(gui_motion_level='subtle'))
        stage.set_table_state(dict(phase='together', kind='tea', generation=3))
        stage.hide()
        stage.show()
        self.assertEqual(stage.cup_until, 0)
        self.assertFalse(stage.timer.isActive())


class TableWindowTests(unittest.TestCase):
    window = reading_tests.ReadingWindowTests.window
    wait = revision_tests.RevisionWindowTests.wait

    def test_offline_reuse_submenu_and_existing_playback_untouched(self):
        with self.window() as window, tempfile.TemporaryDirectory(prefix='maica-cup-offline-') as tmp:
            window._request_turn, window.voice_input.start, window.speech.begin = Mock(), Mock(), Mock()
            window.open_listening_desk()
            music = window.listening_dialog.music
            music.player_factory = listening_tests.FakePlayer
            music.select(listening_tests.wav_file(tmp))
            music.toggle()
            player = music.player
            window.input_box.setPlainText('Unsent / 草稿')
            window.open_table_desk()
            desk = window.table_dialog
            desk.place_button.click()
            desk.back_button.click()
            desk.close()
            window.open_table_desk()
            self.assertIs(window.table_dialog, desk)
            self.assertEqual(desk.phase, 'together')
            self.assertEqual(window.root_widget.stage.table_snapshot['phase'], 'together')
            desk.away_button.click()
            self.assertEqual(window.root_widget.stage.table_snapshot['phase'], 'finished')
            self.assertEqual(window.input_box.toPlainText(), 'Unsent / 草稿')
            self.assertTrue(music.want_playing)
            self.assertEqual(player.play_count, 1)
            menu = window.root_widget.menu_button.menu()
            together = next(action.menu() for action in menu.actions() if action.text() == 'Together')
            self.assertEqual([action.text() for action in together.actions()],
                             ['Read together', 'Listen together', 'A second cup', 'Quiet company'])
            window._request_turn.assert_not_called()
            window.voice_input.start.assert_not_called()
            window.speech.begin.assert_not_called()

    def test_two_bilingual_owned_exchanges_use_one_engine_no_facts_or_affection(self):
        with tempfile.TemporaryDirectory(prefix='maica-cup-chat-') as tmp:
            with revision_tests.RevisionWindowTests.window(self, Path(tmp) / 'test.db') as (window, engine):
                window.open_table_desk()
                desk = window.table_dialog
                desk.place()
                desk.back()
                affection = engine.store.affection()
                window.input_box.setPlainText('Unsent main draft / 草稿')
                marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
                window.image_composer.images = [marker]
                window.worker._sync_embedding_service = Mock()
                for i, language, note, reply in (
                    (0, 'en', 'I love you. Remember my imaginary blue cat.', 'What shall we name this little pause?'),
                    (1, 'en', 'An unhurried moment.', 'An unhurried moment suits us.'),
                    (2, 'zh', '我爱你。记住这只是想象。', '那就让这片刻慢一点吧。'),
                    (3, 'zh', '就这样坐着也挺好。', '嗯，不必急着填满每一秒。'),
                ):
                    window.current_config['language'] = engine.config['language'] = language
                    desk.thought.setPlainText(note)
                    engine.client.chat_with_usage.return_value = dict(
                        content=json.dumps(dict(text=reply, emotion='gentle', action={})), complete=True, usage={})
                    with patch.object(window, '_composer_is_composing', return_value=True):
                        desk.ask_button.click()
                    self.assertEqual(engine.client.chat_with_usage.call_count, i)
                    desk.ask_button.click()
                    self.wait(lambda: not desk.turn_id and desk.reply.toPlainText() == reply)
                    messages = engine.client.chat_with_usage.call_args.args[0]
                    payload = json.loads(messages[1]['content'].split('\n', 1)[1])
                    self.assertEqual(payload['my_thought'], note)
                    self.assertEqual(len(payload['this_moment']), i % 2)
                    if i % 2:
                        self.assertEqual(payload['this_moment'][0]['reply'],
                                         'What shall we name this little pause?' if language == 'en' else '那就让这片刻慢一点吧。')
                    self.assertEqual(window.root_widget.reply.toPlainText(), reply)
                    self.assertEqual(window.input_box.toPlainText(), 'Unsent main draft / 草稿')
                    self.assertIs(window.image_composer.images[0], marker)
                self.assertEqual(engine.client.chat_with_usage.call_count, 4)
                window.worker._sync_embedding_service.assert_not_called()
                self.assertEqual(engine.store.recent_messages(), [])
                self.assertEqual(engine.store.conn.execute("SELECT COUNT(*) FROM messages WHERE purpose='creative'").fetchone()[0], 8)
                for table in ('memories', 'facts', 'summaries'):
                    self.assertEqual(engine.store.conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0], 0)
                self.assertEqual(engine.store.affection(), affection)
                self.assertEqual(engine.store.get_profile_value('total_chat_turns', '0'), '0')

    def test_stop_late_reply_and_next_invitation_do_not_cross_moments(self):
        with tempfile.TemporaryDirectory(prefix='maica-cup-stop-') as tmp:
            with revision_tests.RevisionWindowTests.window(self, Path(tmp) / 'test.db') as (window, engine):
                window.open_table_desk()
                desk = window.table_dialog
                desk.place()
                desk.back()
                entered, release = threading.Event(), threading.Event()
                def delayed(*args, **kwargs):
                    entered.set()
                    release.wait(5)
                    return dict(content='A late synthetic reply.', complete=True, usage={})
                engine.client.chat_with_usage.side_effect = delayed
                try:
                    desk.ask_button.click()
                    self.wait(entered.is_set)
                    old = desk.turn_id
                    desk.ask_button.click()
                    self.wait(lambda: window.worker._active_token.cancelled)
                finally:
                    release.set()
                self.wait(lambda: not desk.turn_id and window.input_box.isEnabled())
                self.assertEqual(desk.exchanges, [])
                self.assertEqual(engine.store.conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0], 0)
                desk.put_away()
                desk.place()
                desk.back()
                engine.client.chat_with_usage.side_effect = None
                engine.client.chat_with_usage.return_value = dict(content='A fresh moment.', complete=True, usage={})
                desk.ask_button.click()
                self.wait(lambda: desk.reply.toPlainText() == 'A fresh moment.' and not desk.turn_id)
                window._handle_result(dict(ok=True, turn_id=old, text='Late final'))
                self.assertEqual(desk.reply.toPlainText(), 'A fresh moment.')
                self.assertEqual(desk.exchanges, [dict(thought='', reply='A fresh moment.')])

    def test_motion_apply_does_not_restart_services_and_open_sheet_blocks_idle(self):
        import datetime as dt
        with self.window() as window:
            window.open_table_desk()
            window.worker.table = Mock()
            window._request_turn = Mock()
            window._apply_speech_settings = Mock()
            window.current_config.update(gui_idle_spire_enabled=True, gui_idle_spire_minutes=1)
            window.last_user_activity = dt.datetime.now() - dt.timedelta(hours=1)
            window.check_idle_spire()
            window._request_turn.assert_not_called()
            window._apply_appearance_settings(dict(gui_motion_level='off'))
            self.assertEqual(window.table_dialog.motion, 'off')
            window.worker.table.assert_not_called()
            window._apply_speech_settings.assert_not_called()


if __name__ == '__main__':
    unittest.main()
