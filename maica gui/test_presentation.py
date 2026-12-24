"""Rose Atelier regressions using synthetic events and temporary user state only."""
import datetime as dt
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
from PySide6.QtWidgets import QApplication, QDialog, QMainWindow
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from presentation import PresentationController, APPEARANCE_DEFAULTS, scene_events
from runtime_settings import RuntimeSettingsController
from assets import AssetManager
from companion_shell import CompanionShell
from mfocus import special_events_for_today

APP = QApplication.instance() or QApplication([])


class Owner(QMainWindow):
    def __init__(self):
        super().__init__()
        for name in ('listen_once', 'cancel_voice_input', 'send_or_cancel', 'send_spire', 'toggle_tts', 'stop_tts', 'toggle_voice_conversation',
                     'interrupt_interaction', 'insert_recognized_text', 'discard_recognized_text',
                     'open_settings', 'open_data_manager', 'export_diagnostics', 'open_eval',
                     'toggle_pet', 'toggle_debug_panel', 'open_pressed_page', 'open_connection_setup', 'open_reading_desk',
                     'toggle_hold_to_talk', 'open_quiet_company', 'open_return_threads', 'open_listening_desk', 'open_table_desk'):
            setattr(self, name, Mock())
        self.voice_input = Mock()
        from voice_metrics import VoiceMetrics
        self.voice_metrics = VoiceMetrics()
        self.shell = CompanionShell(self, AssetManager(ROOT / 'maica gui assets/runtime/manifest.json'))
        self.setCentralWidget(self.shell)
        self.setWindowTitle('MAICA Rose Atelier - isolated visual check')
        self.presentation = PresentationController(self)
        self.presentation.changed.connect(self.shell.apply_state)
        self.presentation.configure({})
        self.shell.stage.avatar_resized.connect(self.refresh_avatar)

    def refresh_avatar(self):
        label = self.shell.avatar_label
        label.setPixmap(self.shell.stage.assets.compose_avatar('smile').scaled(
            label.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def apply_local_appearance(self, updates):
        self.presentation.configure({**self.presentation.config, **updates})

    def avatar_status_text(self):
        return 'png'


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2030, 9, 22, 17, 59)
        self.t = 100.0
        self.controller = PresentationController(now=lambda: self.now, monotonic=lambda: self.t)
        self.states = []
        self.controller.changed.connect(self.states.append)

    def runtime(self, turn, sequence, kind, **payload):
        self.controller.runtime(dict(turn_id=turn, sequence=sequence, kind=kind, payload=payload))

    def speech(self, turn, kind, **payload):
        self.controller.speech(dict(kind=kind, payload=dict(turn_id=turn, **payload)))

    def test_late_cancelled_events_and_second_turn(self):
        c = self.controller
        c.expect('one')
        self.runtime('one', 1, 'turn.started')
        self.runtime('one', 2, 'emotion.changed', emotion='shy')
        self.assertGreater(c.spark_until, 100)
        self.runtime('one', 3, 'emotion.changed', emotion='shy')
        self.assertEqual(c.spark_until, 101.8)
        c.cancel()
        self.speech('one', 'speech.started')
        self.speech('one', 'audio.started')
        self.assertFalse(c.speaking)
        c.expect('two')
        self.runtime('one', 9, 'emotion.changed', emotion='shy')
        self.assertEqual(c.spark_until, 0)
        self.runtime('two', 1, 'emotion.changed', emotion='shy')
        self.assertEqual(c.spark_until, 0)  # Cooldown also spans turns.
        self.runtime('two', 2, 'turn.failed')
        self.runtime('two', 3, 'emotion.changed', emotion='shy')
        self.assertFalse(c.thinking)

    def test_audio_requires_current_session_and_real_start(self):
        c = self.controller
        c.expect('one')
        self.speech('one', 'speech.started')
        self.speech('one', 'audio.amplitude', value=.8)
        self.assertEqual(c.amplitude, 0)
        self.speech('one', 'audio.started')
        self.speech('one', 'audio.amplitude', value=.8)
        self.assertEqual(c.amplitude, .8)
        self.runtime('one', 1, 'turn.finished')
        self.speech('one', 'audio.amplitude', value=.4)
        self.assertEqual(c.amplitude, .4)  # Speech may outlive the API turn.
        self.speech('one', 'speech.failed')
        self.speech('one', 'audio.started')
        self.assertFalse(c.speaking)
        c.expect('two')
        self.speech('one', 'audio.started')
        self.assertFalse(c.speaking)

    def test_existing_events_priority_and_no_invented_anniversary(self):
        today = self.now.date()
        events = special_events_for_today({'birthday': '2000-09-22'}, {}, today)
        snapshot = {'date': today.isoformat(), 'today_events': events + [{'id': 'custom', 'name': 'A custom day'}]}
        self.controller.set_scene(snapshot)
        ordered = self.states[-1]['events']
        self.assertEqual([e['name'] for e in ordered], ['Your Birthday', "Monika's Birthday", 'A custom day'])
        self.assertEqual(scene_events({}, today), [])
        self.assertEqual(scene_events(snapshot, today + dt.timedelta(days=1)), [])

    def test_cross_day_once_and_day_night_boundary(self):
        c = self.controller
        requested = []
        c.scene_requested.connect(lambda: requested.append(True))
        c.check_clock()
        self.assertEqual(self.states[-1]['background'], 'day')
        self.now += dt.timedelta(minutes=1)
        c.check_clock()
        self.assertEqual(self.states[-1]['background'], 'night')
        self.now += dt.timedelta(days=1)
        for _ in range(3):
            c.check_clock()
        self.assertEqual(len(requested), 1)

    def test_reduced_off_hidden_and_closed(self):
        c = self.controller
        c.expect('one')
        self.runtime('one', 1, 'emotion.changed', emotion='shy')
        for level in ('reduced', 'off'):
            c.configure({'gui_motion_level': level})
            self.assertEqual(c.spark_until, 0)
        c.set_visible(False)
        self.assertFalse(self.states[-1]['visible'])
        c.close()
        count = len(self.states)
        c.check_clock()
        self.speech('one', 'audio.started')
        self.assertEqual(len(self.states), count)

    def test_settings_do_not_reconfigure_engine_audio_or_avatar(self):
        routing = RuntimeSettingsController()
        avatar, speech, stt = Mock(), Mock(), Mock()
        routing.avatar_changed.connect(avatar)
        routing.speech_changed.connect(speech)
        routing.stt_changed.connect(stt)
        appearance = Mock()
        routing.appearance_changed.connect(appearance)
        routing.apply(APPEARANCE_DEFAULTS)
        routing.apply({'gui_visual_theme': 'classic', 'gui_motion_level': 'off'})
        self.assertEqual(appearance.call_count, 2)
        avatar.assert_not_called()
        speech.assert_not_called()
        stt.assert_not_called()

    def test_worker_failure_without_runtime_terminal_stops_thinking(self):
        self.controller.expect('worker-failed')
        self.controller.finish_result({'turn_id': 'worker-failed', 'ok': False})
        self.assertFalse(self.controller.thinking)
        self.assertTrue(self.controller.terminal)


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.window = Owner()
        self.window.resize(1280, 800)
        self.window.show()
        QTest.qWait(50)

    def tearDown(self):
        self.window.shell.close_effects()
        self.window.close()
        self.window.deleteLater()
        APP.processEvents()

    def test_cancel_recording_menu_uses_turn_taking_stop(self):
        actions = self.window.shell.voice_button.menu().actions()
        next(action for action in actions if action.text() == 'Cancel recording').trigger()
        self.window.cancel_voice_input.assert_called_once()
        self.window.voice_input.cancel.assert_not_called()
        next(action for action in actions if action.text() == 'Stop voice and reply (Esc)').trigger()
        self.window.interrupt_interaction.assert_called_once()

    def test_dictation_actions_are_conditional_and_use_existing_voice_menu(self):
        shell = self.window.shell
        self.assertFalse(shell.insert_dictation_action.isVisible())
        self.assertFalse(shell.discard_dictation_action.isVisible())
        shell.set_dictation_pending(True)
        self.assertTrue(shell.insert_dictation_action.isVisible())
        self.assertTrue(shell.insert_dictation_action.isEnabled())
        self.assertTrue(shell.discard_dictation_action.isVisible())
        shell.insert_dictation_action.trigger()
        shell.discard_dictation_action.trigger()
        self.window.insert_recognized_text.assert_called_once()
        self.window.discard_recognized_text.assert_called_once()
        shell.input_box.setEnabled(False)
        shell.set_dictation_pending(True)
        self.assertFalse(shell.insert_dictation_action.isEnabled())
        self.assertTrue(shell.discard_dictation_action.isEnabled())
        shell.set_dictation_pending(False)
        self.assertFalse(shell.insert_dictation_action.isVisible())
        self.assertFalse(shell.discard_dictation_action.isVisible())

    def test_layout_preserves_single_input_history_draft_and_scroll(self):
        shell = self.window.shell
        shell.input_box.setPlainText('Unsent draft / 尚未发送')
        for i in range(25):
            shell.chat_log.add_monika(f'Synthetic reply {i}. ' * 8)
        shell.history_open = True
        shell._layout_history()
        QTest.qWait(50)
        bar = shell.chat_log.verticalScrollBar()
        bar.setValue(20)
        shell.chat_log._scroll_to_bottom()
        self.assertEqual(bar.value(), 20)
        count = len(shell.chat_log._bubbles)
        for width, height in ((980, 640), (1280, 800), (1920, 1080)):
            self.window.resize(width, height)
            for mode in ('split', 'stage'):
                self.window.apply_local_appearance({'gui_layout_mode': mode, 'gui_motion_level': 'off'})
                QTest.qWait(20)
                self.assertEqual(shell.input_box.toPlainText(), 'Unsent draft / 尚未发送')
                self.assertEqual(len(shell.chat_log._bubbles), count)
                for button in (shell.send_button, shell.listen_button, shell.history_button):
                    self.assertGreaterEqual(button.width(), button.fontMetrics().horizontalAdvance(button.text()) + 16)
                self.assertGreater(shell.input_box.width(), 300)
                if width >= 960 and mode == 'split':
                    self.assertTrue(shell.stage.isVisible())
                    self.assertTrue(shell.history_panel.isVisible())
                    self.assertGreaterEqual(shell.stage.width(), 450)
        self.assertIs(self.window.centralWidget(), shell)

    def test_stream_final_body_and_ime_commit(self):
        shell = self.window.shell
        bubble = shell.chat_log.start_stream()
        bubble.set_body('Raw draft')
        bubble.set_body('最终中文正文。' * 90)
        QTest.qWait(30)
        self.assertEqual(shell.reply.toPlainText(), '最终中文正文。' * 90)
        self.assertGreater(shell.reply.verticalScrollBar().maximum(), 0)
        shell.input_box.setFocus()
        event = QInputMethodEvent()
        event.setCommitString('你好，莫妮卡')
        APP.sendEvent(shell.input_box, event)
        self.assertEqual(shell.input_box.toPlainText(), '你好，莫妮卡')
        shell.chat_log.clear()
        self.assertEqual(shell.reply.toPlainText(), '')

    def test_cache_and_hidden_animation_cleanup(self):
        c, stage = self.window.presentation, self.window.shell.stage
        c.expect('thinking')
        QTest.qWait(70)
        self.assertTrue(stage.timer.isActive())
        before = stage.cache_builds
        for _ in range(10):
            stage.grab()
        self.assertEqual(before, stage.cache_builds)
        c.set_visible(False)
        self.assertFalse(stage.timer.isActive())
        self.window.shell.close_effects()
        self.assertEqual(len(self.window.shell.chat_log._animations), 0)

    def test_notification_is_not_a_chat_message(self):
        shell = self.window.shell
        shell.notify('TTS failed: synthetic test error')
        self.assertEqual(len(shell.chat_log._bubbles), 0)
        self.assertIn('!', shell.notifications_button.text())
        self.assertEqual(shell.notice_label.toolTip(), 'TTS failed: synthetic test error')

    def test_all_holiday_decorations_and_disabled_mode(self):
        c = self.window.presentation
        for day in ('01-01', '02-14', '09-22', '10-31', '12-25', '12-31'):
            date = dt.date.fromisoformat('2030-' + day)
            c.now = lambda day=date: dt.datetime.combine(day, dt.time(12))
            c.set_scene({'date': date.isoformat(), 'today_events': special_events_for_today({}, {}, date)})
            self.assertEqual(len(self.window.shell.stage.state['events']), 1)
            self.window.shell.stage.grab()
        c.configure({'gui_seasonal_decor_enabled': False})
        self.assertEqual(self.window.shell.stage.state['events'], [])

    def test_settings_fields_roundtrip(self):
        from settings_dialog import SettingsDialog
        from config_defaults import DEFAULT_CONFIG
        from PySide6.QtCore import Signal
        from PySide6.QtWidgets import QWidget
        class SettingsOwner(QWidget):
            config_save_requested = Signal(dict)
        owner = SettingsOwner()
        owner.current_config = dict(DEFAULT_CONFIG)
        dialog = SettingsDialog(owner)
        results = []
        owner.config_save_requested.connect(results.append)
        custom = {'gui_layout_mode': 'split', 'gui_visual_theme': 'classic',
                  'gui_motion_level': 'off', 'gui_seasonal_decor_enabled': False,
                  'gui_romantic_effects_enabled': False, 'gui_background_mode': 'rain'}
        dialog.render({**DEFAULT_CONFIG, **custom})
        dialog.save()
        for key, value in custom.items():
            self.assertEqual(results[-1][key], value)
        dialog.close()
        owner.deleteLater()


class WorkerAppearanceTests(unittest.TestCase):
    def test_appearance_can_save_during_turn_without_services_or_data_scan(self):
        from engine_worker import GuiEngineWorker
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'config.json'
            worker = GuiEngineWorker(app_dir=temporary)
            worker.engine = SimpleNamespace(config=dict(APPEARANCE_DEFAULTS), config_path=path)
            worker._active_thread = Mock()
            worker._active_thread.is_alive.return_value = True
            worker._data_snapshot = Mock(side_effect=AssertionError('No database scan'))
            worker._sync_embedding_service = Mock(side_effect=AssertionError('No service restart'))
            results = []
            worker.data_ready.connect(results.append)
            worker.save_config({'gui_visual_theme': 'classic'})
            self.assertTrue(results[-1]['ok'])
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['gui_visual_theme'], 'classic')
            worker.engine = None


class MainWindowTests(unittest.TestCase):
    @staticmethod
    def wait_until(predicate, timeout=8):
        deadline = time.monotonic() + timeout
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(20)
        if not predicate():
            raise AssertionError('Qt operation did not complete')

    @contextmanager
    def keyboard_window(self):
        from gui_app import MainWindow

        def initialize(worker):
            worker.ready.emit({'ok': True, 'error': ''})

        with tempfile.TemporaryDirectory(prefix='maica-keyboard-') as temporary:
            db_path = Path(temporary) / 'must-not-open.db'
            with (patch('gui_app.GuiEngineWorker.initialize', autospec=True, side_effect=initialize),
                  patch('gui_app.GuiEngineWorker.data_snapshot', autospec=True),
                  patch('urllib.request.urlopen', side_effect=AssertionError('No network during keyboard tests'))):
                window = MainWindow(db_path=db_path, safe_test_mode=True)
                window.resize(980, 640)
                window.show()
                try:
                    self.wait_until(lambda: window.backend_ready_result is not None)
                    yield window
                finally:
                    window.close()
                    self.wait_until(lambda: not window.thread.isRunning())
                    window.deleteLater()
                    APP.processEvents()
                self.assertFalse(db_path.exists())

    def test_escape_stops_owned_voice_and_generation_without_changing_draft(self):
        from voice_input import InputSession
        with self.keyboard_window() as window:
            requests = []
            window.cancel_requested.connect(lambda: requests.append('cancel'))
            window.input_box.setPlainText('Keep this draft / 保留草稿')
            attachments = window.image_composer.images = ('synthetic attachment',)
            window.voice_input.session = session = InputSession(9)
            window.voice_conversation = True
            window._voice_pending_text = 'Do not auto-send'
            window.voice_resume_timer.start(10_000)
            window.dialogue.expect('keyboard-turn')
            window.presentation.expect('keyboard-turn')
            window.speech.begin('keyboard-turn')  # No text, synthesis or audio playback.
            window.input_box.setEnabled(False)
            QTest.keyClick(window, Qt.Key.Key_Escape)
            self.assertEqual(requests, ['cancel'])
            self.assertTrue(window.dialogue.cancel_requested)
            self.assertTrue(session.token.cancelled)
            self.assertFalse(window.voice_input.busy)
            self.assertEqual(window.speech.active_turn_id, '')
            self.assertFalse(window.voice_conversation)
            self.assertFalse(window.voice_resume_timer.isActive())
            self.assertEqual(window._voice_pending_text, '')
            self.assertEqual(window.input_box.toPlainText(), 'Keep this draft / 保留草稿')
            self.assertIs(window.image_composer.images, attachments)
            window.image_composer.images = ()
            window._handle_result({'ok': False, 'cancelled': True, 'turn_id': 'keyboard-turn'})
            self.assertFalse(window.interrupt_interaction())
            self.assertEqual(requests, ['cancel'])

    def test_ime_composition_does_not_send_or_trigger_escape_interruption(self):
        with self.keyboard_window() as window:
            window._request_turn = Mock()
            window.input_box.setPlainText('Synthetic draft / 草稿')
            window.input_box.setFocus()
            APP.sendEvent(window.input_box, QInputMethodEvent('中文组合', []))
            self.assertTrue(window._composer_is_composing())
            window.send_chat()
            window._request_turn.assert_not_called()
            self.assertEqual(window.input_box.toPlainText(), 'Synthetic draft / 草稿')
            QTest.keyClick(window.input_box, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
            window._request_turn.assert_not_called()
            APP.sendEvent(window.input_box, QInputMethodEvent('中文组合', []))
            window.speech.begin('preedit-voice')
            QTest.keyClick(window.input_box, Qt.Key.Key_Escape)
            self.assertEqual(window.speech.active_turn_id, 'preedit-voice')
            committed = QInputMethodEvent()
            committed.setCommitString('你好，莫妮卡')
            APP.sendEvent(window.input_box, committed)
            self.assertFalse(window._composer_is_composing())
            self.assertIn('你好，莫妮卡', window.input_box.toPlainText())
            expected = window.input_box.toPlainText().strip()
            QTest.keyClick(window.input_box, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
            window._request_turn.assert_called_once_with('chat', expected, images=())

    def test_menu_and_dialog_keep_their_native_escape_behavior(self):
        with self.keyboard_window() as window:
            window.speech.begin('popup-voice')
            menu = window.root_widget.voice_button.menu()
            menu.popup(window.root_widget.voice_button.mapToGlobal(window.root_widget.voice_button.rect().center()))
            QTest.qWait(20)
            self.assertTrue(menu.isVisible())
            QTest.keyClick(menu, Qt.Key.Key_Escape)
            self.assertFalse(menu.isVisible())
            self.assertEqual(window.speech.active_turn_id, 'popup-voice')
            dialog = QDialog(window)
            dialog.show()
            QTest.qWait(20)
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
            self.assertFalse(dialog.isVisible())
            self.assertEqual(window.speech.active_turn_id, 'popup-voice')
            dialog.deleteLater()

    def test_actual_window_keeps_ime_and_manual_dictation_is_not_a_request(self):
        with self.keyboard_window() as window:
            window._request_turn = Mock()
            window.voice_input.start = Mock()
            window.input_box.insertPlainText('Synthetic typed draft')
            window.input_box.setFocus()
            APP.sendEvent(window.input_box, QInputMethodEvent('尚未完成', []))
            window._handle_stt_finished({'ok': True, 'text': 'Recognized phrase'})
            self.assertTrue(window._composer_is_composing())
            self.assertEqual(window.input_box.toPlainText(), 'Synthetic typed draft')
            self.assertTrue(window.root_widget.insert_dictation_action.isVisible())
            self.assertIn('waiting for review', window.root_widget.voice_status.text())
            window.root_widget.insert_dictation_action.trigger()
            self.assertTrue(window._composer_is_composing())
            self.assertEqual(window._held_dictation, 'Recognized phrase')
            commit = QInputMethodEvent()
            commit.setCommitString('你好')
            APP.sendEvent(window.input_box, commit)
            committed = window.input_box.toPlainText()
            QTest.qWait(20)
            self.assertEqual(window._held_dictation, 'Recognized phrase')
            window.root_widget.insert_dictation_action.trigger()
            self.assertEqual(window.input_box.toPlainText(), committed + '\nRecognized phrase')
            self.assertFalse(window.root_widget.insert_dictation_action.isVisible())
            self.assertEqual(window.root_widget.voice_status.text(), '')
            window.input_box.undo()
            self.assertEqual(window.input_box.toPlainText(), committed)
            window._request_turn.assert_not_called()
            window.voice_input.start.assert_not_called()

    def test_topic_and_idle_work_do_not_consume_pending_input(self):
        with self.keyboard_window() as window:
            window._request_turn = Mock()
            window.current_config['gui_idle_spire_enabled'] = True
            window.last_user_activity = dt.datetime(2000, 1, 1)
            APP.sendEvent(window.input_box, QInputMethodEvent('尚未完成', []))
            window.send_spire()
            window.check_idle_spire()
            self.assertTrue(window._composer_is_composing())
            self.assertEqual(window.input_box.toPlainText(), '')
            window._request_turn.assert_not_called()
            APP.sendEvent(window.input_box, QInputMethodEvent())
            window._held_dictation = 'Review before idle talk'
            window.check_idle_spire()
            window.discard_recognized_text()
            self.assertGreater(window.last_user_activity, dt.datetime(2000, 1, 1))
            window.check_idle_spire()
            window._request_turn.assert_not_called()

    def test_focused_editor_escape_does_not_discard_waiting_dictation(self):
        with self.keyboard_window() as window:
            window._held_dictation = 'Review this later'
            window.input_box.insertPlainText('Keep the draft')
            window.input_box.setFocus()
            window.speech.begin('focused-editor-voice')
            QTest.keyClick(window.input_box, Qt.Key.Key_Escape)
            self.assertEqual(window.speech.active_turn_id, '')
            self.assertEqual(window.input_box.toPlainText(), 'Keep the draft')
            self.assertEqual(window._held_dictation, 'Review this later')
            window.close()
            self.assertEqual(window._held_dictation, '')
            window._handle_stt_finished({'ok': True, 'text': 'Late phrase'})
            window.insert_recognized_text()
            self.assertEqual(window._held_dictation, '')
            self.assertEqual(window.input_box.toPlainText(), 'Keep the draft')

    def test_idle_modified_and_closed_escape_do_not_create_work(self):
        with self.keyboard_window() as window:
            window.input_box.setPlainText('Never send or clear this')
            window._request_turn = Mock()
            self.assertFalse(window.interrupt_interaction())
            QTest.keyClick(window.input_box, Qt.Key.Key_Escape)
            self.assertEqual(window.input_box.toPlainText(), 'Never send or clear this')
            window.speech.begin('owned-voice')
            QTest.keyClick(window, Qt.Key.Key_Escape, Qt.KeyboardModifier.ShiftModifier)
            self.assertEqual(window.speech.active_turn_id, 'owned-voice')
            QTest.keyClick(window, Qt.Key.Key_Escape)
            self.assertEqual(window.speech.active_turn_id, '')
            window.close()
            self.assertFalse(window.interrupt_interaction())
            window._request_turn.assert_not_called()

    def test_real_window_two_synthetic_turns_and_settings(self):
        from config_defaults import DEFAULT_CONFIG
        from gui_app import MainWindow
        class Client:
            def chat_with_usage(self, messages, overrides=None):
                return {'content': '[gentle] A complete synthetic reply.', 'usage': {}, 'complete': True}
        with tempfile.TemporaryDirectory(prefix='maica-rose-window-') as temporary:
            base = Path(temporary)
            config = dict(DEFAULT_CONFIG, api_key_required=False, api_key='', jsonl_logs_enabled=False,
                          auto_backup_enabled=False, embedding_enabled=False, memory_embedding_enabled=False,
                          embedding_service_enabled=False, style_enabled=False, example_bank_enabled=False,
                          auto_memory_summary_enabled=False, metadata_extract_enabled=False,
                          tts_enabled=False, tts_provider='off', stt_provider='off', avatar_backend='png',
                          gui_startup_greeting_enabled=False, gui_idle_spire_enabled=False,
                          agent_tools_enabled=False, file_tools_enabled=False, streaming_enabled=False,
                          language='en', mfocus_mode='rule', mtrigger_mode='rule', special_events=[])
            path = base / 'config.json'
            path.write_text(json.dumps(config), encoding='utf-8')
            with patch('urllib.request.urlopen', side_effect=AssertionError('No network during GUI tests')):
                window = MainWindow(path, base / 'test.db', safe_test_mode=True)
                window.show()
                try:
                    self.wait_until(lambda: window.backend_ready_result is not None)
                    self.assertTrue(window.backend_ready_result['ok'], window.backend_ready_result.get('error'))
                    self.wait_until(lambda: getattr(window, '_recent_loaded', False))
                    window.worker.engine.client = Client()
                    window.speech.configure = Mock(side_effect=AssertionError('Appearance restarted speech'))
                    window.avatar_controller.configure = Mock(side_effect=AssertionError('Appearance restarted avatar'))
                    for n in range(2):
                        window.input_box.setPlainText('Hello')
                        window.send_chat()
                        self.wait_until(lambda: window.input_box.isEnabled())
                        self.assertIn('synthetic reply', window.root_widget.reply.toPlainText())
                    self.assertEqual(len(window.worker.engine.store.recent_messages()), 4)
                    window.config_save_requested.emit({'gui_motion_level': 'off', 'gui_visual_theme': 'classic'})
                    self.wait_until(lambda: window.current_config.get('gui_visual_theme') == 'classic')
                    self.assertEqual(window.presentation.config['gui_motion_level'], 'off')
                    self.assertEqual(len(window.chat_log._bubbles), 4)
                    self.assertGreater(window.avatar_label.pixmap().width(), 300)
                finally:
                    window.close()
                    self.wait_until(lambda: not window.thread.isRunning())
                    window.deleteLater()
                    APP.processEvents()

    def test_backend_starts_after_observers_and_result_survives_late_observation(self):
        from gui_app import MainWindow

        def initialize(worker):
            worker.ready.emit({'ok': True, 'error': ''})

        with tempfile.TemporaryDirectory(prefix='maica-startup-') as temporary:
            with (patch('gui_app.GuiEngineWorker.initialize', autospec=True, side_effect=initialize) as started,
                  patch('gui_app.GuiEngineWorker.data_snapshot', autospec=True)):
                window = MainWindow(db_path=Path(temporary) / 'test.db', safe_test_mode=True)
                observed = []
                window.worker.ready.connect(observed.append)
                self.assertFalse(window.thread.isRunning())
                started.assert_not_called()
                try:
                    self.wait_until(lambda: window.backend_ready_result is not None and bool(observed))
                    self.assertEqual(window.backend_ready_result, observed[0])
                    late_observer = []
                    window.worker.ready.connect(late_observer.append)
                    QTest.qWait(30)
                    self.assertEqual(late_observer, [])
                    self.assertTrue(window.backend_ready_result['ok'])
                    started.assert_called_once()
                finally:
                    window.close()
                    self.wait_until(lambda: not window.thread.isRunning())
                    window.deleteLater()
                    APP.processEvents()

    def test_close_before_event_loop_does_not_initialize_or_open_database(self):
        from gui_app import MainWindow
        with tempfile.TemporaryDirectory(prefix='maica-close-before-start-') as temporary:
            db_path = Path(temporary) / 'must-not-open.db'
            with patch('gui_app.GuiEngineWorker.initialize', autospec=True) as started:
                window = MainWindow(db_path=db_path, safe_test_mode=True)
                self.assertFalse(window.thread.isRunning())
                window.close()
                QTest.qWait(40)
                started.assert_not_called()
                self.assertFalse(window.thread.isRunning())
                self.assertIsNone(window.backend_ready_result)
                self.assertFalse(db_path.exists())
                window._handle_ready({'ok': True, 'error': ''})
                self.assertIsNone(window.backend_ready_result)
                window.runtime_settings.apply = Mock()
                window._handle_config_ready({'tts_enabled': True})
                window.runtime_settings.apply.assert_not_called()
                window.deleteLater()
                APP.processEvents()


def screenshots(directory):
    """Actual widgets with fictional dialogue, not a separate static mockup."""
    destination = Path(directory)
    destination.mkdir(parents=True, exist_ok=True)
    window = Owner()
    window.resize(1280, 800)
    window.show()
    shell = window.shell
    shell.chat_log.add_user('I finally have a little time to slow down.')
    shell.chat_log.add_monika('Then stay a little. I was just watching the light move across the room.\nHow was your afternoon?', 'gentle · synthetic test')
    shell.input_box.setPlainText('I missed this little corner of ours.')
    for mode in ('day', 'night', 'rain'):
        window.apply_local_appearance({'gui_background_mode': mode, 'gui_motion_level': 'off'})
        QTest.qWait(100)
        window.grab().save(str(destination / f'{mode}-1280.png'))
    window.presentation.now = lambda: dt.datetime(2030, 9, 22, 12)
    events = special_events_for_today({'birthday': '2000-09-22'}, {}, dt.date(2030, 9, 22))
    window.presentation.set_scene({'date': '2030-09-22', 'today_events': events})
    shell.history_open = True
    window.apply_local_appearance({'gui_background_mode': 'day'})
    QTest.qWait(100)
    window.grab().save(str(destination / 'birthday-history-1280.png'))
    shell.history_open = False
    for width, height in ((980, 640), (1920, 1080)):
        window.resize(width, height)
        QTest.qWait(100)
        window.grab().save(str(destination / f'stage-{width}.png'))
    window.shell.close_effects()
    window.close()


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--screenshots':
        screenshots(sys.argv[2])
    else:
        unittest.main()
