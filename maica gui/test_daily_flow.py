"""The existing daily journey with fake providers, temporary state and actual controls."""
from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import uuid

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtCore import QEvent
from PySide6.QtGui import QAction, QImage
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication
from creative_writing import format_work
from image_composer import prepare_image
from return_threads import snapshot
from speech import SpeechController
import test_reading_dictation as reading_tests
import test_reading_pause as pause_tests
import test_table_dictation as input_tests
import test_listening_desk as music_tests
import test_writing_revision as revision_tests

APP = QApplication.instance() or QApplication([])


class DailyFlowTests(unittest.TestCase):
    wait = reading_tests.ReadingDictationTests.wait

    @contextmanager
    def window(self):
        with tempfile.TemporaryDirectory(prefix='maica-daily-flow-') as temp:
            base = Path(temp)
            player = pause_tests.Player()
            calls = []

            class Provider:
                def synthesize_file(self, text, token):
                    token.check()
                    calls.append(text)
                    path = base / (uuid.uuid4().hex + '.wav')
                    path.write_text(text, encoding='utf-8')
                    return path

            def speech(config, parent):
                return SpeechController(config, parent, provider_factory=lambda _: Provider(), player=player)

            try:
                with patch('gui_app.SpeechController', side_effect=speech):
                    with revision_tests.RevisionWindowTests.window(self, base / 'test.db') as (window, engine):
                        try:
                            yield window, engine, base, player, calls
                        finally:
                            window.stop_tts()
                            window.speech._executor.shutdown(wait=True, cancel_futures=True)
                            APP.processEvents()
            finally:
                player.deleteLater()
                APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def capture(self, window, desk, text, *, finish=True):
        provider = input_tests.SyntheticSTT(text)
        window.voice_input.provider_factory = Mock(return_value=provider)
        desk.dictate_button.click()
        self.wait(provider.entered.is_set)
        self.wait(lambda: window.voice_input.phase == 'listening')
        if finish:
            window.listen_button.click()
            self.wait(lambda: not window.voice_input.busy)
        return provider

    def cancel_input(self, window):
        next(action for action in window.findChildren(QAction)
             if action.text() == 'Cancel recording').trigger()

    def answer(self, engine, text, *, creative=False):
        engine.client.chat_with_usage.return_value = dict(
            content=text if creative else json.dumps(dict(text=text, emotion='gentle', action={})),
            complete=True, usage={})

    def finished(self, window, results, before, turn_id):
        self.wait(lambda: results.count() == before + 1 and window.input_box.isEnabled())
        result = results.at(before)[0]
        self.assertTrue(result['ok'], result.get('error'))
        self.assertEqual(result['turn_id'], turn_id)

    def test_activity_destinations_are_named_and_cancellation_restores_main_composer_hint(self):
        with self.window() as (window, engine, _base, _player, _calls):
            window.open_reading_desk()
            reading = window.reading_dialog
            window.open_listening_desk()
            window.open_table_desk()
            table = window.table_dialog
            table.place()
            table.back()
            for desk, label in ((reading, 'Read question'), (reading.writing, 'Write fragment'),
                                (window.listening_dialog, 'song thought'), (table, 'cup thought')):
                with self.subTest(destination=label):
                    if desk is reading:
                        reading.tabs.setCurrentIndex(0)
                    elif desk is reading.writing:
                        reading.tabs.setCurrentWidget(desk)
                    self.capture(window, desk, 'A reviewable thought.', finish=False)
                    self.assertEqual(window.listen_button.text(), 'Finish')
                    self.assertIn(label, window.listen_button.toolTip())
                    self.assertIn(label, window.listen_button.accessibleName())
                    self.assertIn(label, window.root_widget.voice_status.text())
                    window.voice_input._receive(window.voice_input.generation,
                                                dict(kind='transcript', text='x' * 160))
                    self.assertTrue(window.root_widget.voice_status.text().startswith('Dictating ' + label))
                    self.cancel_input(window)
                    self.assertFalse(window.voice_input.busy)
                    self.assertIn('main chat draft', window.listen_button.toolTip())
                    self.assertNotIn(label, window.listen_button.accessibleName())
                    engine.client.chat_with_usage.assert_not_called()
            provider = input_tests.SyntheticSTT('Main composer words.')
            window.voice_input.provider_factory.return_value = provider
            window.listen_button.click()
            self.wait(provider.entered.is_set)
            self.assertIn('main chat draft', window.listen_button.toolTip())
            self.assertNotIn('Dictating', window.root_widget.voice_status.text())
            self.cancel_input(window)
            engine.client.chat_with_usage.assert_not_called()

    def test_both_narration_origins_remain_frozen_across_tabs_edits_and_continue(self):
        with self.window() as (window, engine, _base, player, _calls):
            window.open_reading_desk()
            desk, writing = window.reading_dialog, window.reading_dialog.writing
            desk.source.setPlainText('The selected passage stays frozen.')
            writing.draft.setPlainText('The approved shared page stays frozen.')
            writing.add_button.click()
            window.tts_enabled = True
            for source, initial, other in (('Read passage', desk, writing), ('Write page', writing, desk)):
                with self.subTest(source=source):
                    desk.tabs.setCurrentIndex(0 if initial is desk else 1)
                    initial.read_button.click()
                    self.wait(lambda: bool(player.current_path) and window.speech._session.pending == 0)
                    turn, path = window.speech.active_turn_id, player.current_path
                    initial.read_button.click()
                    self.assertTrue(window.speech.paused)
                    self.assertEqual(desk.reading_source, source)
                    label = source.split()[0]
                    self.assertEqual(initial.read_button.text(), 'Continue ' + label)
                    desk.tabs.setCurrentIndex(1 if initial is desk else 0)
                    self.assertEqual(other.read_button.text(), 'Continue ' + label)
                    self.assertIn(source, other.read_button.toolTip())
                    self.assertIn(source, window.root_widget.voice_status.text())
                    desk.source.insertPlainText(' An unapplied source edit.')
                    writing.draft.setPlainText('An unapplied fragment, not the narrated source.')
                    self.assertIn(source, other.read_button.toolTip())
                    other.read_button.click()
                    self.assertFalse(window.speech.paused)
                    self.assertEqual(window.speech.active_turn_id, turn)
                    self.assertEqual(player.current_path, path)
                    self.assertEqual(other.read_button.text(), 'Pause ' + label)
                    other.stop_read_button.click()
                    self.assertFalse(window.speech.active_turn_id)
                    self.assertEqual(desk.read_button.text(), 'Read passage')
                    self.assertEqual(writing.read_button.text(), 'Read page')
                    engine.client.chat_with_usage.assert_not_called()
                    writing.draft.clear()

    def test_listening_return_discloses_stop_keeps_the_note_and_never_autoplays(self):
        with self.window() as (window, engine, base, _player, _calls):
            window.open_listening_desk()
            desk = window.listening_dialog
            desk.music.player_factory = music_tests.FakePlayer
            path = music_tests.wav_file(base)
            with patch('listening_desk.QFileDialog.getOpenFileName', return_value=(str(path), '')):
                desk.choose_button.click()
            self.assertIsNone(desk.music.player)
            desk.title.setText('Only my supplied title')
            desk.note.setPlainText('Keep this unsent thought.')
            desk.play_button.click()
            self.assertTrue(desk.music.want_playing)
            self.assertEqual(desk.back_button.text(), 'Stop music and return')
            self.assertIn('Stop local music', desk.back_button.toolTip())
            desk.back_button.click()
            self.assertFalse(desk.music.want_playing)
            window.open_listening_desk()
            self.assertFalse(desk.music.want_playing)
            self.assertEqual(desk.music.path, path)
            self.assertEqual(desk.title.text(), 'Only my supplied title')
            self.assertEqual(desk.note.canonicalText(), 'Keep this unsent thought.')
            engine.client.chat_with_usage.assert_not_called()

    def test_source_labels_fit_both_existing_tabs_without_an_extra_panel(self):
        with self.window() as (window, _engine, _base, _player, _calls):
            window.open_reading_desk()
            desk = window.reading_dialog
            desk.resize(940, 660)
            for source in ('Read passage', 'Write page'):
                desk.set_reading(True, True, source=source)
                for tab in (0, 1):
                    desk.tabs.setCurrentIndex(tab)
                    QTest.qWait(30)
                    button = desk.read_button if tab == 0 else desk.writing.read_button
                    self.assertLessEqual(desk.width(), 940)
                    self.assertGreaterEqual(button.width(), button.fontMetrics().horizontalAdvance(button.text()) + 16)
                    self.assertTrue(desk.rect().contains(button.mapTo(desk, button.rect().bottomRight())))

    def test_existing_daily_flow_uses_one_engine_and_only_explicit_requests(self):
        with self.window() as (window, engine, base, player, calls):
            self.run_daily_flow(window, engine, base, player, calls)

    def run_daily_flow(self, window, engine, base, player, calls, capture=lambda *_: None):
        records = []
        window.resize(980, 640)
        window.current_config['language'] = engine.config['language'] = 'en'
        results = QSignalSpy(window.worker.finished)
        self.answer(engine, 'Hello. A quiet afternoon together sounds nice.')
        window.input_box.setPlainText('Hello, can we read something together?')
        window.send_button.click()
        self.finished(window, results, 0, window.dialogue.active_turn_id)
        window.input_box.setPlainText('Keep this ordinary draft / 保留草稿')
        image_path = base / 'synthetic-draft-image.jpg'
        pixels = QImage(2, 2, QImage.Format.Format_RGB32)
        pixels.fill(0xfff6efe8)
        self.assertTrue(pixels.save(str(image_path), 'JPEG'))
        image = prepare_image(str(image_path))
        window.image_composer.images = [image]
        window.open_reading_desk()
        desk, writing = window.reading_dialog, window.reading_dialog.writing
        source = 'A lamp waits by the window.\nThe other paragraph stays local.'
        document = base / 'A quiet window.txt'
        document.write_text(source, encoding='utf-8')
        with patch('reading_desk.QFileDialog.getOpenFileName', return_value=(str(document), '')):
            desk.open_button.click()
        reading_tests.ReadingDictationTests.select(self, desk, 'A lamp waits by the window.')
        identity = desk.dictation_identity()
        window.tts_enabled = True
        desk.read_button.click()
        self.wait(lambda: bool(player.current_path))
        turn, path = window.speech.active_turn_id, player.current_path
        desk.read_button.click()
        self.assertTrue(window.speech.paused)
        capture('01-read-paused', desk)
        writing.title.setText('A different shared page')
        writing.draft.setPlainText('Our own page begins somewhere else.')
        writing.add_button.click()
        approved = deepcopy(writing.parts)
        desk.tabs.setCurrentWidget(writing)
        self.assertEqual(writing.read_button.text(), 'Continue Read')
        self.assertIn('Read passage', writing.read_button.toolTip())
        capture('02-write-with-read-bookmark', desk)
        writing.read_button.click()
        self.assertEqual(window.speech.active_turn_id, turn)
        self.assertEqual(player.current_path, path)
        self.assertEqual(player.texts, ['A lamp waits by the window.'])
        self.assertEqual(writing.parts, approved)
        desk.tabs.setCurrentIndex(0)
        desk.read_button.click()
        self.capture(window, desk, 'Do not add this cancelled question.', finish=False)
        old, recipient = window.voice_input.generation, window.reading_dictation.recipient
        self.assertFalse(window.speech.active_turn_id)
        self.assertIn('Read question', window.listen_button.accessibleName())
        capture('03-question-capture', desk)
        capture('04-global-finish-destination', window)
        self.cancel_input(window)
        self.capture(window, desk, 'Why does the small light feel welcoming?')
        window.voice_input._complete(old, dict(ok=True, text='Late cancelled question'))
        window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Late cancelled question'))
        self.assertEqual(desk.question.canonicalText(), 'Why does the small light feel welcoming?')
        desk.question.insertPlainText('\nI mean the ordinary, small detail.')
        question = desk.question.canonicalText()
        self.assertEqual(desk.source.toPlainText(), source)
        self.assertEqual(desk.dictation_identity(), identity)
        self.assertEqual(engine.client.chat_with_usage.call_count, 1)
        window.tts_enabled = False
        self.answer(engine, 'The small lamp gives the waiting a place to rest.')
        desk.ask_button.click()
        self.finished(window, results, 1, desk.turn_id)
        sent = next(item['content'] for item in reversed(engine.client.chat_with_usage.call_args.args[0])
                    if item['role'] == 'user')
        self.assertTrue(sent.endswith('My question: ' + question))
        self.assertNotIn('The other paragraph stays local.', sent)
        records.append(dict(step='reading Ask', model_calls=engine.client.chat_with_usage.call_count))
        desk.tabs.setCurrentWidget(writing)
        self.answer(engine, 'At the edge of the page, another small light waits.', creative=True)
        writing.direction.setPlainText('Offer one quiet continuation.')
        writing.ask_button.click()
        self.finished(window, results, 2, writing.turn_id)
        self.assertEqual(writing.parts, approved)
        writing.adopt_button.click()
        self.assertEqual(writing.parts[0], approved[0])
        self.assertEqual(writing.parts[1]['author'], 'monika')
        self.assertFalse(writing.parts[1]['edited'])
        work = deepcopy(writing.parts)
        writing.keep_button.click()
        self.wait(lambda: window.return_threads_dialog is not None and not window.return_threads_dialog.pending)
        shelf = window.return_threads_dialog
        self.assertEqual(snapshot(engine.store)['items'], [])
        shelf.save_button.click()
        self.wait(lambda: not shelf.pending and bool(writing.source_thread))
        saved = deepcopy(writing.source_thread)
        self.assertEqual(saved['item']['work'], work)
        self.assertEqual(saved['item']['text'], format_work(work))
        self.assertEqual(len(snapshot(engine.store)['items']), 1)
        records.append(dict(step='explicit adoption and local Save', model_calls=engine.client.chat_with_usage.call_count,
                            saved_id=saved['item']['id']))
        capture('05-approved-shared-page', desk)
        capture('06-temporary-shelf', shelf)
        shelf.close()
        window.open_listening_desk()
        listening = window.listening_dialog
        listening.music.player_factory = music_tests.FakePlayer
        song = music_tests.wav_file(base, 'synthetic-local-song.wav')
        with patch('listening_desk.QFileDialog.getOpenFileName', return_value=(str(song), '')):
            listening.choose_button.click()
        self.assertIsNone(listening.music.player)
        listening.title.setText('A song by the window')
        listening.play_button.click()
        self.capture(window, listening, 'It reminds me of a lamp after the rain.')
        self.assertEqual(engine.client.chat_with_usage.call_count, 3)
        self.answer(engine, 'That little lamp seems to have followed us into this song.')
        listening.ask_button.click()
        self.finished(window, results, 3, listening.turn_id)
        self.assertEqual(engine.client.chat_with_usage.call_count, 4)
        self.assertTrue(listening.music.want_playing)
        self.assertEqual(listening.back_button.text(), 'Stop music and return')
        capture('07-song-before-return', listening)
        listening.back_button.click()
        self.assertFalse(listening.isVisible())
        self.assertFalse(listening.music.want_playing)
        self.assertEqual(window.input_box.toPlainText(), 'Keep this ordinary draft / 保留草稿')
        self.assertIs(window.image_composer.images[0], image)
        self.assertEqual(desk.source.toPlainText(), source)
        self.assertEqual(writing.parts, work)
        self.assertEqual(writing.source_thread, saved)
        self.assertEqual(len(snapshot(engine.store)['items']), 1)
        self.assertEqual(engine.client.chat_with_usage.call_count, 4)
        records.append(dict(step='returned chat', model_calls=4, music_intent=False,
                            saved_id=writing.source_thread['item']['id']))
        capture('08-returned-chat', window)
        window.open_listening_desk()
        self.assertFalse(listening.music.want_playing)
        self.assertEqual(listening.note.canonicalText(), 'It reminds me of a lamp after the rain.')
        self.assertFalse(window.voice_input.busy)
        self.assertEqual(engine.client.chat_with_usage.call_count, 4)
        listening.close()
        return records


if __name__ == '__main__':
    unittest.main()
