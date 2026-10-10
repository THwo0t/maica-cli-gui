"""A full shelf must not block replacement preview; temporary databases only."""
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from PySide6.QtCore import QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog
from data_portability import export_user_data, preview_user_data
from engine_worker import GuiEngineWorker
from import_preview_dialog import ImportPreviewDialog
from return_threads import snapshot, change_thread
from return_threads_dialog import ReturnThreadsDialog
from store import Store
from image_attachments import ImageAttachment
from creative_writing import format_work
import test_return_threads as thread_tests

APP = QApplication.instance() or QApplication([])


class ImportCapacityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='maica-import-capacity-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.store = Store(self.base / 'target.db')
        self.source = Store(self.base / 'source.db')
        self.addCleanup(self.store.close)
        self.addCleanup(self.source.close)
        for index in range(50):
            self.save(self.store, f'Local {index}')
        self.save(self.source, 'Incoming')
        self.store.add_memory('Local synthetic memory')
        self.source.add_memory('Incoming synthetic memory')
        self.package = self.base / 'incoming.zip'
        export_user_data(self.source, self.package)
        self.worker = GuiEngineWorker(app_dir=self.base)
        self.worker.engine = SimpleNamespace(store=self.store, config={'database_reset_password': 'test-only reset'})
        self.worker._data_snapshot = Mock(return_value={})
        self.results = []
        self.worker.data_ready.connect(self.results.append)
        self.addCleanup(lambda: setattr(self.worker, 'engine', None))

    def save(self, store, title):
        return change_thread(store, 'save', dict(title=title, text='Exact words: ' + title, note=''), snapshot(store)['state'])

    def database(self):
        return {table: [tuple(row) for row in self.store.conn.execute(f'SELECT * FROM {table} ORDER BY 1')]
                for table in ('profile', 'memories', 'facts', 'events', 'runtime_state', 'messages', 'import_records')}

    def preview(self):
        self.worker.preview_import(str(self.package))
        self.assertTrue(self.results[-1]['ok'], self.results[-1])
        return self.results[-1]['import_preview']

    def options(self, preview, **kwargs):
        return dict(fingerprint=preview['fingerprint'], replace=True, replacement_confirmed=True,
                    password='test-only reset', **kwargs)

    def test_worker_preview_opens_ui_with_merge_disabled_and_replace_available(self):
        before = self.database()
        preview = self.preview()
        self.assertFalse(preview['modes']['merge']['ok'])
        self.assertTrue(preview['modes']['replace']['ok'])
        dialog = ImportPreviewDialog(preview)
        try:
            dialog.show()
            APP.processEvents()
            self.assertFalse(dialog.ok.isEnabled())
            self.assertIn('50 threads', dialog.mode_status.text())
            self.worker.import_user_data(str(self.package), dict(fingerprint=preview['fingerprint'], replace=False))
            self.assertFalse(self.results[-1]['ok'])
            dialog.mode.setCurrentIndex(1)
            self.assertFalse(dialog.ok.isEnabled())
            dialog.confirm_replace.setChecked(True)
            dialog.password.setText('test-only reset')
            self.assertTrue(dialog.ok.isEnabled())
            self.assertIn('replace_preview', dialog.report.toPlainText())
            dialog.reject()
            self.assertEqual(self.database(), before)
        finally:
            dialog.deleteLater()
            APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_wrong_password_confirmation_and_backup_failure_leave_original_data(self):
        preview = self.preview()
        before = self.database()
        for changes in ({'password': 'wrong'}, {'replacement_confirmed': False}):
            options = self.options(preview)
            options.update(changes)
            self.worker.import_user_data(str(self.package), options)
            self.assertFalse(self.results[-1]['ok'], self.results[-1])
            self.assertEqual(self.database(), before)
        with patch.object(self.store, 'backup_database', return_value=None):
            self.worker.import_user_data(str(self.package), self.options(preview))
        self.assertFalse(self.results[-1]['ok'])
        self.assertEqual(self.database(), before)

    def test_changed_file_or_database_requires_fresh_preview(self):
        preview = self.preview()
        before = self.database()
        with patch('engine_worker.import_user_data', side_effect=ValueError('Package changed after preview')):
            self.worker.import_user_data(str(self.package), self.options(preview))
        self.assertFalse(self.results[-1]['ok'])
        self.assertEqual(self.database(), before)
        raw = self.package.read_bytes()
        self.package.write_bytes(raw + b'changed')
        self.worker.import_user_data(str(self.package), self.options(preview))
        self.assertFalse(self.results[-1]['ok'])
        self.assertEqual(self.database(), before)
        self.package.write_bytes(raw)
        self.store.add_fact('A synthetic edit after preview')
        changed = self.database()
        self.worker.import_user_data(str(self.package), self.options(preview))
        self.assertFalse(self.results[-1]['ok'])
        self.assertEqual(self.database(), changed)

    def test_replacement_backup_and_shelf_reload_preserve_unsaved_note(self):
        shelf = ReturnThreadsDialog()
        self.worker.threads_ready.connect(shelf.accept_storage)
        shelf.storage_requested.connect(self.worker.thread_action)
        try:
            shelf.request_storage('load')
            old_id = shelf.items[0]['id']
            shelf.load_item(old_id)
            shelf.note.setPlainText('An unsaved note survives replacement.')
            preview = self.preview()
            self.worker.import_user_data(str(self.package), self.options(preview))
            result = self.results[-1]
            self.assertTrue(result['ok'], result)
            with sqlite3.connect(result['import_result']['backup']) as backup:
                self.assertEqual(backup.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertIn('Local synthetic memory', [row[0] for row in backup.execute('SELECT text FROM memories')])
            shelf.request_storage('load')
            self.assertEqual(len(shelf.items), 1)
            self.assertEqual(shelf.selected_id, '')
            self.assertEqual(shelf.note.toPlainText(), 'An unsaved note survives replacement.')
            self.assertNotIn(old_id, [item['id'] for item in shelf.items])
            self.assertTrue(shelf.dirty())
            shelf.request_storage('save')
            self.assertTrue(shelf.selected_id)
            self.assertNotEqual(shelf.selected_id, old_id)
            self.assertEqual(len(snapshot(self.store)['items']), 2)
        finally:
            shelf.deleteLater()
            APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_default_preview_still_rejects_overflow_and_invalid_data(self):
        with self.assertRaisesRegex(ValueError, '50 threads'):
            preview_user_data(self.package, self.store)
        self.package.write_bytes(b'Not a ZIP')
        with self.assertRaises(Exception):
            preview_user_data(self.package, self.store, all_modes=True)


class ImportWindowTests(unittest.TestCase):
    def test_full_worker_dialog_replace_reload_preserves_main_composer_and_unsaved_note(self):
        with thread_tests.ThreadWindowTests.window(self) as window:
            store = window.worker.engine.store
            window.worker.engine.config['database_reset_password'] = 'test-only reset'
            window.worker._data_snapshot = Mock(return_value={})
            for index in range(50):
                change_thread(store, 'save', dict(title=f'Local {index}', text=f'Original {index}', note=''), snapshot(store)['state'])
            shelf = window.return_threads_dialog
            shelf.request_storage('load')
            self.wait(lambda: not shelf.pending)
            shelf.load_item(shelf.items[0]['id'])
            old_id = shelf.selected_id
            shelf.note.setPlainText('Unsaved local note.')
            window.input_box.setPlainText('Main composer stays intact.')
            marker = ImageAttachment(b'\xff\xd8\xff\xff\xd9', 1, 1)
            window.image_composer.images = [marker]
            source = Store(store.path.parent / 'incoming.db')
            work = [dict(author='monika', text='A\u00a0player\r\nwaits\u2028[window]\u2029Last line', edited=False)]
            try:
                change_thread(source, 'save', dict(title='Incoming', text=format_work(work), note='',
                                                  purpose='creative', work=work), snapshot(source)['state'])
                package = store.path.parent / 'incoming.zip'
                export_user_data(source, package)
            finally:
                source.close()
            seen = []
            def cancel(dialog):
                seen.append(dialog.preview)
                self.assertFalse(dialog.ok.isEnabled())
                return QDialog.DialogCode.Rejected
            with patch('gui_app.ImportPreviewDialog.exec', cancel):
                window.user_data_preview_requested.emit(str(package))
                self.wait(lambda: bool(seen))
            self.assertEqual(len(snapshot(store)['items']), 50)
            def accept(dialog):
                self.assertFalse(dialog.ok.isEnabled())
                dialog.mode.setCurrentIndex(1)
                dialog.confirm_replace.setChecked(True)
                dialog.password.setText('test-only reset')
                self.assertTrue(dialog.ok.isEnabled())
                return QDialog.DialogCode.Accepted
            from PySide6.QtWidgets import QMessageBox
            with (patch('gui_app.ImportPreviewDialog.exec', accept),
                  patch('gui_app.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes)):
                window.user_data_preview_requested.emit(str(package))
                self.wait(lambda: len(snapshot(store)['items']) == 1 and not shelf.pending and len(shelf.items) == 1)
            self.assertEqual(shelf.selected_id, '')
            self.assertNotIn(old_id, [item['id'] for item in shelf.items])
            self.assertEqual(shelf.note.toPlainText(), 'Unsaved local note.')
            self.assertEqual(window.input_box.toPlainText(), 'Main composer stays intact.')
            self.assertIs(window.image_composer.images[0], marker)
            self.assertEqual(shelf.items[0]['work'], work)
            self.assertEqual(shelf.items[0]['text'], format_work(work))
            window.image_composer.images = []

    def wait(self, predicate):
        deadline = time.monotonic() + 8
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(20)
        self.assertTrue(predicate())


if __name__ == '__main__':
    unittest.main()
