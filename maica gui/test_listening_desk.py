"""Local listening with synthetic audio/state, fake players and fake providers."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, PropertyMock, patch
import wave

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtCore import QEvent, QObject, QUrl, Signal
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtMultimedia import QAudioBufferOutput, QMediaPlayer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from image_attachments import ImageAttachment
from listening_desk import ListeningDeskDialog, LocalMusicController, local_audio_path, song_prompt
import test_reading_desk as reading_tests
import test_writing_revision as revision_tests

APP = QApplication.instance() or QApplication([])


def wav_file(base, name='一首 song.wav'):
    path = Path(base) / name
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(8000)
        stream.writeframes(b'\0\0' * 8000)
    return path


class FakePlayer(QObject):
    positionChanged = Signal(int)
    durationChanged = Signal(int)
    playbackStateChanged = Signal(object)
    mediaStatusChanged = Signal(object)
    errorOccurred = Signal(object, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.output = Mock()
        self.state = QMediaPlayer.PlaybackState.StoppedState
        self.play_count = 0
        self.position = 0
        self.source = QUrl()

    def audioOutput(self):
        return self.output

    def setSource(self, source):
        self.source = source
        self.durationChanged.emit(60000)

    def isSeekable(self):
        return True

    def play(self):
        self.play_count += 1
        self.state = QMediaPlayer.PlaybackState.PlayingState
        self.playbackStateChanged.emit(self.state)

    def pause(self):
        self.state = QMediaPlayer.PlaybackState.PausedState
        self.playbackStateChanged.emit(self.state)

    def stop(self):
        self.state = QMediaPlayer.PlaybackState.StoppedState
        self.playbackStateChanged.emit(self.state)
        self.setPosition(0)

    def setPosition(self, value):
        self.position = value
        self.positionChanged.emit(value)


class ListeningTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='maica-song-')
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.path = wav_file(self.base)
        self.music = LocalMusicController(player_factory=FakePlayer)
        self.addCleanup(self.dispose, self.music)

    def dispose(self, obj):
        if isinstance(obj, ListeningDeskDialog):
            obj.close()
            obj.music.shutdown()
        else:
            obj.shutdown()
        obj.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_only_local_supported_audio_and_no_autoplay_or_audio_device_probe(self):
        factory = self.music.player_factory = Mock(side_effect=FakePlayer)
        self.music.select(self.path)
        self.assertEqual(self.music.path, self.path)
        self.assertIsNone(self.music.player)
        factory.assert_not_called()
        for name in ('https://example.test/song.mp3', '//server/song.wav', '\\\\server\\song.wav'):
            with self.assertRaises(ValueError):
                local_audio_path(name)
        for name, content in (('renamed.mp3', b'#EXTM3U\nhttps://example.test/x'),
                              ('list.m3u', b'#EXTM3U'), ('zero.wav', b'')):
            path = self.base / name
            path.write_bytes(content)
            with self.assertRaises(ValueError):
                self.music.select(path)
            self.assertEqual(self.music.path, self.path)

    def test_play_pause_seek_volume_end_and_error_are_local(self):
        self.music.select(self.path)
        self.music.toggle()
        player = self.music.player
        self.assertTrue(player.source.isLocalFile())
        self.assertEqual(player.source.toLocalFile(), str(self.path))
        self.assertEqual(self.music.state, 'Playing locally.')
        self.music.seek(12345)
        self.assertEqual(self.music.position, 12345)
        self.music.set_volume(0)
        player.output.setVolume.assert_called_with(0)
        self.music.toggle()
        self.assertFalse(self.music.want_playing)
        self.music.toggle()
        player.mediaStatusChanged.emit(QMediaPlayer.MediaStatus.EndOfMedia)
        self.assertFalse(self.music.want_playing)
        player.errorOccurred.emit(QMediaPlayer.Error.FormatError, 'Private file path must not be shown')
        self.assertNotIn('Private file path', self.music.state)
        self.assertFalse(self.music.want_playing)

    def test_overlapping_voice_focus_old_terminal_and_user_pause(self):
        self.music.select(self.path)
        self.music.toggle()
        player = self.music.player
        def speech(kind, token):
            self.music.speech_event({'kind': kind, 'payload': {'turn_id': token}})
        speech('speech.started', 'old')
        speech('speech.started', 'new')
        self.music.set_focus('input', 'mic', True)
        speech('speech.finished', 'old')
        self.assertEqual(player.play_count, 1)
        speech('speech.finished', 'new')
        self.assertEqual(player.play_count, 1)
        self.music.set_focus('input', 'mic', False)
        self.assertEqual(player.play_count, 2)
        speech('speech.started', 'third')
        self.music.toggle()  # The user cancels playback intent while voice owns output.
        speech('speech.cancelled', 'third')
        self.assertEqual(player.play_count, 2)
        self.assertFalse(self.music.want_playing)

    def test_play_while_voice_busy_waits_and_stop_never_resumes(self):
        self.music.set_focus('speech', 'owned', True)
        self.music.select(self.path)
        self.music.toggle()
        player = self.music.player
        self.assertEqual(player.play_count, 0)
        self.music.stop()
        self.music.set_focus('speech', 'owned', False)
        self.assertEqual(player.play_count, 0)
        self.music.toggle()
        self.assertEqual(player.play_count, 1)

    def test_track_replacement_and_shutdown_reject_old_callbacks(self):
        self.music.select(self.path)
        self.music.toggle()
        old = self.music.player
        self.music.select(wav_file(self.base, 'next.wav'))
        old.errorOccurred.emit(QMediaPlayer.Error.FormatError, 'Old failure')
        old.durationChanged.emit(999999)
        old.mediaStatusChanged.emit(QMediaPlayer.MediaStatus.EndOfMedia)
        self.assertIn('Ready', self.music.state)
        self.assertEqual(self.music.duration, 0)
        self.music.toggle()
        new = self.music.player
        self.music.shutdown()
        self.music.set_focus('speech', 'late', True)
        self.music.toggle()
        self.assertIsNone(self.music.player)
        self.assertEqual(new.play_count, 1)

    def test_prompt_is_bilingual_user_words_only_not_file_or_heard_claim(self):
        title, note = 'A title "} [source]', 'A place I remember.\n一段自己的感想。'
        for language, prefix in (('zh', '我想把'), ('en', 'I want to share')):
            prompt = song_prompt(title, note, language)
            self.assertTrue(prompt.startswith(prefix))
            self.assertEqual(json.loads(prompt.splitlines()[1]), dict(chosen_title=title, my_association=note))
            self.assertNotIn(str(self.base), prompt)
        for note in (' ', 'x' * 1601):
            with self.assertRaises(ValueError):
                song_prompt('Title', note)

    def test_desk_selection_ime_owned_results_and_close(self):
        desk = ListeningDeskDialog(player_factory=FakePlayer)
        self.addCleanup(self.dispose, desk)
        requests = []
        desk.discuss_requested.connect(lambda: requests.append(True))
        desk.title.setText('My chosen title')
        desk.note.setPlainText('Keep my own association.')
        with patch('listening_desk.QFileDialog.getOpenFileName', return_value=(str(self.path), '')):
            desk.choose()
        self.assertEqual(desk.title.text(), 'My chosen title')
        self.assertIsNone(desk.music.player)
        APP.sendEvent(desk.title, QInputMethodEvent('曲名输入', []))
        desk.ask()
        APP.sendEvent(desk.title, QInputMethodEvent())
        APP.sendEvent(desk.note, QInputMethodEvent('感想输入', []))
        desk.ask()
        self.assertEqual(requests, [])
        APP.sendEvent(desk.note, QInputMethodEvent())
        desk.ask()
        self.assertEqual(requests, [True])
        desk.begin_discussion('owned')
        desk.accept_result(dict(ok=True, turn_id='old', text='Stale'))
        self.assertEqual(desk.reply.toPlainText(), '')
        desk.accept_result(dict(ok=True, turn_id='owned', text='A synthetic reply.'))
        for kind in ('failed', 'cancelled'):
            desk.begin_discussion(kind)
            desk.accept_result(dict(ok=False, turn_id=kind, cancelled=kind == 'cancelled'))
            self.assertEqual(desk.note.toPlainText(), 'Keep my own association.')
            self.assertEqual(desk.reply.toPlainText(), 'A synthetic reply.')
        desk.music.toggle()
        player = desk.music.player
        desk.seek_bar.setValue(12345)
        self.assertEqual(player.position, 12345)
        desk.music.set_focus('speech', 'voice', True)
        desk.close()
        desk.music.set_focus('speech', 'voice', False)
        self.assertEqual(player.play_count, 1)
        self.assertFalse(desk.music.want_playing)

    def test_native_qt_decodes_generated_wav_without_audio_output(self):
        # No QAudioOutput: decode into Qt buffers, never the workstation's speakers.
        player = QMediaPlayer()
        buffer = QAudioBufferOutput()
        player.setAudioBufferOutput(buffer)
        buffers, errors = [], []
        buffer.audioBufferReceived.connect(lambda data: buffers.append(data.byteCount()))
        player.errorOccurred.connect(lambda *args: errors.append(args))
        try:
            player.setSource(QUrl.fromLocalFile(str(self.path)))
            player.play()
            deadline = time.monotonic() + 8
            while not any(buffers) and not errors and time.monotonic() < deadline:
                QTest.qWait(20)
            self.assertEqual(errors, [])
            self.assertGreater(sum(buffers), 0, 'Native Qt must actually decode the synthetic WAV')
        finally:
            player.stop()
            # Qt's buffer output retains a back-reference; destroy it while
            # the player still exists, not in a later unrelated GUI event loop.
            buffer.deleteLater()
            APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            player.deleteLater()
            APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class ListeningWindowTests(unittest.TestCase):
    window = reading_tests.ReadingWindowTests.window
    wait = revision_tests.RevisionWindowTests.wait

    def test_offline_menu_playback_and_audio_focus_do_not_touch_chat_or_microphone(self):
        with self.window() as window, tempfile.TemporaryDirectory(prefix='maica-music-local-') as tmp:
            window._request_turn = Mock()
            window.voice_input.start = Mock()
            window.speech.begin = Mock()
            window.open_listening_desk()
            desk = window.listening_dialog
            desk.music.player_factory = FakePlayer
            desk.music.select(wav_file(tmp))
            desk.play_button.click()
            player = desk.music.player
            window._handle_speech_event(dict(kind='speech.started', payload=dict(turn_id='voice')))
            self.assertEqual(player.state, QMediaPlayer.PlaybackState.PausedState)
            window._handle_speech_event(dict(kind='speech.finished', payload=dict(turn_id='voice')))
            self.assertEqual(player.state, QMediaPlayer.PlaybackState.PlayingState)
            window.backend_ready_result = dict(ok=False)
            desk.note.setPlainText('An offline note.')
            desk.ask_button.click()
            self.assertIn('stays local', desk.status.text())
            desk.close()
            window.open_listening_desk()
            self.assertIs(window.listening_dialog, desk)
            self.assertEqual(desk.note.toPlainText(), 'An offline note.')
            self.assertFalse(desk.music.want_playing)
            window._request_turn.assert_not_called()
            window.voice_input.start.assert_not_called()
            window.speech.begin.assert_not_called()

    def test_two_bilingual_thoughts_use_actual_worker_engine_and_preserve_draft(self):
        with tempfile.TemporaryDirectory(prefix='maica-music-chat-') as tmp:
            with revision_tests.RevisionWindowTests.window(self, Path(tmp) / 'test.db') as (window, engine):
                window.open_listening_desk()
                desk = window.listening_dialog
                window.input_box.setPlainText('An unsent main draft / 草稿')
                marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
                window.image_composer.images = [marker]
                desk.title.setText('A deliberately supplied title')
                for i, language, note, text in (
                    (0, 'en', 'It reminds me of walking home.', 'Which part of that walk came back to you?'),
                    (1, 'zh', '让我想到放学回家的那条路。', '那条路上，有没有一个你特别记得的地方？'),
                ):
                    window.current_config['language'] = engine.config['language'] = language
                    desk.note.setPlainText(note)
                    engine.client.chat_with_usage.return_value = dict(
                        content=json.dumps(dict(text=text, emotion='gentle', action={})), complete=True, usage={})
                    with patch.object(window, '_composer_is_composing', return_value=True):
                        desk.ask()
                    self.assertEqual(engine.client.chat_with_usage.call_count, i)
                    desk.ask_button.click()
                    self.wait(lambda: not desk.turn_id and desk.reply.toPlainText() == text)
                    sent = engine.client.chat_with_usage.call_args.args[0]
                    prompt = next(message['content'] for message in reversed(sent) if message['role'] == 'user')
                    self.assertEqual(json.loads(prompt.splitlines()[1])['my_association'], note)
                    self.assertNotIn(tmp, prompt)
                    self.assertEqual(window.root_widget.reply.toPlainText(), text)
                    self.assertEqual(window.input_box.toPlainText(), 'An unsent main draft / 草稿')
                    self.assertIs(window.image_composer.images[0], marker)
                self.assertEqual(engine.client.chat_with_usage.call_count, 2)
                self.assertEqual(len(engine.store.recent_messages()), 4)

    def test_open_during_speech_and_current_input_ownership_pause_without_starting_capture(self):
        with self.window() as window, tempfile.TemporaryDirectory(prefix='maica-music-focus-') as tmp:
            window._handle_speech_event(dict(kind='speech.started', payload=dict(turn_id='already-speaking')))
            window.open_listening_desk()
            desk = window.listening_dialog
            desk.music.player_factory = FakePlayer
            desk.music.select(wav_file(tmp))
            desk.play_button.click()
            player = desk.music.player
            self.assertEqual(player.play_count, 0)
            window._handle_speech_event(dict(kind='speech.finished', payload=dict(turn_id='old')))
            self.assertEqual(player.play_count, 0)
            with patch.object(type(window.voice_input), 'busy', new_callable=PropertyMock, return_value=True):
                window._handle_voice_input_event(dict(kind='connecting'))
            window._handle_speech_event(dict(kind='speech.finished', payload=dict(turn_id='already-speaking')))
            self.assertEqual(player.play_count, 0)
            window._handle_voice_input_event(dict(kind='idle'))
            self.assertEqual(player.play_count, 1)
            desk.stop_button.click()
            window._handle_voice_input_event(dict(kind='idle'))
            self.assertEqual(player.play_count, 1)

    def test_apply_disabling_voice_releases_silently_cancelled_speech_focus(self):
        with self.window() as window, tempfile.TemporaryDirectory(prefix='maica-music-apply-') as tmp:
            window.open_listening_desk()
            music = window.listening_dialog.music
            music.player_factory = FakePlayer
            music.select(wav_file(tmp))
            music.toggle()
            player = music.player
            window.speech.begin('preparing-only')  # No text queued: no provider or playback.
            self.assertIn('speech', music.focus)
            self.assertEqual(player.state, QMediaPlayer.PlaybackState.PausedState)
            window._apply_speech_settings(dict(tts_enabled=False))
            self.assertNotIn('speech', music.focus)
            self.assertEqual(player.state, QMediaPlayer.PlaybackState.PlayingState)


if __name__ == '__main__':
    unittest.main()
