"""Explicit table keepsakes: synthetic words, fake providers and temporary files."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtCore import QEvent
from PySide6.QtGui import QImage, QInputMethodEvent
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication
from image_attachments import ImageAttachment
from pressed_page import export_page
import test_reading_desk as reading_tests
import test_listening_desk as listening_tests
import test_table_desk as table_tests
import test_writing_revision as revision_tests

APP = QApplication.instance() or QApplication([])


class TableKeepsakeTests(unittest.TestCase):
    desk = table_tests.TableTests.desk
    window = reading_tests.ReadingWindowTests.window
    wait = revision_tests.RevisionWindowTests.wait

    def complete(self, desk, thought='A quiet thought.', reply='A small light stayed on.', turn='owned'):
        desk.thought.setPlainText(thought)
        desk.begin_discussion(turn)
        desk.accept_result(dict(ok=True, turn_id=turn, text=reply))

    def test_only_an_explicit_preview_uses_captured_not_edited_words(self):
        desk = self.desk()
        desk.show()
        pages = QSignalSpy(desk.page_requested)
        invitations = QSignalSpy(desk.discuss_requested)
        for action in (desk.keep, desk.place, desk.keep, desk.back, desk.keep):
            action()
        self.assertEqual(pages.count(), 0)
        self.assertEqual(invitations.count(), 0)
        self.assertFalse(desk.keep_button.isEnabled())
        thought, reply = 'The thought I actually sent.', 'Her validated words.\r\n😀 尾声'
        self.complete(desk, thought, reply)
        self.assertTrue(desk.keep_button.isEnabled())
        self.assertEqual(pages.count(), 0)
        desk.thought.setPlainText('An unsent edit, not a quotation.')
        desk.reply.setPlainText('Not the accepted snapshot.')
        desk.keep_button.click()
        self.assertEqual(pages.count(), 1)
        self.assertEqual(pages.at(0)[0], dict(excerpt=f'Your invitation:\n{thought}\n\nMonika:\n{reply}',
                                              title='A second cup', note='Chosen drink: Tea'))
        self.assertEqual(desk.thought.toPlainText(), 'An unsent edit, not a quotation.')
        self.assertEqual(invitations.count(), 0)

    def test_owned_finals_failures_and_new_moment_have_explicit_lifetime(self):
        desk = self.desk()
        desk.show()
        desk.place()
        desk.back()
        self.complete(desk)
        snapshot = desk.last_completed
        pages = QSignalSpy(desk.page_requested)
        for result in (dict(ok=False, cancelled=True), dict(ok=False, error='Synthetic failure'),
                       dict(ok=True, text=' \n ')):
            desk.begin_discussion('later')
            desk.accept_result(dict(ok=True, turn_id='wrong', text='Wrong result'))
            self.assertFalse(desk.keep_button.isEnabled())
            desk.keep()
            self.assertEqual(pages.count(), 0)
            desk.accept_result(dict(result, turn_id='later'))
            desk.accept_result(dict(ok=True, turn_id='later', text='Late duplicate'))
            self.assertEqual(desk.last_completed, snapshot)
        desk.close()
        desk.keep()
        self.assertEqual(pages.count(), 0)
        desk.show()
        desk.put_away()
        self.assertEqual(desk.exchanges, [])
        desk.keep_button.click()
        self.assertEqual(pages.count(), 1)
        desk.place()
        self.assertIsNone(desk.last_completed)
        self.assertFalse(desk.keep_button.isEnabled())
        desk.keep()
        desk.accept_result(dict(ok=True, turn_id='later', text='Old moment'))
        self.assertEqual(pages.count(), 1)

    def test_composition_capture_and_pending_recognition_cannot_export_a_draft(self):
        desk = self.desk()
        desk.show()
        desk.place()
        desk.back()
        self.complete(desk)
        pages = QSignalSpy(desk.page_requested)
        for phase in ('connecting', 'listening', 'finalizing', 'pending'):
            desk.set_dictation_phase(phase)
            self.assertFalse(desk.keep_button.isEnabled())
            desk.keep()
        desk.set_dictation_phase('')
        QApplication.sendEvent(desk.thought, QInputMethodEvent('组合', []))
        desk.keep()
        self.assertEqual(pages.count(), 0)
        QApplication.sendEvent(desk.thought, QInputMethodEvent('', []))
        desk.keep()
        self.assertEqual(pages.count(), 1)

    def test_frozen_gui_previews_cancel_and_explicit_unicode_exports_are_local(self):
        with self.window() as window, tempfile.TemporaryDirectory(prefix='maica-cup-page-') as tmp:
            window.open_table_desk()
            desk = window.table_dialog
            desk.place()
            desk.back()
            thought, reply = '😀 A thought\n原文', '😀 A\u00a0light\r\nwaits\u2028[window]\u2029end'
            self.complete(desk, thought, reply)
            window.input_box.setPlainText('Keep my main draft.')
            marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
            window.image_composer.images = [marker]
            window._request_turn = Mock()
            window.stop_tts = Mock()
            window.cancel_voice_input = Mock()
            window.open_listening_desk()
            music = window.listening_dialog.music
            music.player_factory = listening_tests.FakePlayer
            music.select(listening_tests.wav_file(tmp))
            music.toggle()
            player = music.player
            before_files = set(Path(tmp).iterdir())
            desk.keep_button.click()
            first = window._pressed_pages[-1]
            expected = f'Your invitation:\n{thought}\n\nMonika:\n{reply}'
            self.assertEqual(first.page().excerpt, expected)
            self.assertEqual(first.page().title, 'A second cup')
            self.assertEqual(first.page().note, 'Chosen drink: Tea')
            self.assertEqual(set(Path(tmp).iterdir()), before_files)
            with patch('pressed_page.QFileDialog.getSaveFileName', return_value=('', '')):
                first.text_button.click()
            self.assertEqual(set(Path(tmp).iterdir()), before_files)
            self.complete(desk, 'A later invitation.', 'A later final.', turn='next')
            desk.keep_button.click()
            second = window._pressed_pages[-1]
            self.assertIsNot(second, first)
            self.assertEqual(first.page().excerpt, expected)
            self.assertNotEqual(second.page().excerpt, expected)
            target = Path(tmp) / 'chosen-page.txt'
            with patch('pressed_page.QFileDialog.getSaveFileName', return_value=(str(target), '')):
                first.text_button.click()
            self.assertEqual(target.read_bytes(), first.page().to_text().encode('utf-8'))
            image = Path(tmp) / 'chosen-page.png'
            export_page(first.page(), image, 'png')
            self.assertFalse(QImage(str(image)).isNull())
            self.assertEqual(window.input_box.toPlainText(), 'Keep my main draft.')
            self.assertIs(window.image_composer.images[0], marker)
            window._request_turn.assert_not_called()
            window.stop_tts.assert_not_called()
            window.cancel_voice_input.assert_not_called()
            self.assertTrue(music.want_playing)
            self.assertIs(music.player, player)
            self.assertEqual(player.play_count, 1)
            first.close()
            second.close()
            APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.assertEqual(window._pressed_pages, [])

    def test_oversized_complete_reply_remains_editable_without_silent_trimming(self):
        with self.window() as window:
            window.open_table_desk()
            desk = window.table_dialog
            desk.place()
            desk.back()
            text = '尾' * 2500
            self.complete(desk, '', text)
            desk.keep_button.click()
            page = window._pressed_pages[-1]
            self.assertEqual(page.excerpt.canonicalText(), 'Monika:\n' + text)
            self.assertFalse(page.image_button.isEnabled())
            self.assertFalse(page.text_button.isEnabled())
            self.assertIn('not been trimmed', page.status.text())
            page.excerpt.setPlainText('A deliberate edited excerpt.\r\n保留')
            page.refresh()
            self.assertTrue(page.text_button.isEnabled())
            self.assertEqual(desk.last_completed, ('Tea', '', text))
            page.close()
            APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_two_bilingual_engine_exchanges_need_no_extra_calls_or_factual_state(self):
        with tempfile.TemporaryDirectory(prefix='maica-cup-keepsake-engine-') as tmp:
            with revision_tests.RevisionWindowTests.window(self, Path(tmp) / 'test.db') as (window, engine):
                window.open_table_desk()
                desk = window.table_dialog
                affection = engine.store.affection()
                for index, language, thought, reply in ((0, 'en', 'A small pause.', 'A warm cup waits.'),
                                                        (1, 'zh', '歇一小会儿。', '留一杯温热的茶。')):
                    if desk.phase == 'together':
                        desk.put_away()
                    desk.place()
                    desk.back()
                    window.current_config['language'] = engine.config['language'] = language
                    desk.thought.setPlainText(thought)
                    engine.client.chat_with_usage.return_value = dict(content=reply, complete=True, usage={})
                    desk.ask_button.click()
                    self.wait(lambda: not desk.turn_id and desk.reply.toPlainText() == reply)
                    self.assertEqual(engine.client.chat_with_usage.call_count, index + 1)
                    desk.keep_button.click()
                    page = window._pressed_pages[-1]
                    self.assertEqual(page.page().excerpt, f'Your invitation:\n{thought}\n\nMonika:\n{reply}')
                    self.assertEqual(engine.client.chat_with_usage.call_count, index + 1)
                    page.close()
                    APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                self.assertEqual(engine.store.affection(), affection)
                self.assertEqual(engine.store.all_memories(), [])
                self.assertEqual(engine.store.recent_messages(), [])
                self.assertEqual(engine.store.get_profile_value('total_chat_turns'), '0')
                self.assertEqual(engine.store.conn.execute(
                    'SELECT COUNT(*) FROM messages WHERE purpose="creative"').fetchone()[0], 4)


if __name__ == '__main__':
    unittest.main()
