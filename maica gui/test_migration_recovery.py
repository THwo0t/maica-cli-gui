"""Non-rotating schema recovery copies, exclusively with temporary databases."""
from contextlib import closing
import datetime as dt
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from store import Store, MigrationRequired, SCHEMA_VERSION


class MigrationRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='maica-migration-pin-')
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'legacy.db'
        with closing(Store(self.path)) as store:
            store.add_message('user', 'Synthetic old conversation.')
            store.add_memory('Synthetic old memory.')
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute('DROP INDEX idx_messages_purpose_id')
            conn.execute('ALTER TABLE messages DROP COLUMN purpose')
            conn.execute('DELETE FROM schema_migrations WHERE version=6')
            conn.execute('PRAGMA user_version=5')
            conn.commit()

    def assert_legacy(self, path):
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0], 5)
            self.assertNotIn('purpose', [row[1] for row in conn.execute('PRAGMA table_info(messages)')])
            self.assertEqual(conn.execute('SELECT content FROM messages').fetchall(), [('Synthetic old conversation.',)])
            self.assertEqual(conn.execute('SELECT text FROM memories').fetchall(), [('Synthetic old memory.',)])

    def test_pinned_schema5_copy_survives_rolling_backups_and_restores(self):
        with closing(Store(self.path, allow_migration=True)) as upgraded:
            recovery = upgraded.migration_backup
            self.assertEqual(recovery.parent, self.path.parent / 'backups' / 'migrations' / f'5-to-{SCHEMA_VERSION}')
            original = recovery.read_bytes()
            for index in range(12):
                upgraded.add_message('user', f'After upgrade {index}')
                upgraded.backup_database(keep=8)
            self.assertEqual(len(list((self.path.parent / 'backups').glob('legacy-*.db'))), 8)
            self.assertEqual(recovery.read_bytes(), original)
            self.assert_legacy(recovery)
            restored = self.path.parent / 'restored-schema5.db'
            with closing(sqlite3.connect(recovery)) as source, closing(sqlite3.connect(restored)) as target:
                source.backup(target)
            self.assert_legacy(restored)
        with closing(Store(self.path)) as reopened:
            self.assertIsNone(reopened.migration_backup)
        self.assertEqual(len(list(recovery.parent.glob('*.db'))), 1)

    def test_missing_consent_and_readonly_access_never_create_recovery_or_upgrade(self):
        with self.assertRaises(MigrationRequired):
            Store(self.path)
        with closing(Store(self.path, readonly=True)) as inspected:
            self.assertEqual(inspected.conn.execute('PRAGMA user_version').fetchone()[0], 5)
        self.assert_legacy(self.path)
        self.assertFalse((self.path.parent / 'backups').exists())

    @unittest.skipIf(os.name == 'nt', 'Unix permissions and symlink fixture')
    def test_pinned_recovery_rejects_directory_links_and_uses_private_directories(self):
        outside = self.path.parent / 'outside'
        outside.mkdir()
        components = ('backups', 'backups/migrations', f'backups/migrations/5-to-{SCHEMA_VERSION}')
        for component in components:
            target = self.path.parent / component
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(outside, target_is_directory=True)
            with self.subTest(component=component), self.assertRaises(OSError):
                Store(self.path, allow_migration=True)
            self.assert_legacy(self.path)
            self.assertEqual(list(outside.iterdir()), [])
            target.unlink()
        # Remove only the empty fixture directories, then check newly created modes.
        (self.path.parent / 'backups' / 'migrations').rmdir()
        (self.path.parent / 'backups').rmdir()
        with closing(Store(self.path, allow_migration=True)) as upgraded:
            recovery = upgraded.migration_backup
            for directory in (recovery.parent, recovery.parent.parent, recovery.parent.parent.parent):
                self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
            self.assertEqual(recovery.stat().st_mode & 0o777, 0o600)

    def test_publication_or_fsync_failure_does_not_migrate(self):
        for operation in ('link', 'fsync'):
            with self.subTest(operation=operation), patch('store.os.' + operation, side_effect=OSError('Synthetic publication failure')):
                with self.assertRaises(OSError):
                    Store(self.path, allow_migration=True)
            self.assert_legacy(self.path)
            self.assertEqual(list(self.path.parent.rglob('.snapshot-*')), [])

    def test_retry_collision_does_not_overwrite_verified_old_copy(self):
        fixed = dt.datetime(2026, 10, 10, 12, 0, 0)
        with patch('store.dt.datetime') as clock, patch('store.uuid.uuid4', return_value=uuid.UUID(int=1)):
            clock.now.return_value = fixed
            with patch.object(Store, '_migration_step', side_effect=RuntimeError('Synthetic migration failure')):
                with self.assertRaises(RuntimeError):
                    Store(self.path, allow_migration=True)
            recovery, = (self.path.parent / 'backups' / 'migrations' / f'5-to-{SCHEMA_VERSION}').glob('*.db')
            old = recovery.read_bytes()
            with self.assertRaises(FileExistsError):
                Store(self.path, allow_migration=True)
            self.assertEqual(recovery.read_bytes(), old)
        self.assert_legacy(self.path)
        self.assert_legacy(recovery)

    def test_wrong_schema_or_failed_integrity_check_cannot_publish_or_migrate(self):
        connect = sqlite3.connect
        for pragma, wrong in (('PRAGMA user_version', (99,)), ('PRAGMA integrity_check', ('corrupt',))):
            class RejectedSnapshot(sqlite3.Connection):
                def execute(self, sql, *args, **kwargs):
                    if sql == pragma:
                        from unittest.mock import Mock
                        return Mock(fetchone=lambda: wrong, fetchall=lambda: [wrong])
                    return super().execute(sql, *args, **kwargs)
            def snapshot_connection(path, *args, **kwargs):
                if Path(str(path)).name.startswith('.snapshot-'):
                    kwargs['factory'] = RejectedSnapshot
                return connect(path, *args, **kwargs)
            with self.subTest(pragma=pragma), patch('store.sqlite3.connect', side_effect=snapshot_connection):
                with self.assertRaises(RuntimeError):
                    Store(self.path, allow_migration=True)
            self.assert_legacy(self.path)
            self.assertEqual(list((self.path.parent / 'backups').rglob('*.db')), [])


if __name__ == '__main__':
    unittest.main()
