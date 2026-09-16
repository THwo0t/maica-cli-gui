# -*- coding: utf-8 -*-
"""Synthetic migration, transaction and portable-data regression tests."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
import data_portability as data
from database_runtime import FutureSchemaError, MigrationRequired
from store import Store, SCHEMA_VERSION


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='maica-integrity-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.store('source')
        self.target = self.store('target')
        self.package = self.base / 'data.zip'

    def store(self, name):
        store = Store(self.base / (name + '.db'))
        self.addCleanup(store.close)
        return store

    def snapshot(self, store):
        return {table: [tuple(row) for row in store.conn.execute(f'SELECT * FROM {table} ORDER BY 1')]
                for table in (*data.EXPORT_TABLES, 'messages', 'runtime_state', 'import_records', 'maintenance_state')}

    def export_fixture(self):
        memory = self.source.add_memory('Synthetic travel plan', language='en')
        fact = self.source.add_fact('Synthetic hobby', language='en')
        summary = self.source.add_summary('Synthetic summary', source_end_id=99999, language='en')
        for kind, identifier, text in (('memory', memory, 'Synthetic travel plan'),
                                      ('fact', fact, 'Synthetic hobby'), ('summary', summary, 'Synthetic summary')):
            self.source.set_translation(kind, identifier, text, 'zh', '测试译文')
        self.source.set_profile_value('player_name', 'Imported tester')
        data.export_user_data(self.source, self.package)

    def test_nested_transaction_failure_rolls_back_all_side_effects(self):
        before = self.snapshot(self.target)
        with self.assertRaisesRegex(RuntimeError, 'injected'):
            with self.target.transaction():
                self.target.add_memory('Must not survive')
                self.target.set_affection(250)
                raise RuntimeError('injected')
        self.assertFalse(self.target.conn.in_transaction)
        self.assertEqual(self.snapshot(self.target), before)
        self.target.set_profile_value('location', 'Synthetic city')
        self.assertEqual(self.target.all_memories(), [])

    def test_savepoint_failure_can_be_caught_without_losing_outer_work(self):
        with self.target.transaction():
            self.target.set_profile_value('location', 'Kept')
            try:
                with self.target.transaction():
                    self.target.add_memory('Rolled back')
                    raise ValueError('inner')
            except ValueError:
                pass
            self.target.set_profile_value('player_name', 'Also kept')
        self.assertEqual(self.target.all_memories(), [])
        self.assertEqual(self.target.get_profile_value('location'), 'Kept')

    def test_connections_are_per_thread_and_writes_are_serialized(self):
        barrier = threading.Barrier(4)
        def increment(_):
            connection_id = id(self.target.conn)
            barrier.wait(timeout=10)
            for _ in range(10):
                self.target.increment_chat_turns()
            return connection_id
        with ThreadPoolExecutor(max_workers=4) as pool:
            identities = list(pool.map(increment, range(4)))
        self.assertEqual(len(set(identities)), 4)
        self.assertNotIn(id(self.target.conn), identities)
        self.assertEqual(self.target.int_profile_value('total_chat_turns'), 40)

    def legacy_database(self):
        legacy = self.store('legacy')
        legacy.add_memory('Unmodified old memory')
        path = legacy.path
        legacy.close()
        with closing(sqlite3.connect(path)) as conn:
            triggers = conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall()
            for (name,) in triggers:
                conn.execute(f'DROP TRIGGER {name}')
            for table in ('runtime_state', 'import_records', 'maintenance_state'):
                conn.execute(f'DROP TABLE {table}')
            conn.execute('DELETE FROM schema_migrations WHERE version=5')
            conn.execute('PRAGMA user_version=4')
            conn.commit()
        return path

    def test_migration_needs_consent_and_readonly_inspection_does_not_upgrade(self):
        path = self.legacy_database()
        before = path.read_bytes()
        with self.assertRaises(MigrationRequired):
            Store(path)
        with closing(Store(path, readonly=True)) as inspected:
            self.assertEqual(inspected.conn.execute('PRAGMA user_version').fetchone()[0], 4)
            self.assertEqual(inspected.all_memories()[0]['text'], 'Unmodified old memory')
            with self.assertRaises(PermissionError):
                inspected.add_memory('No')
        self.assertEqual(path.read_bytes(), before)

    def test_approved_migration_has_verified_old_schema_backup(self):
        path = self.legacy_database()
        with closing(Store(path, allow_migration=True)) as upgraded:
            self.assertEqual(upgraded.conn.execute('PRAGMA user_version').fetchone()[0], SCHEMA_VERSION)
            self.assertTrue(upgraded.database_state()['db_id'])
            with closing(sqlite3.connect(upgraded.migration_backup)) as backup:
                self.assertEqual(backup.execute('PRAGMA user_version').fetchone()[0], 4)
                self.assertEqual(backup.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertEqual(backup.execute('SELECT text FROM memories').fetchone()[0], 'Unmodified old memory')

    def test_failed_migration_rolls_back_schema_and_version(self):
        path = self.legacy_database()
        original = Store._migration_step
        def fail(store, version):
            original(store, version)
            raise RuntimeError('migration injection')
        with patch.object(Store, '_migration_step', fail), self.assertRaises(RuntimeError):
            Store(path, allow_migration=True)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0], 4)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='runtime_state'").fetchone())

    def test_newer_schema_is_never_downgraded(self):
        newer = self.store('future')
        path = newer.path
        newer.close()
        with closing(sqlite3.connect(path)) as conn:
            conn.execute('PRAGMA user_version=999')
        before = path.read_bytes()
        for readonly in (False, True):
            with self.assertRaises(FutureSchemaError):
                Store(path, readonly=readonly, allow_migration=True)
        self.assertEqual(path.read_bytes(), before)

    def test_preview_is_readonly_and_import_remaps_translations(self):
        self.export_fixture()
        self.target.add_memory('Local memory')
        self.target.add_fact('Local fact')
        self.target.add_summary('Local summary', source_end_id=7)
        before = self.snapshot(self.target)
        preview = data.preview_user_data(self.package, self.target)
        self.assertEqual(before, self.snapshot(self.target))
        self.assertEqual(preview['changes']['translation_cache']['new'], 3)
        result = data.import_user_data(self.target, self.package, expected_fingerprint=preview['fingerprint'],
                                       expected_state=preview['database_state'])
        self.assertEqual(result['counts']['translation_cache'], 3)
        self.assertEqual(self.target.get_profile_value('player_name'), 'player')
        self.assertEqual(self.target.get_translation('memory', 2, 'Synthetic travel plan', 'zh'), '测试译文')
        self.assertEqual(self.target.get_translation('fact', 2, 'Synthetic hobby', 'zh'), '测试译文')
        self.assertEqual(self.target.get_translation('summary', 2, 'Synthetic summary', 'zh'), '测试译文')
        self.assertEqual(self.target.last_summary_source_end_id(), 7)
        self.assertTrue(Path(result['backup']).is_file())

    def test_repeated_import_is_idempotent_and_profile_overwrite_is_opt_in(self):
        self.export_fixture()
        first = data.import_user_data(self.target, self.package)
        second = data.import_user_data(self.target, self.package, overwrite_profile=True)
        for table in ('memories', 'facts', 'summaries', 'translation_cache', 'events'):
            self.assertEqual(second['counts'][table], 0)
        self.assertEqual(self.target.get_profile_value('player_name'), 'Imported tester')
        self.assertEqual(len(self.target.all_memories()), 1)
        self.assertEqual(first['counts']['memories'], 1)

    def test_edited_or_deleted_imports_do_not_restore_stale_translations(self):
        self.export_fixture()
        data.import_user_data(self.target, self.package)
        self.target.update_memory_text(1, 'Locally edited')
        self.target.delete_fact(1)
        preview = data.preview_user_data(self.package, self.target)
        result = data.import_user_data(self.target, self.package)
        self.assertEqual(preview['changes'], result['changes'])
        self.assertEqual(result['changes']['translation_cache']['skipped'], 2)
        self.assertEqual(self.target.all_memories()[0]['text'], 'Locally edited')
        self.assertEqual(self.target.search_facts(), [])

    def test_invalid_translation_hash_is_skipped(self):
        self.export_fixture()
        self.source.set_translation('memory', 1, 'A different source text', 'zh', '不应注入')
        data.export_user_data(self.source, self.package)
        result = data.import_user_data(self.target, self.package)
        self.assertEqual(result['changes']['translation_cache']['skipped'], 1)

    def test_updated_source_records_conflict_instead_of_creating_duplicates(self):
        self.export_fixture()
        data.import_user_data(self.target, self.package)
        self.source.update_memory_text(1, 'A changed source record')
        data.export_user_data(self.source, self.package)
        result = data.import_user_data(self.target, self.package)
        self.assertEqual(result['changes']['memories']['conflict'], 1)
        self.assertEqual(len(self.target.all_memories()), 1)
        self.assertEqual(self.target.all_memories()[0]['text'], 'Synthetic travel plan')

    def test_import_failure_rolls_back_every_table_and_progress(self):
        self.export_fixture()
        before = self.snapshot(self.target)
        with patch.object(self.target, 'add_event', side_effect=RuntimeError('injected end failure')):
            with self.assertRaises(RuntimeError):
                data.import_user_data(self.target, self.package)
        self.assertEqual(before, self.snapshot(self.target))
        self.assertFalse(self.target.conn.in_transaction)
        self.target.add_memory('Only this survives')
        self.assertEqual(len(self.target.all_memories()), 1)

    def test_replacement_requires_confirmation_and_resets_local_progress(self):
        self.export_fixture()
        self.target.add_message('user', 'Old conversation')
        self.target.set_profile_value('summary_last_turn', '9000')
        with self.assertRaises(PermissionError):
            data.import_user_data(self.target, self.package, replace=True)
        data.import_user_data(self.target, self.package, replace=True, replacement_confirmed=True)
        self.assertEqual(self.target.recent_messages(), [])
        self.assertEqual(self.target.last_summary_source_end_id(), 0)
        self.assertEqual(self.target.get_profile_value('summary_last_turn'), '')
        self.assertEqual(self.target.get_profile_value('player_name'), 'Imported tester')

    def test_changed_file_or_database_requires_fresh_preview(self):
        self.export_fixture()
        preview = data.preview_user_data(self.package, self.target)
        self.target.set_profile_value('location', 'Changed')
        with self.assertRaisesRegex(ValueError, 'Database changed'):
            data.import_user_data(self.target, self.package, expected_state=preview['database_state'])
        self.source.add_memory('Package change')
        data.export_user_data(self.source, self.package)
        with self.assertRaisesRegex(ValueError, 'Package changed'):
            data.import_user_data(self.target, self.package, expected_fingerprint=preview['fingerprint'])
        self.assertEqual(self.target.all_memories(), [])

    def test_legacy_v1_packages_are_readable_but_internal_state_is_not_imported(self):
        self.source.add_memory('Legacy text')
        self.source.set_profile_value('memory_vector_dirty', '0')
        payload = {'format': data.FORMAT, 'version': 1, 'tables': {
            table: [dict(row) for row in self.source.conn.execute(f'SELECT * FROM {table}')]
            for table in data.EXPORT_TABLES}}
        with zipfile.ZipFile(self.package, 'w') as archive:
            archive.writestr('manifest.json', json.dumps({'format': data.FORMAT, 'version': 1}))
            archive.writestr('user_data.json', json.dumps(payload))
        result = data.import_user_data(self.target, self.package)
        self.assertEqual(result['counts']['memories'], 1)
        self.assertGreater(result['changes']['profile']['skipped'], 0)
        self.assertTrue(self.target.memory_vector_dirty())

    def test_export_uses_table_allowlist_and_excludes_internal_profile(self):
        self.source.set_profile_value('api_key', 'fake-private-test-credential')
        self.source.set_profile_value('memory_vector_dirty', '0')
        self.export_fixture()
        with zipfile.ZipFile(self.package) as archive:
            self.assertEqual(set(archive.namelist()), {'manifest.json'} | {table + '.jsonl' for table in data.EXPORT_TABLES})
            profile = archive.read('profile.jsonl')
            self.assertNotIn(b'fake-private-test-credential', profile)
            self.assertNotIn(b'memory_vector_dirty', profile)

    def test_invalid_members_versions_and_limits_are_rejected(self):
        for name in ('../escape', '/absolute', 'config.json'):
            with zipfile.ZipFile(self.package, 'w') as archive:
                archive.writestr(name, '{}')
            with self.assertRaises(ValueError):
                data.preview_user_data(self.package)
        with zipfile.ZipFile(self.package, 'w') as archive:
            archive.writestr('manifest.json', json.dumps({'format': data.FORMAT, 'version': 9000}))
        with self.assertRaises(ValueError):
            data.preview_user_data(self.package)
        self.export_fixture()
        with patch.object(data, 'MAX_TOTAL', 10), self.assertRaises(ValueError):
            data.preview_user_data(self.package)
        with patch.object(data, 'MAX_RECORD', 20), self.assertRaises(ValueError):
            data.preview_user_data(self.package)
        with zipfile.ZipFile(self.package, 'w') as archive:
            link = zipfile.ZipInfo('manifest.json')
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, '/outside')
        with self.assertRaises(ValueError):
            data.preview_user_data(self.package)

    def test_import_preview_ui_defaults_and_password_gate(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        from import_preview_dialog import ImportPreviewDialog
        app = QApplication.instance() or QApplication([])
        dialog = ImportPreviewDialog({'fingerprint': 'synthetic'})
        self.assertFalse(dialog.mode.currentData())
        self.assertFalse(dialog.overwrite_profile.isChecked())
        self.assertTrue(dialog.ok.isEnabled())
        dialog.mode.setCurrentIndex(1)
        self.assertFalse(dialog.ok.isEnabled())
        dialog.confirm_replace.setChecked(True)
        dialog.password.setText('synthetic-password')
        self.assertTrue(dialog.ok.isEnabled())
        self.assertTrue(dialog.options()['replacement_confirmed'])
        self.assertEqual(dialog.password.text(), '')
        dialog.close()
        app.processEvents()


if __name__ == '__main__':
    unittest.main()
