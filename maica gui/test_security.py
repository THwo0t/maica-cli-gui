# -*- coding: utf-8 -*-
"""Synthetic v0.13.1 regression tests. Never use the personal config or DB."""
import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'maica cli'))
sys.path.insert(0, str(ROOT / 'maica gui'))
import file_worker
import sandbox
from store import Store
from system_time import local_timestamp
from text_utils import config_secrets, redact_data, redact_secret


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='maica-security-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'Monika'
        self.root.mkdir()
        self.config = {'sandbox_root': str(self.root)}
        self.environment = patch.dict(os.environ, {'MAICA_AUDIT_DIR': str(self.base / 'audit')})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def operation(self, name, args):
        return file_worker.execute(name, args, str(self.root), host_local_time=local_timestamp())

    def test_backup_snapshot_contains_wal_and_keeps_returned_file(self):
        store = Store(self.base / 'test.db')
        self.addCleanup(store.close)
        store.conn.execute('PRAGMA wal_autocheckpoint=0')
        store.add_memory('First synthetic memory')
        store.conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        store.add_memory('Second synthetic memory in WAL')
        self.assertGreater(Path(str(store.path) + '-wal').stat().st_size, 0)
        target = store.backup_database(keep=0)
        with contextlib.closing(sqlite3.connect(target)) as copied:
            self.assertEqual(copied.execute('SELECT COUNT(*) FROM memories').fetchone()[0], 2)
            self.assertEqual(copied.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        second = store.backup_database(keep=1)
        self.assertNotEqual(second, target)
        self.assertTrue(second.exists())
        store.conn.execute("INSERT INTO profile VALUES ('pending', 'uncommitted')")
        with self.assertRaises(RuntimeError):
            store.backup_database()
        self.assertTrue(store.conn.in_transaction)
        store.conn.rollback()

    def test_symlink_backup_never_changes_external_file(self):
        external = self.base / 'outside.txt'
        external.write_text('outside', encoding='utf-8')
        original = self.root / 'notes.txt'
        original.write_text('original', encoding='utf-8')
        (self.root / 'notes.txt.bak').symlink_to(external)
        with self.assertRaises(PermissionError):
            self.operation('write_my_file', {'path': 'notes.txt', 'content': 'changed'})
        self.assertEqual(external.read_text(), 'outside')
        self.assertEqual(original.read_text(), 'original')

    def test_links_and_nonregular_files_are_rejected(self):
        external = self.base / 'outside.txt'
        external.write_text('outside', encoding='utf-8')
        os.link(external, self.root / 'hard')
        (self.root / 'link').symlink_to(external)
        os.mkfifo(self.root / 'pipe')
        (self.root / 'escape').symlink_to(self.base, target_is_directory=True)
        for path in ('../outside.txt', str(external), 'hard', 'link', 'pipe', 'escape/outside.txt'):
            with self.subTest(path=path), self.assertRaises((PermissionError, OSError)):
                self.operation('read_my_file', {'path': path})

    def test_directory_swap_after_check_is_rejected(self):
        (self.root / 'notes').mkdir()
        sandbox.resolve_writable(self.config, 'notes/x.txt')
        (self.root / 'notes').rmdir()
        (self.root / 'notes').symlink_to(self.base, target_is_directory=True)
        with self.assertRaises(OSError):
            self.operation('write_my_file', {'path': 'notes/x.txt', 'content': 'no'})
        self.assertFalse((self.base / 'x.txt').exists())

    def test_limits_do_not_silently_truncate(self):
        (self.root / 'large').write_bytes(b'a' * (file_worker.MAX_READ + 1))
        with self.assertRaises(ValueError):
            self.operation('read_my_file', {'path': 'large'})
        with self.assertRaises(ValueError):
            self.operation('write_my_file', {'path': 'new', 'content': 'x' * 200_001})
        self.assertFalse((self.root / 'new').exists())
        self.operation('append_to_diary', {'entry': 'first'})
        before = (self.root / 'diary/diary.md').read_bytes()
        with self.assertRaises(ValueError):
            self.operation('append_to_diary', {'entry': 'y' * 200_001})
        self.assertEqual((self.root / 'diary/diary.md').read_bytes(), before)

    def test_unknown_and_invalid_arguments(self):
        for tool, args in [('shell', {}), ('write_my_file', []), ('write_my_file', {'path': 'x'}),
                           ('read_my_file', {'path': 'x', 'shell': 'no'}), ('read_my_file', {'path': 9})]:
            with self.assertRaises(ValueError):
                self.operation(tool, args)

    def test_audit_failure_denies_io_and_audit_is_not_exposed(self):
        sandbox.audit_path().parent.mkdir()
        external = self.base / 'outside'
        external.write_text('unchanged', encoding='utf-8')
        sandbox.audit_path().symlink_to(external)
        with patch.object(sandbox, '_run') as worker:
            with self.assertRaises(OSError):
                sandbox.invoke(self.config, 'write_my_file', {'path': 'x', 'content': 'no'})
            worker.assert_not_called()
        self.assertEqual(external.read_text(), 'unchanged')
        with self.assertRaises(PermissionError):
            self.operation('write_my_file', {'path': '.audit.log', 'content': 'no'})

    def test_unavailable_isolation_exposes_no_io(self):
        from file_tools import build_file_tools
        with patch.object(sandbox, 'isolation_status', return_value={'available': False, 'error': 'disabled'}):
            tools = build_file_tools(self.config)
            self.assertEqual(set(tools), {'get_file_space_info'})
            self.assertFalse(tools['get_file_space_info']['run']({})['available'])
            with self.assertRaises(PermissionError):
                sandbox.invoke(self.config, 'write_my_file', {'path': 'x', 'content': 'no'})
        self.assertFalse((self.root / 'x').exists())

    def test_os_isolation_and_roundtrip(self):
        status = sandbox.isolation_status(refresh=True)
        if not status['available']:
            if os.environ.get('MAICA_REQUIRE_OS_ISOLATION') == '1':
                self.fail('Host OS isolation must work for release acceptance')
            self.skipTest('OS isolation unavailable; fail-closed behavior tested separately')
        sandbox.invoke(self.config, 'write_my_file', {'path': 'notes/a', 'content': 'hello'})
        output = sandbox.invoke(self.config, 'read_my_file', {'path': 'notes/a'})
        self.assertEqual(output['content'], 'hello')
        self.assertEqual(output['resolved_path'], str(self.root / 'notes/a'))
        sandbox.invoke(self.config, 'write_my_file', {'path': 'notes/a', 'content': 'updated'})
        self.assertEqual((self.root / 'notes/a.bak').read_text(), 'hello')
        readonly = self.base / 'read-only'
        readonly.mkdir()
        (readonly / 'b').write_text('approved', encoding='utf-8')
        cfg = dict(self.config, sandbox_readonly_allowlist=[str(readonly)])
        self.assertEqual(sandbox.invoke(cfg, 'read_user_file', {'path': str(readonly / 'b')})['content'], 'approved')
        with self.assertRaises(PermissionError):
            sandbox.invoke(cfg, 'write_my_file', {'path': str(readonly / 'b'), 'content': 'no'})
        lines = [json.loads(line) for line in sandbox.audit_path().read_text().splitlines()]
        self.assertTrue(any(item['action'] == 'completed' for item in lines))
        self.assertFalse((self.root / '.audit.log').exists())

    def test_credentials_do_not_appear_in_cli_or_errors(self):
        from maica_cli import handle_command
        credentials = {key: 'synthetic-' + key for key in (
            'api_key', 'agent_api_key', 'vision_api_key', 'tts_bailian_api_key',
            'stt_bailian_api_key', 'vts_auth_token', 'database_reset_password')}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            handle_command('/config', None, credentials)
            for key, value in credentials.items():
                handle_command('/config set ' + key + ' ' + value, None, credentials)
            handle_command('/config "', None, credentials)
        for secret in credentials.values():
            self.assertNotIn(secret, output.getvalue())
        text = json.dumps({'headers': {'Authorization': 'Bearer synthetic-token'}, **credentials})
        safe = redact_secret(text, *config_secrets(credentials))
        for secret in (*credentials.values(), 'synthetic-token'):
            self.assertNotIn(secret, safe)
        self.assertEqual(redact_data({'x': credentials})['x']['agent_api_key'], '***')

    def test_registered_tools_cannot_override_file_capabilities(self):
        from engine import MaicaEngine
        engine = MaicaEngine(config={'auto_backup_enabled': False}, db_path=self.base / 'tools.db')
        self.addCleanup(engine.close)
        schema = {'type': 'function', 'function': {'name': 'write_my_file', 'parameters': {'type': 'object'}}}
        with self.assertRaises(ValueError):
            engine.register_tool('write_my_file', schema, lambda args: {})

    def test_screen_does_not_fall_back_to_fullscreen(self):
        import screen_vision
        with patch.dict(os.environ, {'XDG_CURRENT_DESKTOP': 'other'}), \
             patch.object(screen_vision.shutil, 'which', side_effect=lambda name: '/usr/bin/grim' if name == 'grim' else None), \
             patch.object(screen_vision, '_run') as run:
            self.assertFalse(screen_vision._capture_linux(self.base / 'screen.png'))
            run.assert_not_called()
        with patch.object(screen_vision.subprocess, 'run', side_effect=OSError), \
             patch.object(screen_vision, '_run') as run:
            self.assertFalse(screen_vision._capture_macos(self.base / 'screen.png'))
            run.assert_not_called()

    def test_large_release_files_are_scanned(self):
        import package_audit
        path = self.base / 'large.txt'
        path.write_bytes(b'x' * 5_100_000 + b' sk-' + b'A' * 40)
        self.assertTrue(package_audit.has_secret_like_content(path))


if __name__ == '__main__':
    unittest.main()
