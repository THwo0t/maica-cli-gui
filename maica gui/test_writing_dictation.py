"""Voice-assisted authorship using temporary state, real workers and fake STT."""
from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel
from image_attachments import ImageAttachment
import test_table_dictation as table_tests
import test_writing_revision as revision_tests


class WritingDictationTests(unittest.TestCase):
    wait = revision_tests.RevisionWindowTests.wait

    @contextmanager
    def window(self):
        with tempfile.TemporaryDirectory(prefix='maica-writing-voice-') as tmp:
            with revision_tests.RevisionWindowTests.window(self, Path(tmp) / 'test.db') as resources:
                yield resources

    def prepare(self, window, text='A spoken fragment.', *, fail=False):
        provider = table_tests.SyntheticSTT(text, fail=fail)
        window.voice_input.provider_factory = Mock(return_value=provider)
        window.open_reading_desk()
        desk = window.reading_dialog.writing
        desk.confirmed_discard = Mock(return_value=True)
        window.reading_dialog.tabs.setCurrentWidget(desk)
        return desk, provider

    def start(self, window, desk, provider):
        desk.dictate_button.click()
        self.wait(provider.entered.is_set)
        self.wait(lambda: window.voice_input.phase == 'listening')
        return window.voice_input.generation

    def finish(self, window, desk):
        desk.dictate_button.click()
        self.wait(lambda: not window.voice_input.busy)

    def test_spoken_words_wait_for_explicit_authorship_and_do_not_touch_other_drafts(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window, '  Unapplied words / 待审文字  ')
            window.input_box.setPlainText('Keep main draft.')
            marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
            window.image_composer.images = [marker]
            window.open_table_desk()
            window.table_dialog.thought.setPlainText('Keep table thought.')
            for sheet in (desk, window.table_dialog):
                self.assertTrue(any('STT (possibly cloud)' in label.text()
                                    for label in sheet.findChildren(QLabel)))
            self.assertIs(desk.dictate_button.menu(), desk.dictation_menu)
            self.assertFalse(window.voice_input.busy)
            window.voice_input.provider_factory.assert_not_called()
            self.start(window, desk, provider)
            self.assertTrue(desk.draft.isReadOnly())
            self.assertFalse(desk.add_button.isEnabled())
            self.assertFalse(desk.ask_button.isEnabled())
            desk.ask()
            window.discuss_writing()
            self.finish(window, desk)
            self.assertEqual(desk.draft.canonicalText(), provider.text)
            self.assertEqual(desk.parts, [])
            self.assertEqual(desk.proposal.canonicalText(), '')
            engine.client.chat_with_usage.assert_not_called()
            desk.add_button.click()
            self.assertEqual(desk.parts, [dict(author='you', text=provider.text, edited=False)])
            self.assertEqual(window.input_box.toPlainText(), 'Keep main draft.')
            self.assertIs(window.image_composer.images[0], marker)
            self.assertEqual(window.table_dialog.thought.toPlainText(), 'Keep table thought.')
            self.assertEqual(window.voice_input.provider_factory.call_count, 1)
            self.assertFalse(window.voice_conversation)

    def test_canonical_source_and_one_step_undo_preserve_existing_words(self):
        with self.window() as (window, _engine):
            text = 'A\u00a0line\r\nnext\u2028still\u2029end'
            desk, provider = self.prepare(window, text)
            original = 'Keep\u00a0this\r\nsource'
            desk.draft.setPlainText(original)
            self.start(window, desk, provider)
            self.finish(window, desk)
            self.assertEqual(desk.draft.canonicalText(), original + '\n' + text)
            desk.draft.undo()
            self.assertEqual(desk.draft.canonicalText(), original)
            desk.draft.redo()
            self.assertEqual(desk.draft.canonicalText(), original + '\n' + text)

    def test_complete_oversized_recognition_remains_editable_and_unadopted(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window, '大' * 2500)
            self.start(window, desk, provider)
            self.finish(window, desk)
            self.assertEqual(desk.draft.canonicalText(), provider.text)
            desk.add_button.click()
            self.assertEqual(desk.parts, [])
            self.assertIn('Nothing was trimmed', desk.status.text())
            self.assertFalse(desk.draft.isReadOnly())
            engine.client.chat_with_usage.assert_not_called()

    def test_pending_ime_dictation_revises_only_selected_monika_fragment_with_canonical_undo(self):
        with self.window() as (window, engine):
            original = '😀 A\u00a0player\r\nwaits\u2028[window]\u2029Last line\r\n'
            spoken = '𐐀 Another\u00a0thought\r\nnext\u2028still\u2029end'
            desk, provider = self.prepare(window, spoken)
            window.input_box.setPlainText('Keep main draft.')
            window.open_table_desk()
            table = window.table_dialog
            table.thought.setPlainText('Keep table thought.')
            desk.parts = [dict(author='you', text='Before.', edited=False),
                          dict(author='monika', text=original, edited=False),
                          dict(author='you', text='After.', edited=False)]
            desk.refresh()
            desk.select_fragment(desk.fragments.item(1))
            before = deepcopy(desk.parts)
            cursor = desk.draft.textCursor()
            cursor.setPosition(0)
            cursor.setPosition(2, QTextCursor.MoveMode.KeepAnchor)
            desk.draft.setTextCursor(cursor)
            selection = (cursor.anchor(), cursor.position(), cursor.selectedText())
            identity = desk.dictation_identity()
            self.start(window, desk, provider)
            # Compose the direction while retaining the draft's non-BMP selection.
            # Qt preedit normally replaces a selection in its own target editor.
            QApplication.sendEvent(desk.direction, QInputMethodEvent('组合', []))
            self.assertTrue(desk.composing())
            self.finish(window, desk)
            self.assertEqual(desk.dictation_phase, 'pending')
            self.assertEqual(desk.draft.canonicalText(), original)
            cursor = desk.draft.textCursor()
            self.assertEqual((cursor.anchor(), cursor.position(), cursor.selectedText()), selection)
            self.assertEqual(desk.dictation_identity(), identity)
            self.assertEqual(desk.parts, before)
            desk.dictate_button.click()
            self.assertEqual(desk.dictation_phase, 'pending')
            QApplication.sendEvent(desk.direction, QInputMethodEvent('', []))
            self.assertFalse(desk.composing())
            desk.dictate_button.click()
            self.assertEqual(desk.draft.canonicalText(), original + spoken)
            self.assertEqual(desk.parts, before)
            self.assertEqual(desk.dictation_identity(), identity)
            desk.draft.undo()
            self.assertEqual(desk.draft.canonicalText(), original)
            desk.draft.redo()
            self.assertEqual(desk.draft.canonicalText(), original + spoken)
            self.assertEqual(desk.parts, before)
            self.assertEqual(desk.add_button.text(), 'Apply revision')
            desk.add_button.click()
            expected = deepcopy(before)
            expected[1] = dict(author='monika', text=original + spoken, edited=True)
            self.assertEqual(desk.parts, expected)
            self.assertEqual(window.input_box.toPlainText(), 'Keep main draft.')
            self.assertEqual(table.thought.toPlainText(), 'Keep table thought.')
            engine.client.chat_with_usage.assert_not_called()

    def test_ime_and_changed_draft_wait_for_insert_or_explicit_discard(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window)
            for editor in (desk.draft, window.input_box):
                QApplication.sendEvent(editor, QInputMethodEvent('组合', []))
                desk.dictate_button.click()
                window.voice_input.provider_factory.assert_not_called()
                QApplication.sendEvent(editor, QInputMethodEvent('', []))
            self.start(window, desk, provider)
            desk.draft.setPlainText('Changed target draft.')
            self.finish(window, desk)
            self.assertEqual(desk.draft.canonicalText(), 'Changed target draft.')
            self.assertEqual(desk.dictation_phase, 'pending')
            self.assertTrue(desk.dirty())
            desk.ask()
            desk.add_fragment()
            desk.keep()
            self.assertEqual(desk.parts, [])
            engine.client.chat_with_usage.assert_not_called()
            desk.discard_dictation_action.trigger()
            self.assertEqual(desk.dictation_phase, '')
            self.assertEqual(desk.draft.canonicalText(), 'Changed target draft.')
            provider = table_tests.SyntheticSTT('A second phrase.')
            window.voice_input.provider_factory.return_value = provider
            self.start(window, desk, provider)
            desk.draft.setPlainText('Keep this edit.')
            self.finish(window, desk)
            desk.dictate_button.click()
            self.assertEqual(desk.draft.canonicalText(), 'Keep this edit.\nA second phrase.')
            self.assertEqual(desk.parts, [])

    def test_close_escape_tab_reset_restore_apply_and_shutdown_reject_late_delivery(self):
        for action in ('close', 'escape', 'tab', 'reset', 'restore', 'apply', 'shutdown'):
            with self.subTest(action=action), self.window() as (window, engine):
                desk, provider = self.prepare(window)
                old = self.start(window, desk, provider)
                recipient = window.writing_dictation.recipient
                if action == 'close':
                    window.reading_dialog.close()
                elif action == 'escape':
                    QTest.keyClick(window.reading_dialog, Qt.Key.Key_Escape)
                elif action == 'tab':
                    window.reading_dialog.tabs.setCurrentIndex(0)
                elif action == 'reset':
                    desk.reset()
                elif action == 'restore':
                    desk.restore(dict(work=[], title='A different page', note=''))
                elif action == 'apply':
                    window.voice_input.configure(dict(language='zh'))
                else:
                    window.close()
                self.assertFalse(window.voice_input.busy)
                window.voice_input._complete(old, dict(ok=True, text='Late words'))
                window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Late routed words'))
                self.assertEqual(desk.draft.canonicalText(), '')
                self.assertEqual(desk.parts, [])
                engine.client.chat_with_usage.assert_not_called()

    def test_page_target_change_retires_capture_and_cannot_apply_to_another_fragment(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window)
            desk.parts = deepcopy(revision_tests.ORIGINAL)
            desk.refresh()
            desk.select_fragment(desk.fragments.item(1))
            original = desk.draft.canonicalText()
            old = self.start(window, desk, provider)
            recipient = window.writing_dictation.recipient
            desk.add_fragment()
            desk.remove_fragment()
            desk.adopt()
            self.assertEqual(desk.parts, revision_tests.ORIGINAL)
            desk.work_generation += 1  # A changed page from another controlled action invalidates ownership.
            desk.update_controls()
            self.assertFalse(window.voice_input.busy)
            window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Wrong target'))
            self.assertEqual(desk.draft.canonicalText(), original)
            engine.client.chat_with_usage.assert_not_called()

    def test_recipient_generation_and_busy_other_activity_are_not_stolen(self):
        with self.window() as (window, _engine):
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
            provider = table_tests.SyntheticSTT('Only this fragment.')
            window.voice_input.provider_factory.return_value = provider
            self.start(window, desk, provider)
            window.voice_input._complete(old, dict(ok=True, text='Old table words'))
            window.voice_input.routed_finished.emit(recipient, old, dict(ok=True, text='Old table words'))
            self.finish(window, desk)
            self.assertEqual(desk.draft.canonicalText(), 'Only this fragment.')
            self.assertEqual(table.thought.toPlainText(), '')
            self.assertEqual(window.input_box.toPlainText(), '')

    def test_provider_failure_and_cancel_leave_typed_fragment_without_auto_restart(self):
        with self.window() as (window, engine):
            desk, provider = self.prepare(window, fail=True)
            desk.draft.setPlainText('Keep these typed words.')
            self.start(window, desk, provider)
            self.finish(window, desk)
            self.assertEqual(desk.draft.canonicalText(), 'Keep these typed words.')
            self.assertIn('No dictated fragment', desk.status.text())
            provider = table_tests.SyntheticSTT()
            window.voice_input.provider_factory.return_value = provider
            self.start(window, desk, provider)
            window.cancel_voice_input()
            self.assertFalse(window.voice_input.busy)
            self.assertEqual(desk.draft.canonicalText(), 'Keep these typed words.')
            self.assertEqual(window.voice_input.provider_factory.call_count, 2)
            engine.client.chat_with_usage.assert_not_called()

    def test_two_bilingual_voice_fragments_and_explicit_model_adoption_keep_provenance(self):
        with self.window() as (window, engine):
            affection = engine.store.affection()
            for index, language, fragment, reply in (
                (0, 'en', "The character wrote, 'I love you.'\r\nA light stayed on.", 'The window kept a small square of morning.'),
                (1, 'zh', '角色写着：我爱你。\r\n窗边留着一盏灯。', '窗台为清晨留了一小方光。')):
                desk, provider = self.prepare(window, fragment)
                desk.reset()
                window.current_config['language'] = engine.config['language'] = language
                window.voice_input.configure(dict(language=language))
                self.start(window, desk, provider)
                self.finish(window, desk)
                self.assertEqual(desk.parts, [])
                self.assertEqual(engine.client.chat_with_usage.call_count, index)
                desk.add_button.click()
                before = deepcopy(desk.parts)
                engine.client.chat_with_usage.return_value = dict(content=reply, complete=True, usage={})
                desk.ask_button.click()
                self.wait(lambda: not desk.turn_id and desk.original_proposal == reply)
                self.assertEqual(desk.parts, before)
                sent = engine.client.chat_with_usage.call_args.args[0]
                payload = json.loads(sent[1]['content'].split('\n', 1)[1])
                self.assertIn(fragment, payload['approved_work'])
                desk.adopt_button.click()
                self.assertEqual(desk.parts, [dict(author='you', text=fragment, edited=False),
                                             dict(author='monika', text=reply, edited=False)])
            self.assertEqual(engine.client.chat_with_usage.call_count, 2)
            self.assertEqual(engine.store.affection(), affection)
            self.assertEqual(engine.store.all_memories(), [])
            self.assertEqual(engine.store.recent_messages(), [])
            self.assertEqual(engine.store.get_profile_value('total_chat_turns'), '0')
            self.assertEqual(engine.store.conn.execute('SELECT COUNT(*) FROM messages WHERE purpose="creative"').fetchone()[0], 4)


if __name__ == '__main__':
    unittest.main()
