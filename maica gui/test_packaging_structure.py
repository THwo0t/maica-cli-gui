"""Structure, shutdown and public-package regression checks; synthetic state only."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica gui'), str(ROOT / 'maica cli')]
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from package_audit import is_blocked_path, has_secret_like_content, audit_runtime_files
from package_manifest import resource_digest, validate_manifest
from source_inventory import maintained_files, python_sources


class PackagingTests(unittest.TestCase):
    def test_quickstart_is_required_for_a_package_but_not_a_source_tree(self):
        self.assertEqual(audit_runtime_files(ROOT), [])
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            expected = 'missing packaged runtime file: README.txt'
            self.assertNotIn(expected, audit_runtime_files(base))
            self.assertIn(expected, audit_runtime_files(base, require_quickstart=True))
            (base / 'README.txt').write_text('MAICA quick start', encoding='utf-8')
            self.assertNotIn(expected, audit_runtime_files(base, require_quickstart=True))

    def test_ci_actions_are_reviewed_immutable_revisions(self):
        workflow = (ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8')
        expected = {
            'actions/checkout': '3d3c42e5aac5ba805825da76410c181273ba90b1',
            'actions/setup-python': '5fda3b95a4ea91299a34e894583c3862153e4b97',
            'actions/setup-node': '820762786026740c76f36085b0efc47a31fe5020',
            'actions/upload-artifact': 'cf430e030ddbb5b0abf93d22962f4752f3646cd9',
        }
        actions = re.findall(r'^\s+- uses: ([^@\s]+)@([^\s]+)', workflow, re.MULTILINE)
        self.assertEqual(len(actions), 6)
        self.assertEqual({name for name, _ in actions}, set(expected))
        for name, revision in actions:
            self.assertRegex(revision, r'^[0-9a-f]{40}$')
            self.assertEqual(revision, expected[name])

    def test_ci_retains_all_regression_and_native_package_gates(self):
        workflow = (ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8')
        core, windows = workflow.split('  windows-package:\n', 1)
        for requirement in (
            'runs-on: ubuntu-24.04', "python: ['3.13', '3.14']",
            'fail-fast: false', 'QT_QPA_PLATFORM: offscreen', "PYTHONUTF8: '1'",
            "MAICA_REQUIRE_SERVICE_TESTS: '1'", "node-version: '22'",
            "python -B 'maica gui/run_isolated_tests.py' --committed",
            'git diff --check',
        ):
            self.assertIn(requirement, core)
        for requirement in (
            'runs-on: windows-latest', "python-version: '3.13'",
            'QT_QPA_PLATFORM: offscreen', "PYTHONUTF8: '1'",
            'test_frozen_service_with_no_home_uses_explicit_state_directory',
            'test_configured_state_base_does_not_eagerly_resolve_home',
            'test_real_subprocess_bootstrap_is_ephemeral_and_apply_restarts_instance',
            "python 'maica gui/build_package.py'",
            "if ($env:GITHUB_EVENT_NAME -ne 'workflow_dispatch')",
            "if ($env:GITHUB_EVENT_NAME -eq 'workflow_dispatch')",
            "if: github.event_name == 'workflow_dispatch'",
            'path: dist/maica-gui-windows-light.zip',
            'archive: false',
            'if-no-files-found: error',
            'include-hidden-files: false',
            'retention-days: 14',
        ):
            self.assertIn(requirement, windows)
        self.assertNotIn('continue-on-error:', workflow)
        self.assertNotIn('|| true', workflow)

    def test_ci_uses_readonly_permissions_without_persistent_git_credentials(self):
        workflow = (ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8')
        self.assertIn('permissions:\n  contents: read\njobs:\n', workflow)
        self.assertNotIn('pull_request_target:', workflow)
        self.assertNotIn('workflow_run:', workflow)
        self.assertNotIn('secrets.', workflow)
        self.assertNotIn('allow-unsafe-pr-checkout:', workflow)
        checkouts = re.findall(
            r'- uses: actions/checkout@[^\n]+\n        with:\n'
            r'          persist-credentials: false\n', workflow,
        )
        self.assertEqual(len(checkouts), 2)
        self.assertIn('package-manager-cache: false', workflow)

    def test_windows_native_commands_check_exit_immediately(self):
        windows = (ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8').split('  windows-package:\n', 1)[1]
        lines = windows.splitlines()
        commands = [index for index, line in enumerate(lines) if line.strip().startswith('python ')]
        self.assertEqual(len(commands), 7)
        for index in commands:
            self.assertEqual(lines[index + 1].strip(), 'if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }')

    @unittest.skipUnless(shutil.which('pwsh'), 'PowerShell is required for native exit propagation')
    def test_windows_check_block_propagates_native_failure(self):
        workflow = (ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8')
        block = re.search(r'      - name: Check service isolation and packaged state paths\n'
                          r'        run: \|\n((?:          [^\n]*\n)+)', workflow).group(1)
        lines = [line[10:] for line in block.splitlines()]
        commands = [index for index, line in enumerate(lines) if line.startswith('python ')]
        self.assertEqual(len(commands), 2)
        executable = str(Path(sys.executable)).replace("'", "''")
        with tempfile.TemporaryDirectory() as temporary:
            marker = Path(temporary) / 'later-command.txt'
            marker_path = str(marker).replace("'", "''")
            for failure in (*range(len(commands)), None):
                with self.subTest(failure=failure):
                    marker.unlink(missing_ok=True)
                    script = list(lines)
                    for ordinal, index in enumerate(commands):
                        code = 17 if ordinal == failure else 0
                        script[index] = f"& '{executable}' -c 'import sys; sys.exit({code})'"
                    script.append(f"Set-Content -LiteralPath '{marker_path}' -Value 'reached' -Encoding utf8")
                    result = subprocess.run([shutil.which('pwsh'), '-NoProfile', '-NonInteractive', '-Command',
                                             '\n'.join(script)], capture_output=True, text=True, encoding='utf-8', timeout=30)
                    self.assertEqual(result.returncode, 0 if failure is None else 17, result.stderr)
                    self.assertEqual(marker.exists(), failure is None)

    def test_chat_never_interprets_model_html_or_file_images(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from chat_widgets import MessageBubble
        app = QApplication.instance() or QApplication([])
        text = '<img src="file:///private/not-opened.png">'
        bubble = MessageBubble('monika', text, name='<b>Monika</b>')
        bubble.set_meta('<i>neutral</i>')
        for label in (bubble.name_label, bubble.body_label, bubble.meta_label):
            self.assertEqual(label.textFormat(), Qt.TextFormat.PlainText)
        self.assertEqual(bubble.body_label.text(), text)
        bubble.close()

    def test_cli_shares_engine_helpers_and_redacted_log(self):
        import maica_cli
        import engine
        self.assertIs(maica_cli.apply_style_postprocess, engine.apply_style_postprocess)
        self.assertIs(maica_cli.compact_debug_plan, engine.compact_debug_plan)
        with tempfile.TemporaryDirectory() as temporary:
            key = 'sk-' + 'synthetic' * 5
            with patch.object(maica_cli, 'APP_DIR', Path(temporary)):
                maica_cli.write_jsonl_log({'api_key': key}, {'error': key})
            for path in Path(temporary).rglob('*.jsonl'):
                self.assertNotIn(key, path.read_text(encoding='utf-8'))

    def test_credential_scan_checks_realistic_tokens_not_native_mask_symbols(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'native.txt'
            path.write_bytes(b'mask-implementation mask-transformation sk-some_css-property_identifier ABCghs_native_symbol_name_with_underscores')
            self.assertFalse(has_secret_like_content(path))
            path.write_bytes(b'key=' + b'sk-' + b'A' * 32)
            self.assertTrue(has_secret_like_content(path))
            path.write_bytes(b'key=' + b'gh' + b'p_' + b'A' * 36)
            self.assertTrue(has_secret_like_content(path))

    def test_source_discovery_includes_new_module_not_private_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = root / 'maica cli'
            base.mkdir()
            (base / 'new_module.py').write_text('x = 1\n', encoding='utf-8')
            (base / 'config.json').write_text('{}', encoding='utf-8')
            (base / 'private.db').write_bytes(b'private')
            (base / 'logs').mkdir()
            (base / 'logs/hidden.py').write_text('not source', encoding='utf-8')
            self.assertEqual(python_sources(root), [base / 'new_module.py'])
            self.assertEqual(maintained_files(root), [base / 'new_module.py'])

    def test_only_exact_public_style_db_is_allowed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            style = root / 'maica cli/data/style.db'
            style.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / 'maica cli/data/style.db', style)
            self.assertFalse(is_blocked_path(style, root))
            elsewhere = root / 'style.db'
            shutil.copyfile(style, elsewhere)
            self.assertTrue(is_blocked_path(elsewhere, root))
            style.write_bytes(b'private replacement')
            self.assertTrue(is_blocked_path(style, root))

    def test_manifest_rejects_tampering_and_escape(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            resource = root / 'public.txt'
            resource.write_text('public', encoding='utf-8')
            manifest = root / 'manifest.json'
            def record(name, digest):
                manifest.write_text(json.dumps({'format': 1, 'files': {name: digest}}), encoding='utf-8')
            record('public.txt', hashlib.sha256(resource.read_bytes()).hexdigest())
            self.assertEqual(validate_manifest(root, manifest), [resource])
            resource.write_text('changed', encoding='utf-8')
            with self.assertRaises(ValueError):
                validate_manifest(root, manifest)
            record('../outside', 'x')
            with self.assertRaises(ValueError):
                validate_manifest(root, manifest)

    def test_package_manifest_is_current(self):
        self.assertGreater(len(validate_manifest(ROOT)), 80)

    def test_text_manifest_normalizes_only_crlf_and_requires_utf8(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            resource = root / 'public.txt'
            manifest = root / 'manifest.json'
            resource.write_bytes(b'public\r\ncontent\r\n')
            digest = resource_digest(resource)
            manifest.write_text(json.dumps({'format': 2, 'files': {'public.txt': digest}}), encoding='utf-8')
            self.assertEqual(validate_manifest(root, manifest), [resource])
            resource.write_bytes(b'public\ncontent\n')
            self.assertEqual(validate_manifest(root, manifest), [resource])
            resource.write_bytes(b'public \ncontent\n')
            with self.assertRaises(ValueError):
                validate_manifest(root, manifest)
            resource.write_bytes(b'\xff\r\n')
            with self.assertRaises(UnicodeDecodeError):
                resource_digest(resource)

    def test_binary_manifest_remains_byte_exact(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            resource = root / 'public.png'
            manifest = root / 'manifest.json'
            resource.write_bytes(b'image\r\nbytes')
            digest = resource_digest(resource)
            self.assertEqual(digest, hashlib.sha256(resource.read_bytes()).hexdigest())
            manifest.write_text(json.dumps({'format': 2, 'files': {'public.png': digest}}), encoding='utf-8')
            self.assertEqual(validate_manifest(root, manifest), [resource])
            resource.write_bytes(b'image\nbytes')
            with self.assertRaises(ValueError):
                validate_manifest(root, manifest)

    def test_frozen_paths_separate_resources_from_user_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(sys, 'frozen', True, create=True), patch.object(sys, '_MEIPASS', temporary, create=True):
                with patch.dict(os.environ, {'LOCALAPPDATA': temporary + '/user', 'XDG_DATA_HOME': temporary + '/user'}):
                    paths = runpy.run_path(str(ROOT / 'maica cli/app_paths.py'))
                    self.assertEqual(paths['CLI_DIR'], Path(temporary) / 'maica cli')
                    self.assertEqual(paths['STATE_DIR'], Path(temporary) / 'user/maica-cli-gui')
                    self.assertFalse(paths['STATE_DIR'].exists())

    def test_gui_keeps_compatibility_exports_and_version(self):
        import gui_app
        from chat_widgets import ChatLog
        from data_manager_dialog import DataManagerDialog
        from settings_dialog import SettingsDialog
        from version import VERSION
        self.assertIs(gui_app.ChatLog, ChatLog)
        self.assertIs(gui_app.SettingsDialog, SettingsDialog)
        self.assertIs(gui_app.DataManagerDialog, DataManagerDialog)
        self.assertEqual(gui_app.APP_VERSION, VERSION)

    def test_frozen_service_with_no_home_uses_explicit_state_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(sys, 'frozen', True, create=True), patch.object(sys, '_MEIPASS', temporary, create=True):
                with patch.dict(os.environ, {'MAICA_STATE_DIR': temporary + '/service-state'}, clear=True), \
                     patch.object(Path, 'home', side_effect=RuntimeError('No home in isolated Windows child')):
                    paths = runpy.run_path(str(ROOT / 'maica cli/app_paths.py'))
                    self.assertEqual(paths['STATE_DIR'], (Path(temporary) / 'service-state').resolve())
                    self.assertFalse(paths['STATE_DIR'].exists())

    @unittest.skipUnless(sys.platform == 'win32', 'Windows 8.3 paths require the native filesystem')
    def test_windows_short_state_parent_resolves_to_the_same_directory(self):
        import ctypes
        from ctypes import wintypes
        short_name = ctypes.WinDLL('kernel32', use_last_error=True).GetShortPathNameW
        short_name.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
        short_name.restype = wintypes.DWORD
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary).resolve()
            length = short_name(str(parent), None, 0)
            self.assertGreater(length, 0, ctypes.get_last_error())
            buffer = ctypes.create_unicode_buffer(length)
            self.assertGreater(short_name(str(parent), buffer, length), 0, ctypes.get_last_error())
            alias = Path(buffer.value)
            self.assertNotEqual(alias, parent, 'A distinct Windows 8.3 alias is required for this native check')
            self.assertEqual(alias.resolve(), parent)
            with patch.object(sys, 'frozen', True, create=True), patch.object(sys, '_MEIPASS', temporary, create=True):
                with patch.dict(os.environ, {'MAICA_STATE_DIR': str(alias / 'service-state')}, clear=True), \
                     patch.object(Path, 'home', side_effect=RuntimeError('No home in isolated Windows child')):
                    paths = runpy.run_path(str(ROOT / 'maica cli/app_paths.py'))
                    self.assertEqual(paths['STATE_DIR'], parent / 'service-state')
                    self.assertNotEqual(paths['STATE_DIR'], paths['CLI_DIR'])
                    self.assertFalse(paths['STATE_DIR'].exists())

    def test_configured_state_base_does_not_eagerly_resolve_home(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(sys, 'frozen', True, create=True), patch.object(sys, '_MEIPASS', temporary, create=True):
                with patch.dict(os.environ, {'LOCALAPPDATA': temporary, 'XDG_DATA_HOME': temporary}, clear=True), \
                     patch.object(Path, 'home', side_effect=RuntimeError('Home must not be read')):
                    paths = runpy.run_path(str(ROOT / 'maica cli/app_paths.py'))
                    self.assertEqual(paths['STATE_DIR'], Path(temporary) / 'maica-cli-gui')

    def test_shutdown_waits_cooperatively_and_suppresses_late_events(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtTest import QTest
        from engine_worker import GuiEngineWorker
        app = QApplication.instance() or QApplication([])
        worker = GuiEngineWorker(app_dir=Path(tempfile.gettempdir()) / 'unused-maica-test')
        release = threading.Event()
        request = threading.Thread(target=release.wait, daemon=True)
        worker._active_thread = request
        engine = Mock()
        worker.engine = engine
        ended = []
        worker.shutdown_done.connect(lambda: ended.append(True))
        request.start()
        try:
            worker.shutdown()
            self.assertTrue(worker._closing)
            self.assertEqual(ended, [])
            engine.close.assert_not_called()
        finally:
            release.set()
            request.join(1)
        for _ in range(30):
            QTest.qWait(20)
            if ended:
                break
        self.assertEqual(ended, [True])
        engine.close.assert_called_once()
        self.assertIsNone(worker.engine)
        self.assertNotIn('.terminate(', (ROOT / 'maica gui/gui_app.py').read_text(encoding='utf-8'))

    def test_source_self_test_never_opens_a_user_database(self):
        with tempfile.TemporaryDirectory() as temporary:
            environment = dict(os.environ, XDG_DATA_HOME=temporary, LOCALAPPDATA=temporary, QT_QPA_PLATFORM='offscreen')
            result = subprocess.run([sys.executable, '-B', str(ROOT / 'maica gui/gui_app.py'), '--self-test'],
                                    cwd=temporary, env=environment, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('public_resources', result.stdout)
            self.assertFalse(list(Path(temporary).rglob('*.db')))


if __name__ == '__main__':
    unittest.main()
