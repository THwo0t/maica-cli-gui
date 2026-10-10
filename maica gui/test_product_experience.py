"""First-run guidance and selected-text keepsakes without personal state."""
import datetime as dt
import os
from pathlib import Path
import sys
import tempfile
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from PySide6.QtGui import QImage
from PySide6.QtCore import QEvent, QSaveFile, Signal
from PySide6.QtWidgets import QApplication, QWidget
from product_setup import connection_hint
from pressed_page import MAX_PAGE_HEIGHT, PressedPage, PressedPageDialog, export_page, render_page
from voice_input import available_microphones

APP = QApplication.instance() or QApplication([])


class SetupTests(unittest.TestCase):
    @unittest.skipIf(sys.platform == 'win32', 'Bash launcher is for Linux/macOS')
    def test_linux_launcher_keeps_spaced_paths_and_arguments(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix='maica launcher ') as temporary:
            base = Path(temporary)
            interpreter = base / 'fake python'
            output = base / 'arguments'
            interpreter.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$MAICA_TEST_ARGUMENTS"\n', encoding='utf-8')
            interpreter.chmod(0o700)
            subprocess.run(['bash', str(root / 'run_gui.sh'), '--config', 'path with spaces', '--self-test'],
                           cwd=base, env={**os.environ, 'MAICA_PYTHON': str(interpreter),
                                          'MAICA_TEST_ARGUMENTS': str(output)}, check=True)
            self.assertEqual(output.read_text(encoding='utf-8').splitlines(),
                             ['-B', str(root / 'maica gui/gui_app.py'), '--config', 'path with spaces', '--self-test'])

    def test_device_choice_manual_name_and_apply_roundtrip(self):
        from config_defaults import DEFAULT_CONFIG
        from settings_dialog import SettingsDialog
        class Owner(QWidget):
            config_save_requested = Signal(dict)
        owner = Owner()
        owner.current_config = dict(DEFAULT_CONFIG)
        dialog = SettingsDialog(owner)
        dialog.render(DEFAULT_CONFIG)
        self.assertEqual(dialog._input_device(), '')
        dialog._render_audio_inputs(['Synthetic mic'], 'Synthetic mic', '')
        self.assertEqual(dialog._input_device(), 'Synthetic mic')
        dialog.audio_input_device.setEditText('Manual mic name')
        self.assertEqual(dialog._input_device(), 'Manual mic name')
        updates = []
        owner.config_save_requested.connect(updates.append)
        dialog.save()
        self.assertEqual(updates[-1]['audio_input_device'], 'Manual mic name')
        dialog._render_audio_inputs([], 'Saved mic', 'Test device unavailable')
        self.assertEqual(dialog._input_device(), 'Saved mic')
        self.assertEqual(dialog.audio_input_status.text(), 'Test device unavailable')
        dialog.close()
        owner.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_microphone_discovery_does_not_start_capture(self):
        capture = Mock()
        device = SimpleNamespace(query_devices=Mock(return_value=[
            {'name': 'Synthetic mic', 'max_input_channels': 1},
            {'name': 'Output', 'max_input_channels': 0}]), RawInputStream=capture)
        with patch.dict(sys.modules, {'sounddevice': device}):
            self.assertEqual(available_microphones(), (['Synthetic mic'], ''))
            capture.assert_not_called()

    def test_configuration_only_no_network_or_credentials_in_hint(self):
        self.assertIn('endpoint', connection_hint({}))
        self.assertIn('endpoint', connection_hint({'api_base': 'https://[broken'}))
        self.assertIn('model', connection_hint({'api_base': 'https://example.test'}))
        configured = {'api_base': 'https://example.test', 'model': 'test'}
        self.assertIn('key', connection_hint(configured))
        configured['api_key'] = 'synthetic-key'
        self.assertEqual(connection_hint(configured), '')
        for base in ('http://127.0.0.1:8000/v1', 'http://localhost:11434/v1', 'http://[::1]:8080/v1'):
            self.assertEqual(connection_hint({'api_base': base, 'model': 'local'}), '')


class KeepsakeTests(unittest.TestCase):
    def tearDown(self):
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_owner_deletion_and_closed_preview_stop_pending_refresh(self):
        import shiboken6
        owner = QWidget()
        dialog = PressedPageDialog('A synthetic selected line.', owner)
        dialog.show()
        APP.processEvents()
        dialog.note.setPlainText('An unsaved local note.')
        self.assertTrue(dialog.refresh_timer.isActive())
        dialog.close()
        self.assertFalse(dialog.refresh_timer.isActive())
        owner.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertFalse(shiboken6.isValid(owner))
        self.assertFalse(shiboken6.isValid(dialog))

    def test_preview_fits_viewport_and_reuses_page_on_resize(self):
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        text = ('A synthetic paragraph.\n安静的一页。\n' * 25).strip()
        dialog = PressedPageDialog(text, today=dt.date(2030, 9, 22))
        dialog.note.setPlainText('An editable margin.')
        dialog.refresh_timer.stop()
        dialog.refresh()
        image_key = dialog._preview_image.cacheKey()
        dialog.show()
        try:
            with patch.object(dialog, 'page', side_effect=AssertionError('Resize must not relayout the page')):
                for width, height in ((760, 560), (980, 640), (1280, 800), (1920, 1080), (760, 560)):
                    dialog.resize(width, height)
                    for _ in range(4):
                        APP.processEvents()
                    scroller = dialog.preview_scroller
                    preview = dialog.preview.pixmap()
                    self.assertEqual(dialog._preview_image.devicePixelRatio(), 2)
                    self.assertLessEqual(preview.deviceIndependentSize().width(), scroller.viewport().width())
                    self.assertEqual(scroller.horizontalScrollBar().maximum(), 0)
                    self.assertEqual(dialog._preview_image.cacheKey(), image_key)
                    self.assertEqual(dialog.excerpt.toPlainText(), text)
                    self.assertEqual(dialog.note.toPlainText(), 'An editable margin.')
            self.assertGreater(dialog.preview_scroller.verticalScrollBar().maximum(), 0)
        finally:
            dialog.close()
            APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_tall_layout_is_rejected_before_raster_allocation(self):
        text = 'line\n' + '\n' * 2200
        page = PressedPage(text)
        with patch('pressed_page.QImage') as image_factory:
            with self.assertRaisesRegex(ValueError, 'too tall'):
                render_page(page)
            image_factory.assert_not_called()
        self.assertIn(text, page.to_text())
        self.assertEqual(page.excerpt, text)
        normal = render_page(PressedPage('普通的小事。\n' * 60))
        self.assertLessEqual(normal.height(), MAX_PAGE_HEIGHT * 2)

    def test_tall_preview_keeps_text_export_and_can_recover(self):
        text = 'line\n' + '\n' * 2200
        dialog = PressedPageDialog('Initial synthetic passage.')
        dialog.excerpt.setPlainText(text)
        dialog.refresh_timer.stop()
        dialog.refresh()
        self.assertFalse(dialog.image_button.isEnabled())
        self.assertTrue(dialog.text_button.isEnabled())
        self.assertTrue(dialog.preview.pixmap().isNull())
        self.assertEqual(dialog.excerpt.toPlainText(), text)
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / 'synthetic.txt'
            with patch('pressed_page.QFileDialog.getSaveFileName', return_value=(str(target), '')):
                dialog.export('txt')
            self.assertEqual(target.read_bytes(), dialog.page().to_text().encode('utf-8'))
        dialog.excerpt.setPlainText('A shorter passage.\n今天也一起好好过。')
        dialog.refresh_timer.stop()
        dialog.refresh()
        self.assertTrue(dialog.image_button.isEnabled())
        self.assertTrue(dialog.text_button.isEnabled())
        self.assertFalse(dialog.preview.pixmap().isNull())
        dialog.excerpt.clear()
        dialog.refresh_timer.stop()
        dialog.refresh()
        self.assertFalse(dialog.image_button.isEnabled())
        self.assertFalse(dialog.text_button.isEnabled())
        self.assertTrue(dialog.preview.pixmap().isNull())
        dialog.close()
        APP.processEvents()

    def test_atomic_export_replaces_complete_utf8_and_png_only(self):
        page = PressedPage('Exact words.\n不生成引文。', 'Small things', 'My own note.', '2030-09-22')
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / '一页 with spaces.txt'
            target.write_bytes(b'old synthetic content')
            export_page(page, target, 'txt')
            self.assertEqual(target.read_bytes(), page.to_text().encode('utf-8'))
            image_path = Path(temporary) / '一页 with spaces.png'
            image_path.write_bytes(b'old synthetic image')
            export_page(page, image_path, 'png')
            image = QImage(str(image_path))
            self.assertFalse(image.isNull())
            self.assertEqual(image.width(), 1440)
            self.assertEqual(set(Path(temporary).iterdir()), {target, image_path})

    def test_failed_png_encoding_preserves_existing_file(self):
        class IncompleteImage:
            def save(self, output, format):
                output.write(b'incomplete synthetic PNG')
                return False
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / 'synthetic.png'
            original = b'original synthetic keepsake'
            target.write_bytes(original)
            with patch('pressed_page.render_page', return_value=IncompleteImage()):
                with self.assertRaisesRegex(OSError, 'PNG could not'):
                    export_page(PressedPage('Synthetic words.'), target, 'png')
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(list(Path(temporary).iterdir()), [target])

    def test_short_utf8_write_preserves_existing_file_without_direct_fallback(self):
        fallback = []
        class ShortWrite(QSaveFile):
            def setDirectWriteFallback(self, enabled):
                fallback.append(enabled)
                super().setDirectWriteFallback(enabled)
            def write(self, data):
                return super().write(data[:3])
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / 'synthetic.txt'
            original = b'original synthetic keepsake'
            target.write_bytes(original)
            with patch('pressed_page.QSaveFile', ShortWrite):
                with self.assertRaisesRegex(OSError, 'completely'):
                    export_page(PressedPage('Synthetic words.\n未截断。'), target, 'txt')
            self.assertEqual(fallback, [False])
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(list(Path(temporary).iterdir()), [target])

    def test_failed_commit_preserves_existing_file(self):
        class FailedCommit(QSaveFile):
            def commit(self):
                self.cancelWriting()
                return super().commit()
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / 'synthetic.txt'
            original = b'original synthetic keepsake'
            target.write_bytes(original)
            with patch('pressed_page.QSaveFile', FailedCommit):
                with self.assertRaisesRegex(OSError, 'committed'):
                    export_page(PressedPage('Synthetic words.'), target, 'txt')
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(list(Path(temporary).iterdir()), [target])

    def test_words_and_newlines_remain_exact_in_utf8(self):
        text = 'A quiet moment.\n你好，今天也一起好好过。\n<not markup>'
        page = PressedPage(text, 'Small things', 'A note in the margin.', '2030-09-22')
        self.assertIn(text, page.to_text())
        self.assertNotIn('Monika said', page.to_text())
        image = render_page(page)
        self.assertFalse(image.isNull())
        self.assertEqual(image.width(), 1440)

    def test_too_long_passage_is_rejected_not_silently_shortened(self):
        page = PressedPage('x' * 2401)
        with self.assertRaisesRegex(ValueError, 'not been trimmed'):
            page.to_text()
        self.assertEqual(len(page.excerpt), 2401)
        with self.assertRaises(ValueError):
            PressedPage(' ').checked()

    def test_long_chinese_card_grows_instead_of_clipping(self):
        short = render_page(PressedPage('A small line.'))
        long = render_page(PressedPage(('那些普通的小事，也值得被认真记住。\n' * 40).strip()))
        self.assertGreater(long.height(), short.height())

    def test_dialog_requires_explicit_export_and_preserves_edits(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dialog = PressedPageDialog('A selected line.', today=dt.date(2030, 9, 22))
            self.assertFalse(list(root.iterdir()))
            dialog.excerpt.setPlainText('Edited words.\n留在页边的小事。')
            dialog.note.setPlainText('My own thought.')
            dialog.refresh()
            text_path = root / 'page.txt'
            with patch('pressed_page.QFileDialog.getSaveFileName', return_value=(str(text_path), '')):
                dialog.export('txt')
            exported = text_path.read_text(encoding='utf-8')
            self.assertIn('Edited words.\n留在页边的小事。', exported)
            self.assertIn('2030-09-22', exported)
            image_path = root / 'page.png'
            with patch('pressed_page.QFileDialog.getSaveFileName', return_value=(str(image_path), '')):
                dialog.export('png')
            self.assertFalse(QImage(str(image_path)).isNull())
            with patch('pressed_page.QFileDialog.getSaveFileName', return_value=('', '')):
                dialog.export('txt')
            self.assertEqual(len(list(root.iterdir())), 2)
            dialog.close()
            APP.processEvents()


if __name__ == '__main__':
    unittest.main()
