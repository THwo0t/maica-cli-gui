"""Owned manual-reading bookmarks, with fake synthesis and no audio devices."""
from contextlib import contextmanager
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import uuid
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from PySide6.QtMultimedia import QMediaPlayer, QtAudio
from PySide6.QtCore import QEvent
from PySide6.QtTest import QTest
from pcm_audio import PCMBuffer, QtPCMPlayer
from runtime_events import CancellationToken, TurnCancelled
from speech import QtAudioPlayer, SpeechController
import test_pcm_audio as pcm_tests
import test_reading_desk as reading_tests
import test_speech_integrity as speech_tests
import test_listening_desk as music_tests
from listening_desk import LocalMusicController

APP = reading_tests.APP
wait_until = speech_tests.wait_until


def dispose(obj):
    obj.deleteLater()
    APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class Player(speech_tests.Player):
    def __init__(self):
        super().__init__()
        self.pause_count = self.resume_count = 0
        self.position = 37

    def pause(self):
        self.pause_count += 1

    def resume(self):
        self.resume_count += 1


class Sink(pcm_tests.Sink):
    def __init__(self, format):
        super().__init__(format)
        self.suspended = False
        self.suspends = self.resumes = 0

    def suspend(self):
        self.suspends += 1
        self.suspended = True

    def resume(self):
        self.resumes += 1
        self.suspended = False

    def state(self):
        return QtAudio.State.SuspendedState if self.suspended else super().state()

    def advance(self):
        if not self.suspended:
            super().advance()


class ReadingPauseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='maica-reading-pause-')
        self.root = Path(self.temp.name)
        self.player = Player()
        self.gate = threading.Event()
        self.gate.set()
        self.calls = []
        self.music_controllers = []
        owner = self

        class Provider:
            def synthesize_file(self, text, token):
                owner.calls.append(text)
                owner.gate.wait(3)
                token.check()
                path = owner.root / (uuid.uuid4().hex + '.wav')
                path.write_text(text, encoding='utf-8')
                return path

        self.controller = SpeechController({'language': 'en'},
                                           provider_factory=lambda _: Provider(), player=self.player)
        self.events = []
        self.controller.event.connect(self.events.append)

    def tearDown(self):
        self.gate.set()
        self.controller.close()
        self.controller._executor.shutdown(wait=True, cancel_futures=True)
        APP.processEvents()
        for music in self.music_controllers:
            self.controller.event.disconnect(music.speech_event)
            music.shutdown()
            dispose(music)
        self.music_controllers.clear()
        self.controller._provider_factory = None
        dispose(self.controller)
        dispose(self.player)
        try:
            self.assertEqual(list(self.root.iterdir()), [])
        finally:
            self.temp.cleanup()

    def start(self, text='First line. Second line.'):
        self.controller.begin('reading-one')
        self.controller.finish('reading-one', text)
        wait_until(lambda: self.controller._session.pending == 0)
        return self.controller._session

    def music(self):
        music = LocalMusicController(player_factory=music_tests.FakePlayer)
        self.music_controllers.append(music)
        self.controller.event.connect(music.speech_event)
        return music

    def test_two_cycles_keep_token_artifact_position_and_synthesis_count(self):
        session = self.start()
        path = self.player.current_path
        for _ in range(2):
            self.assertTrue(self.controller.pause('reading-one'))
            self.assertFalse(self.controller.pause('reading-one'))
            self.player.amplitude_for.emit(path, .9)
            self.assertIs(self.controller._session, session)
            self.assertFalse(session.token.cancelled)
            self.assertTrue(self.controller.resume('reading-one'))
            self.assertFalse(self.controller.resume('reading-one'))
        self.assertEqual((self.player.pause_count, self.player.resume_count), (2, 2))
        self.assertEqual(self.player.position, 37)
        self.assertEqual(self.player.paths, [path])
        self.assertCountEqual(self.calls, ['First line.', 'Second line.'])
        self.player.finished.emit(path)
        self.assertEqual(self.player.texts, ['First line.', 'Second line.'])
        self.player.finished.emit(self.player.current_path)
        self.assertEqual([e['kind'] for e in self.events].count('speech.finished'), 1)

    def test_pending_synthesis_finishes_without_starting_or_finishing_paused_session(self):
        self.gate.clear()
        self.controller.begin('reading-one')
        self.controller.finish('reading-one', 'Frozen source.')
        session = self.controller._session
        wait_until(lambda: len(self.calls) == 1)
        self.controller.pause('reading-one')
        self.gate.set()
        wait_until(lambda: session.pending == 0)
        self.assertEqual(self.player.paths, [])
        self.assertIs(self.controller._session, session)
        self.assertNotIn('speech.finished', [e['kind'] for e in self.events])
        self.controller.resume('reading-one')
        self.assertEqual(self.player.texts, ['Frozen source.'])
        self.assertEqual(self.calls, ['Frozen source.'])

    def test_pause_holds_unsent_segments_until_explicit_continue(self):
        self.gate.clear()
        lines = ['First line.', 'Second line.', 'Third line.', 'Fourth line.']
        self.controller.begin('reading-one')
        self.controller.finish('reading-one', ' '.join(lines))
        session = self.controller._session
        wait_until(lambda: len(self.calls) == 2)
        self.controller.pause('reading-one')
        self.gate.set()
        wait_until(lambda: session.pending == 2)
        QTest.qWait(40)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.player.paths, [])
        self.controller.resume('reading-one')
        wait_until(lambda: session.pending == 0)
        for _ in lines:
            self.player.finished.emit(self.player.current_path)
        self.assertEqual(self.player.texts, lines)
        self.assertCountEqual(self.calls, lines)
        self.assertFalse(self.controller.active_turn_id)

    def test_stop_wakes_unsent_workers_without_sending_more_requests(self):
        self.gate.clear()
        self.controller.begin('reading-one')
        self.controller.finish('reading-one', 'First line. Second line. Third line. Fourth line.')
        session = self.controller._session
        wait_until(lambda: len(self.calls) == 2)
        self.controller.pause('reading-one')
        self.gate.set()
        wait_until(lambda: session.pending == 2)
        self.controller.cancel('Stop while queued synthesis waits')
        self.controller._executor.shutdown(wait=True, cancel_futures=True)
        APP.processEvents()
        self.assertTrue(session.token.cancelled)
        self.assertEqual(len(self.calls), 2)
        self.assertFalse(self.controller.resume('reading-one'))
        self.assertEqual(self.player.paths, [])

    def test_second_pause_rechecks_workers_notified_by_continue_before_admission(self):
        awakened = threading.Event()
        release = threading.Event()
        self.addCleanup(release.set)

        class DelayedWake(threading.Condition):
            waits = 0
            wakes = 0

            def wait(self, timeout=None):
                self.waits += 1
                result = super().wait(timeout)
                self.wakes += 1
                if self.wakes == 2:
                    awakened.set()
                # Model a notified worker that has not reacquired admission yet.
                self.release()
                try:
                    release.wait(3)
                finally:
                    self.acquire()
                return result

        self.gate.clear()
        self.controller.begin('reading-one')
        session = self.controller._session
        condition = session.synthesis_condition = DelayedWake()
        lines = ['First line.', 'Second line.', 'Third line.', 'Fourth line.']
        self.controller.finish('reading-one', ' '.join(lines))
        wait_until(lambda: len(self.calls) == 2)
        self.controller.pause('reading-one')
        self.gate.set()
        wait_until(lambda: condition.waits == 2 and session.pending == 2)
        self.controller.resume('reading-one')
        wait_until(awakened.is_set)
        self.controller.pause('reading-one')
        release.set()
        wait_until(lambda: condition.waits == 4)
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(self.controller.paused)
        self.assertCountEqual(self.player.texts, ['First line.'])
        self.controller.resume('reading-one')
        wait_until(lambda: session.pending == 0)
        for _ in lines:
            self.player.finished.emit(self.player.current_path)
        self.assertEqual(self.player.texts, lines)
        self.assertCountEqual(self.calls, lines)

    def test_end_callback_during_pause_holds_next_segment_and_terminal(self):
        for text in ('One line.', 'One line. Next line.'):
            with self.subTest(text=text):
                session = self.start(text)
                self.controller.pause('reading-one')
                count = len(self.player.paths)
                self.player.finished.emit(self.player.current_path)
                self.assertEqual(len(self.player.paths), count)
                self.assertIs(self.controller._session, session)
                self.assertFalse(session.playing)
                self.controller.resume('reading-one')
                if session.next_sequence == 1:
                    self.assertIsNone(self.controller._session)
                else:
                    self.assertEqual(self.player.texts[-1], 'Next line.')
                    self.player.finished.emit(self.player.current_path)

    def test_boundary_pause_from_audio_finished_does_not_start_next(self):
        session = self.start()
        self.controller.event.connect(lambda e: self.controller.pause('reading-one')
                                      if e['kind'] == 'audio.finished' else None)
        self.player.finished.emit(self.player.current_path)
        self.assertTrue(session.paused)
        self.assertEqual(len(self.player.paths), 1)
        self.controller.resume('reading-one')
        self.assertEqual(len(self.player.paths), 2)

    def test_cancel_replace_close_and_late_controls_cannot_revive(self):
        old = self.start()
        path = self.player.current_path
        self.controller.pause('reading-one')
        self.controller.cancel('explicit Stop')
        self.assertFalse(self.controller.resume('reading-one'))
        self.assertTrue(old.token.cancelled)
        self.controller.begin('new-chat')
        self.controller.finish('new-chat', 'New reply.')
        wait_until(lambda: self.player.texts[-1] == 'New reply.')
        active = self.controller._session
        self.player.finished.emit(path)
        self.player.failed.emit(path, 'late')
        self.player.amplitude_for.emit(path, 1)
        self.assertFalse(self.controller.pause('new-chat'))
        self.assertFalse(self.controller.resume('reading-one'))
        self.assertIs(self.controller._session, active)
        self.controller.close()
        self.assertFalse(self.controller.resume('new-chat'))

    def test_reentrant_stop_or_new_pause_on_continue_cannot_play(self):
        session = self.start()
        self.controller.pause('reading-one')
        def pause_again(event):
            if event['kind'] == 'speech.resumed':
                self.controller.pause('reading-one')
        self.controller.event.connect(pause_again)
        self.assertFalse(self.controller.resume('reading-one'))
        self.assertTrue(session.paused)
        self.assertEqual(self.player.resume_count, 0)
        self.controller.event.disconnect(pause_again)
        self.controller.event.connect(lambda e: self.controller.cancel()
                                      if e['kind'] == 'speech.resumed' else None)
        self.assertFalse(self.controller.resume('reading-one'))
        self.assertEqual(self.player.resume_count, 0)

    def test_failed_paused_output_retires_all_ready_audio_without_reviving(self):
        session = self.start()
        self.controller.pause('reading-one')
        self.player.failed.emit(self.player.current_path, 'Synthetic device failure')
        self.assertTrue(session.token.cancelled)
        self.assertFalse(self.controller.active_turn_id)
        self.assertFalse(self.controller.resume('reading-one'))
        self.assertEqual(self.player.texts, ['First line.'])
        self.assertEqual([e['kind'] for e in self.events].count('speech.failed'), 1)
        self.assertNotIn('speech.finished', [e['kind'] for e in self.events])

    def test_queue_new_voice_retires_paused_reading_but_ordinary_chat_still_queues(self):
        self.controller.configure({'language': 'en', 'speech_queue_behavior': 'queue'})
        music = self.music()
        old = self.start()
        path = self.player.current_path
        self.controller.pause('reading-one')
        self.controller.begin('new-chat')
        self.controller.finish('new-chat', 'New reply.')
        wait_until(lambda: self.player.texts[-1] == 'New reply.')
        new = self.controller._session
        self.assertTrue(old.token.cancelled)
        self.assertFalse(Path(path).exists())
        self.assertEqual(music.focus, {'speech': 'new-chat'})
        self.assertFalse(self.controller.resume('reading-one'))
        late = self.root / 'late-reading.wav'
        late.write_text('Old voice.', encoding='utf-8')
        self.controller._owned_paths.add(str(late))
        self.controller._on_synthesis_done(old.generation, 2, 'Old voice.', str(late), '')
        self.player.finished.emit(path)
        self.player.failed.emit(path, 'late')
        self.assertFalse(late.exists())
        self.assertIs(self.controller._session, new)
        self.controller.begin('queued-chat')
        self.controller.finish('queued-chat', 'Queued reply.')
        self.assertIs(self.controller._session, new)
        self.assertNotIn('Queued reply.', self.calls)
        self.assertIn('queued-chat', self.controller._deferred)
        self.player.finished.emit(self.player.current_path)
        wait_until(lambda: self.player.texts[-1] == 'Queued reply.')
        self.assertEqual(music.focus, {'speech': 'queued-chat'})
        self.assertCountEqual(self.calls, ['First line.', 'Second line.', 'New reply.', 'Queued reply.'])
        self.player.finished.emit(self.player.current_path)
        self.assertEqual(music.focus, {})

    @contextmanager
    def window(self):
        with reading_tests.ReadingWindowTests().window() as window:
            window.speech.close()
            window.speech = self.controller
            self.controller.event.connect(window._handle_speech_event)
            window.open_reading_desk()
            window.tts_enabled = True
            window.current_config['language'] = 'en'
            window._request_turn = Mock()
            try:
                yield window
            finally:
                self.controller.event.disconnect(window._handle_speech_event)

    def test_read_write_controls_keep_frozen_source_music_focus_and_main_draft(self):
        with self.window() as window:
            desk = window.reading_dialog
            window.input_box.setPlainText('Unsent main draft.')
            music = self.music()
            music.select(music_tests.wav_file(self.root))
            music.toggle()
            count = music.player.play_count
            desk.source.setPlainText('Original passage. Second line.')
            desk.read_button.click()
            turn = window._reading_speech_turn
            wait_until(lambda: self.controller._session.pending == 0)
            for _ in range(2):
                desk.read_button.click()
                self.assertEqual(desk.read_button.text(), 'Continue Read')
                self.assertTrue(desk.stop_read_button.isVisible())
                self.assertEqual(music.focus, {'speech': turn})
                self.assertEqual(music.player.play_count, count)
                self.assertFalse(window.voice_input.busy)
                self.assertFalse(window.voice_resume_timer.isActive())
                desk.source.setPlainText('Edited draft, not the submitted passage.')
                desk.tabs.setCurrentWidget(desk.writing)
                self.assertEqual(desk.writing.read_button.text(), 'Continue Read')
                desk.writing.read_button.click()
                desk.tabs.setCurrentIndex(0)
                self.assertEqual(desk.read_button.text(), 'Pause Read')
            self.assertEqual(self.player.texts, ['Original passage.'])
            self.assertCountEqual(self.calls, ['Original passage.', 'Second line.'])
            self.assertEqual(window.input_box.toPlainText(), 'Unsent main draft.')
            window._request_turn.assert_not_called()
            desk.stop_read_button.click()
            self.assertFalse(desk.reading)
            self.assertIn('Reading ended.', desk.status.text())
            self.assertEqual(desk.status.text(), desk.writing.status.text())
            self.assertFalse(self.controller.resume(turn))
            self.assertEqual(music.focus, {})
            music.toggle()  # Preserve the user's own pause after focus has released.
            self.assertFalse(music.want_playing)
            (self.root / '一首 song.wav').unlink()

    def test_hide_escape_tts_off_settings_and_recording_retire_paused_owner(self):
        with self.window() as window:
            desk = window.reading_dialog
            for action in ('hide', 'escape', 'tts-off', 'settings', 'recording', 'reply'):
                with self.subTest(action=action):
                    desk.show()
                    window.tts_enabled = True
                    window.read_passage('A frozen reading.')
                    turn = window._reading_speech_turn
                    wait_until(lambda: self.controller._session.pending == 0)
                    desk.read_button.click()
                    self.assertTrue(self.controller.paused)
                    if action == 'hide':
                        desk.hide()
                    elif action == 'escape':
                        from PySide6.QtCore import Qt
                        QTest.keyClick(desk, Qt.Key.Key_Escape)
                    elif action == 'tts-off':
                        window.toggle_tts()
                    elif action == 'settings':
                        window._apply_speech_settings({'language': 'en', 'tts_enabled': False})
                    elif action == 'recording':
                        with patch.object(window.voice_input, 'start', return_value=False) as capture:
                            window.listen_once()
                            capture.assert_called_once()
                    else:
                        self.controller.begin('new-reply')
                    self.assertFalse(desk.reading)
                    self.assertFalse(self.controller.resume(turn))
                    window.toggle_reading_pause()
                    self.assertNotEqual(self.controller.active_turn_id, turn)
                    self.controller.cancel()

    def test_real_send_path_retires_queue_reading_before_new_runtime_voice(self):
        with self.window() as window:
            self.controller.configure({'language': 'en', 'speech_queue_behavior': 'queue'})
            window.read_passage('An old passage.')
            old_id = window._reading_speech_turn
            wait_until(lambda: self.controller._session.pending == 0)
            old = self.controller._session
            path = self.player.current_path
            window.toggle_reading_pause()
            window.chat_requested.disconnect(window.worker.chat)
            requests = []
            window.chat_requested.connect(lambda text, turn: requests.append((text, turn)))
            del window._request_turn  # Exercise the real ordinary Send/_request_turn path.
            window.input_box.setPlainText('A new deliberate message.')
            window.send_chat()
            self.assertEqual(len(requests), 1)
            text, turn = requests[0]
            self.assertEqual(text, 'A new deliberate message.')
            self.assertTrue(old.token.cancelled)
            self.assertFalse(window.reading_dialog.reading)
            self.assertFalse(self.controller.active_turn_id)
            self.assertFalse(self.controller.resume(old_id))
            window._handle_runtime_event(dict(turn_id=turn, sequence=1, kind='turn.started', payload={}))
            window._handle_runtime_event(dict(turn_id=turn, sequence=2, kind='dialogue.final',
                                              payload={'text': 'A fresh answer.'}))
            wait_until(lambda: self.player.texts[-1] == 'A fresh answer.')
            self.assertEqual(self.controller.active_turn_id, turn)
            self.assertEqual(self.controller._deferred, {})
            self.player.finished.emit(path)
            self.player.failed.emit(path, 'late')
            window.toggle_reading_pause()
            self.assertEqual(self.controller.active_turn_id, turn)
            self.assertFalse(self.controller.paused)
            self.assertCountEqual(self.calls, ['An old passage.', 'A fresh answer.'])


class PlayerPauseTests(unittest.TestCase):
    def test_streaming_controller_reuses_ready_segments_in_original_order(self):
        calls = []
        class Provider:
            def synthesize_stream(self, text, receive, token):
                calls.append(text)
                receive(b'\x00\x20' * 400)

        player = QtAudioPlayer()
        self.addCleanup(dispose, player)
        with patch('speech.QtPCMPlayer', side_effect=lambda parent: QtPCMPlayer(parent, sink_factory=Sink)):
            controller = SpeechController({'language': 'en', 'tts_bailian_sample_rate': 1000},
                                          provider_factory=lambda _: Provider(), player=player)
            self.addCleanup(dispose, controller)
            events = []
            controller.event.connect(events.append)
            try:
                controller.begin('reading-stream')
                controller.finish('reading-stream', 'First line. Next line.')
                wait_until(lambda: controller._session.pending == 0)
                session = controller._session
                artifact = session.active
                sink = player._pcm_player.sink
                for _ in range(2):
                    controller.pause('reading-stream')
                    self.assertTrue(player._pcm_player.paused)
                    self.assertIs(session.active, artifact)
                    controller.resume('reading-stream')
                    player._pcm_player.timer.stop()
                    self.assertIs(player._pcm_player.sink, sink)
                started = [e for e in events if e['kind'] == 'audio.started']
                self.assertEqual(len(started), 1)
                for _ in range(30):
                    if controller.active_turn_id:
                        player._pcm_player.sink.advance()
                        player._pcm_player._pump()
                self.assertFalse(controller.active_turn_id)
                self.assertCountEqual(calls, ['First line.', 'Next line.'])
                self.assertEqual([e['kind'] for e in events].count('audio.started'), 2)
                self.assertEqual([e['kind'] for e in events].count('speech.finished'), 1)
            finally:
                controller.close()
                controller._executor.shutdown(wait=True, cancel_futures=True)
                APP.processEvents()
            self.assertFalse(controller._owned_streams)

    def test_file_player_keeps_same_backend_source_position_and_no_seek(self):
        player = QtAudioPlayer()
        self.addCleanup(dispose, player)
        self.addCleanup(player.close)
        backends = []
        def install():
            backend = music_tests.FakePlayer(player)
            backends.append(backend)
            player.player = backend
            backend.playbackStateChanged.connect(player._on_playback_state)
        player._ensure_player = install
        finished, started = [], []
        player.finished.connect(finished.append)
        player.started.connect(started.append)
        player.play('/tmp/synthetic-reading.wav')
        backend = player.player
        backend.setPosition(1750)
        source = backend.source
        for _ in range(2):
            player.pause()
            player.pause()
            self.assertIs(player.player, backend)
            self.assertEqual(backend.state, QMediaPlayer.PlaybackState.PausedState)
            player.resume()
            player.resume()
            self.assertEqual(backend.position, 1750)
            self.assertEqual(backend.source, source)
        self.assertEqual(len(backends), 1)
        self.assertEqual(backend.play_count, 3)
        self.assertEqual(len(started), 1)
        self.assertEqual(finished, [])
        player.stop()
        player.resume()
        self.assertIsNone(player.player)

    def test_pcm_two_cycles_keep_sink_buffer_timeline_and_exact_bytes(self):
        player = QtPCMPlayer(sink_factory=Sink)
        self.addCleanup(dispose, player)
        buffer = PCMBuffer(CancellationToken())
        self.addCleanup(buffer.close)
        self.addCleanup(player.stop)
        data = b'\x00\x20' * 800
        buffer.write(data)
        buffer.finish()
        finished = []
        player.finished.connect(finished.append)
        player.play('pcm-one', buffer, 1000)
        player.timer.stop()
        sink = player.sink
        for _ in range(2):
            player.pause()
            snapshot = (buffer.snapshot(), player.written, bytes(sink.payload), sink.processed)
            sink.advance()
            player._pump()
            self.assertEqual(snapshot, (buffer.snapshot(), player.written, bytes(sink.payload), sink.processed))
            self.assertFalse(player.timer.isActive())
            self.assertFalse(finished)
            player.resume()
            player.timer.stop()
            self.assertIs(player.sink, sink)
            self.assertIs(player.buffer, buffer)
        self.assertEqual((sink.suspends, sink.resumes), (2, 2))
        for _ in range(20):
            sink.advance()
            player._pump()
        self.assertEqual(finished, ['pcm-one'])
        self.assertEqual(sink.payload, data)

    def test_pcm_pause_backpressure_and_cancel_release_producer(self):
        token = CancellationToken()
        buffer = PCMBuffer(token, capacity=8)
        player = QtPCMPlayer(sink_factory=Sink)
        self.addCleanup(dispose, player)
        self.addCleanup(buffer.close)
        self.addCleanup(player.stop)
        player.play('pcm-one', buffer, 1000)
        player.pause()
        result = []
        def produce():
            try:
                buffer.write(b'\x00\x20' * 100)
            except TurnCancelled:
                result.append('cancelled')
        worker = threading.Thread(target=produce)
        worker.start()
        try:
            wait_until(lambda: buffer.snapshot()[0] == 8)
            self.assertTrue(worker.is_alive())
            player._pump()
            self.assertEqual(buffer.snapshot()[0], 8)
            self.assertEqual(player.written, 0)
        finally:
            token.cancel()
            player.stop()
            worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, ['cancelled'])
        player.resume()
        self.assertFalse(player.timer.isActive())
        self.assertIsNone(player.sink)

    def test_pause_inside_pcm_started_callback_freezes_remaining_pump(self):
        player = QtPCMPlayer(sink_factory=Sink)
        self.addCleanup(dispose, player)
        buffer = PCMBuffer(CancellationToken())
        self.addCleanup(buffer.close)
        self.addCleanup(player.stop)
        buffer.write(b'\x00\x20' * 100)
        buffer.finish()
        player.started.connect(lambda _: player.pause())
        finished = []
        player.finished.connect(finished.append)
        player.play('pcm-one', buffer, 1000)
        self.assertTrue(player.paused)
        self.assertFalse(player.timer.isActive())
        self.assertEqual(finished, [])
        player.resume()
        player.timer.stop()
        player.sink.advance()
        player._pump()
        self.assertEqual(finished, ['pcm-one'])


if __name__ == '__main__':
    unittest.main()
