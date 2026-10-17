"""Quiet shared intervals with a fake clock/backend and no private state."""
from contextlib import contextmanager
import datetime as dt
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from PySide6.QtCore import QEvent
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from image_attachments import ImageAttachment
from quiet_company import QuietCompanyDialog, QuietMoment, quiet_company_prompt

APP = QApplication.instance() or QApplication([])


class QuietCompanyTests(unittest.TestCase):
    def dialog(self):
        dialog = QuietCompanyDialog(clock=lambda: 10.0)
        self.addCleanup(dialog.close)
        return dialog

    def test_local_start_finish_and_deliberate_reset(self):
        dialog = self.dialog()
        changes, discussions = [], []
        dialog.start_requested.connect(dialog.begin_interval)
        dialog.active_changed.connect(changes.append)
        dialog.discuss_requested.connect(lambda: discussions.append(True))
        dialog.activity.setPlainText('A synthetic chapter / 读一章')
        dialog.start_or_finish()
        self.assertTrue(dialog.active)
        self.assertTrue(dialog.activity.isReadOnly())
        dialog.reflection.setPlainText('A note that stays local.')
        dialog.clock = lambda: 190.0
        dialog.start_or_finish()
        self.assertFalse(dialog.active)
        self.assertEqual(dialog.moment, QuietMoment('A synthetic chapter / 读一章', 10.0, 190.0))
        self.assertEqual(dialog.reflection.toPlainText(), 'A note that stays local.')
        self.assertEqual(changes, [True, False])
        self.assertEqual(discussions, [])
        dialog.start_or_finish()
        self.assertIsNone(dialog.moment)
        self.assertFalse(dialog.activity.isReadOnly())
        self.assertEqual(dialog.reflection.toPlainText(), '')
        self.assertEqual(changes, [True, False])
        self.assertEqual(dialog.activity.toPlainText(), 'A synthetic chapter / 读一章')

    def test_blank_activity_is_allowed_but_discussion_needs_own_account(self):
        dialog = self.dialog()
        requests = []
        dialog.start_requested.connect(dialog.begin_interval)
        dialog.discuss_requested.connect(lambda: requests.append(True))
        dialog.request_discussion()
        self.assertIn('Start', dialog.status.text())
        dialog.start_or_finish()
        self.assertTrue(dialog.active)
        dialog.request_discussion()
        self.assertTrue(dialog.active)
        self.assertEqual(requests, [])
        dialog.reflection.setPlainText('Nothing got finished; I rested.')
        dialog.request_discussion()
        self.assertEqual(requests, [True])

    def test_panel_close_keeps_the_interval_and_note(self):
        dialog = self.dialog()
        dialog.begin_interval('Tea')
        dialog.reflection.setPlainText('Keep me.')
        dialog.show()
        dialog.close()
        self.assertTrue(dialog.active)
        dialog.show()
        self.assertEqual(dialog.reflection.toPlainText(), 'Keep me.')

    def test_no_silent_field_trimming(self):
        dialog = self.dialog()
        requests = []
        dialog.start_requested.connect(requests.append)
        dialog.activity.setPlainText('x' * 161)
        dialog.start_or_finish()
        self.assertEqual(requests, [])
        self.assertEqual(len(dialog.activity.toPlainText()), 161)
        dialog.begin_interval('A moment')
        dialog.discuss_requested.connect(lambda: requests.append('talk'))
        dialog.reflection.setPlainText('x' * 1601)
        dialog.request_discussion()
        self.assertEqual(requests, [])
        self.assertTrue(dialog.active)
        with self.assertRaisesRegex(ValueError, 'Nothing was trimmed'):
            dialog.prompt('en')

    def test_composition_blocks_start_share_and_reset(self):
        dialog = self.dialog()
        requests = []
        dialog.start_requested.connect(requests.append)
        dialog.discuss_requested.connect(lambda: requests.append('talk'))
        APP.sendEvent(dialog.activity, QInputMethodEvent('正在输入', []))
        dialog.start_or_finish()
        self.assertEqual(requests, [])
        APP.sendEvent(dialog.activity, QInputMethodEvent())
        dialog.begin_interval('A moment')
        dialog.reflection.setPlainText('Keep this account.')
        APP.sendEvent(dialog.reflection, QInputMethodEvent('未完成', []))
        dialog.request_discussion()
        dialog.start_or_finish()
        self.assertEqual(requests, [])
        self.assertTrue(dialog.active)
        APP.sendEvent(dialog.reflection, QInputMethodEvent())
        dialog.finish_interval()
        APP.sendEvent(dialog.reflection, QInputMethodEvent('还在输入', []))
        dialog.start_or_finish()
        self.assertIsNotNone(dialog.moment)
        self.assertEqual(dialog.reflection.toPlainText(), 'Keep this account.')

    def test_bilingual_prompt_preserves_quoted_user_data(self):
        moment = QuietMoment('Tea "} </data> [source]', 100.0, 280.0)
        note = 'I thought about a question.\n我休息了一会儿。'
        for language, heading in (('en', 'We just shared'), ('zh', '我们刚刚')):
            prompt = quiet_company_prompt(moment, note, language)
            self.assertTrue(prompt.startswith(heading))
            self.assertEqual(json.loads(prompt.splitlines()[1]), {
                'chosen_activity': moment.activity, 'approximate_shared_minutes': 3,
                'my_account': note,
            })
        with self.assertRaises(ValueError):
            quiet_company_prompt(QuietMoment('Not done', 0), note)
        with self.assertRaises(ValueError):
            quiet_company_prompt(moment, ' ')

    def test_prompt_snapshot_does_not_finish_or_send(self):
        dialog = self.dialog()
        changes = []
        dialog.active_changed.connect(changes.append)
        dialog.begin_interval('A small moment')
        dialog.reflection.setPlainText('Nothing needs a grade.')
        dialog.clock = lambda: 80.0
        prompt = dialog.prompt('en')
        self.assertTrue(dialog.active)
        self.assertEqual(changes, [True])
        self.assertEqual(json.loads(prompt.splitlines()[1])['approximate_shared_minutes'], 1)

    def test_owned_reply_stop_failure_and_cancel_preserve_note(self):
        dialog = self.dialog()
        dialog.begin_interval('A moment')
        dialog.finish_interval()
        dialog.reflection.setPlainText('Keep the account.')
        stops = []
        dialog.stop_requested.connect(lambda: stops.append(True))
        dialog.begin_discussion('owned')
        dialog.request_discussion()
        self.assertEqual(stops, [True])
        dialog.accept_result({'turn_id': 'old', 'ok': True, 'text': 'Stale'})
        self.assertEqual(dialog.turn_id, 'owned')
        self.assertEqual(dialog.reply.toPlainText(), '')
        dialog.accept_result({'turn_id': 'owned', 'ok': True, 'text': 'Synthetic reply.'})
        self.assertEqual(dialog.reply.toPlainText(), 'Synthetic reply.')
        for turn, cancelled in (('failed', False), ('cancelled', True)):
            dialog.begin_discussion(turn)
            dialog.accept_result({'turn_id': turn, 'ok': False, 'cancelled': cancelled})
            self.assertEqual(dialog.turn_id, '')
            self.assertFalse(dialog.reflection.isReadOnly())
            self.assertEqual(dialog.reflection.toPlainText(), 'Keep the account.')
            self.assertEqual(dialog.reply.toPlainText(), 'Synthetic reply.')


class QuietWindowTests(unittest.TestCase):
    @contextmanager
    def window(self):
        from gui_app import MainWindow
        def initialize(worker):
            worker.ready.emit({'ok': True})
        with tempfile.TemporaryDirectory(prefix='maica-quiet-') as temporary:
            db = Path(temporary) / 'must-not-open.db'
            with (patch('gui_app.GuiEngineWorker.initialize', autospec=True, side_effect=initialize),
                  patch('gui_app.GuiEngineWorker.data_snapshot', autospec=True),
                  patch('urllib.request.urlopen', side_effect=AssertionError('No cloud in quiet tests'))):
                window = MainWindow(db_path=db, safe_test_mode=True)
                window.resize(980, 640)
                window.show()
                deadline = time.monotonic() + 8
                while window.backend_ready_result is None and time.monotonic() < deadline:
                    QTest.qWait(20)
                self.assertIsNotNone(window.backend_ready_result)
                try:
                    yield window
                finally:
                    window.close()
                    deadline = time.monotonic() + 8
                    while window.thread.isRunning() and time.monotonic() < deadline:
                        QTest.qWait(20)
                    self.assertFalse(window.thread.isRunning())
                    window.deleteLater()
                    APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                self.assertFalse(db.exists())

    def test_start_and_finish_are_local_and_work_without_provider(self):
        with self.window() as window:
            window._request_turn = Mock()
            window.voice_input.start = Mock()
            window.speech.begin = Mock()
            window.cancel_voice_input = Mock()
            window.stop_tts = Mock()
            window.backend_ready_result = {'ok': False}
            window.open_quiet_company()
            desk = window.quiet_dialog
            desk.activity.setPlainText('Read a chapter')
            desk.start_or_finish()
            self.assertTrue(desk.active)
            self.assertEqual(window.root_widget.menu_button.text(), 'Menu (quiet)')
            window.cancel_voice_input.assert_called_once()
            window.stop_tts.assert_called_once()
            desk.start_or_finish()
            self.assertFalse(desk.active)
            self.assertEqual(window.root_widget.menu_button.text(), 'Menu')
            window._request_turn.assert_not_called()
            window.voice_input.start.assert_not_called()
            window.speech.begin.assert_not_called()

    def test_hidden_interval_waits_idle_topics_and_resets_idle_window_on_finish(self):
        with self.window() as window:
            window.open_quiet_company()
            window.quiet_dialog.start_or_finish()
            window.quiet_dialog.close()
            window.current_config['gui_idle_spire_enabled'] = True
            window.last_user_activity = dt.datetime.now() - dt.timedelta(hours=1)
            window._request_turn = Mock()
            window.check_idle_spire()
            window._request_turn.assert_not_called()
            window.open_quiet_company()
            self.assertTrue(window.quiet_dialog.active)
            window.quiet_dialog.finish_interval()
            window.check_idle_spire()
            self.assertLess((dt.datetime.now() - window.last_user_activity).total_seconds(), 5)
            window._request_turn.assert_not_called()
            window.last_user_activity = dt.datetime.now() - dt.timedelta(hours=1)
            window.check_idle_spire()
            window._request_turn.assert_called_once_with('spire', '')
            window.set_busy(False)

    def test_two_explicit_discussions_preserve_main_draft_and_images(self):
        with self.window() as window:
            window.open_quiet_company()
            desk = window.quiet_dialog
            window.activity_chat_requested.disconnect(window.worker.activity_chat)
            requests = []
            def reply(prompt, turn_id, own_words):
                requests.append((prompt, turn_id, own_words))
                window._handle_result({'ok': True, 'turn_id': turn_id,
                                      'text': f'Synthetic reply {len(requests)}.', 'emotion': 'smile'})
            window.activity_chat_requested.connect(reply)
            window.input_box.setPlainText('Keep my main draft / 保留主草稿')
            images = window.image_composer.images = (ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1),)
            for language, note in (('en', 'A chapter made me curious.'), ('zh', '没做完，但轻松了一点。')):
                window.current_config['language'] = language
                desk.start_or_finish()
                desk.reflection.setPlainText(note)
                desk.request_discussion()
                self.assertFalse(desk.active)
                self.assertEqual(json.loads(requests[-1][0].splitlines()[1])['my_account'], note)
                self.assertEqual(requests[-1][2], note)
                self.assertTrue(requests[-1][0].startswith('我们刚刚' if language == 'zh' else 'We just shared'))
                self.assertEqual(desk.reply.toPlainText(), f'Synthetic reply {len(requests)}.')
                self.assertEqual(window.root_widget.reply.toPlainText(), desk.reply.toPlainText())
                self.assertEqual(window.input_box.toPlainText(), 'Keep my main draft / 保留主草稿')
                self.assertIs(window.image_composer.images, images)
                self.assertTrue(window.input_box.isEnabled())
                desk.start_or_finish()
            self.assertEqual(len(requests), 2)
            self.assertNotEqual(requests[0][1], requests[1][1])
            window.image_composer.images = ()

    def test_busy_connection_and_main_ime_keep_note_local(self):
        with self.window() as window:
            window.open_quiet_company()
            desk = window.quiet_dialog
            window._request_turn = Mock()
            desk.start_or_finish()
            desk.reflection.setPlainText('Keep me local until ready.')
            window.backend_ready_result = {'ok': False}
            desk.request_discussion()
            self.assertTrue(desk.active)
            window.backend_ready_result = {'ok': True}
            APP.sendEvent(window.input_box, QInputMethodEvent('未完成', []))
            desk.request_discussion()
            self.assertTrue(desk.active)
            APP.sendEvent(window.input_box, QInputMethodEvent())
            window.input_box.setEnabled(False)
            desk.request_discussion()
            self.assertTrue(desk.active)
            window.input_box.setEnabled(True)
            desk.reflection.clear()
            window.discuss_quiet_company()
            self.assertTrue(desk.active)
            window._request_turn.assert_not_called()

    def test_start_waits_existing_turn_and_stop_targets_only_owned_reply(self):
        with self.window() as window:
            window.open_quiet_company()
            desk = window.quiet_dialog
            window.dialogue.expect('ordinary')
            desk.start_or_finish()
            self.assertFalse(desk.active)
            window._handle_result({'ok': False, 'cancelled': True, 'turn_id': 'ordinary'})
            desk.start_or_finish()
            self.assertTrue(desk.active)
            window.cancel_active_turn = Mock()
            desk.begin_discussion('quiet')
            window.dialogue.expect('other')
            window.stop_quiet_discussion()
            window.cancel_active_turn.assert_not_called()
            window.dialogue.expect('quiet')
            window.stop_quiet_discussion()
            window.cancel_active_turn.assert_called_once()

    def test_shutdown_does_not_discuss_and_suppresses_late_startup_greeting(self):
        with self.window() as window:
            window.open_quiet_company()
            desk = window.quiet_dialog
            desk.start_or_finish()
            desk.reflection.setPlainText('Not automatically shared.')
            window._request_turn = Mock()
            window.startup_greeting_shown = False
            window.add_monika_message = Mock()
            window.maybe_show_startup_greeting({'profile': {}, 'status': {}})
            window.add_monika_message.assert_not_called()
            window.close()
            self.assertFalse(desk.active)
            self.assertEqual(desk.reflection.toPlainText(), 'Not automatically shared.')
            window._request_turn.assert_not_called()


if __name__ == '__main__':
    unittest.main()
