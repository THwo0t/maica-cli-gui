# -*- coding: utf-8 -*-
"""Regressions for MIT p2l-runtime (.p2lrt) models, fallback defaults, and allowlists."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
GUI_DIR = ROOT / 'maica gui'
CLI_DIR = ROOT / 'maica cli'
for _entry in (str(GUI_DIR), str(CLI_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from avatar_mapping import STANDARD_ACTIONS, STANDARD_EMOTIONS, load_avatar_mapping, resolve_action_name
from config_defaults import DEFAULT_CONFIG
from gui_options import AVATAR_BACKENDS
from live2d_model import (
    Live2DModelError,
    P2LRT_MAGIC,
    builtin_live2d_model_path,
    import_live2d_zip,
    resolve_live2d_model_source,
    validate_live2d_model,
)
from package_audit import audit_runtime_files, has_secret_like_content, is_blocked_path
from package_manifest import validate_manifest

try:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QApplication, QLabel, QStackedWidget
    HAS_PYSIDE6 = True
except Exception:
    HAS_PYSIDE6 = False


class P2LRTModelAndConfigTests(unittest.TestCase):
    def test_builtin_monika_p2lrt_is_present_and_valid(self) -> None:
        builtin = builtin_live2d_model_path()
        self.assertIsNotNone(builtin)
        assert builtin is not None
        self.assertTrue(builtin.is_file())
        self.assertEqual(builtin.read_bytes()[:len(P2LRT_MAGIC)], P2LRT_MAGIC)
        report = validate_live2d_model(builtin)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.model_format, 'p2lrt')
        self.assertEqual(report.entry_point, str(builtin))
        self.assertEqual(resolve_live2d_model_source(''), str(builtin))
        self.assertEqual(resolve_live2d_model_source('/custom/model.p2lrt'), '/custom/model.p2lrt')

    def test_validate_p2lrt_and_cubism4_backward_compatibility(self) -> None:
        self.assertFalse(validate_live2d_model('').ok)
        with tempfile.TemporaryDirectory(prefix='maica-p2lrt-test-') as temp_dir:
            root = Path(temp_dir)
            good = root / 'good.p2lrt'
            good.write_bytes(P2LRT_MAGIC + b'\x02\x00\x00\x00' + b'\x00' * 16)
            report = validate_live2d_model(good)
            self.assertTrue(report.ok, report.errors)
            self.assertEqual(report.model_format, 'p2lrt')
            self.assertEqual(report.model_name, 'good')

            folder_report = validate_live2d_model(root)
            self.assertTrue(folder_report.ok, folder_report.errors)
            self.assertEqual(folder_report.model_format, 'p2lrt')
            self.assertEqual(Path(folder_report.entry_point), good.resolve())

            bad_magic = root / 'bad.p2lrt'
            bad_magic.write_bytes(b'NOTP2LRT' + b'\x00' * 16)
            self.assertFalse(validate_live2d_model(bad_magic).ok)

            tiny = root / 'tiny.p2lrt'
            tiny.write_bytes(P2LRT_MAGIC)
            self.assertFalse(validate_live2d_model(tiny).ok)

            cubism_dir = root / 'cubism'
            cubism_dir.mkdir()
            (cubism_dir / 'avatar.moc3').write_bytes(b'MOC3\x03test')
            (cubism_dir / 'texture.png').write_bytes(b'png')
            (cubism_dir / 'avatar.model3.json').write_text(
                json.dumps({
                    'Version': 3,
                    'FileReferences': {'Moc': 'avatar.moc3', 'Textures': ['texture.png']},
                }),
                encoding='utf-8',
            )
            cubism_report = validate_live2d_model(cubism_dir)
            self.assertTrue(cubism_report.ok, cubism_report.errors)
            self.assertEqual(cubism_report.model_format, 'cubism4')

    def test_import_p2lrt_zip_and_reject_unsafe_entries(self) -> None:
        with tempfile.TemporaryDirectory(prefix='maica-p2lrt-zip-') as temp_dir:
            root = Path(temp_dir)
            archive = root / 'monika.zip'
            with zipfile.ZipFile(archive, 'w') as package:
                package.writestr('avatar/monika.p2lrt', P2LRT_MAGIC + b'\x02\x00\x00\x00' + b'\x00' * 32)
                package.writestr(
                    'avatar/maica_avatar_map.json',
                    json.dumps({'version': 1, 'emotions': {}, 'actions': {}}),
                )
            imported = import_live2d_zip(archive, root / 'library')
            self.assertTrue(imported.ok, imported.errors)
            self.assertEqual(imported.model_format, 'p2lrt')
            self.assertTrue((Path(imported.entry_point).parent / 'maica_avatar_map.json').is_file())

            traversal = root / 'traversal.zip'
            with zipfile.ZipFile(traversal, 'w') as package:
                package.writestr('../escape.p2lrt', P2LRT_MAGIC + b'\x00' * 16)
            with self.assertRaises(Live2DModelError):
                import_live2d_zip(traversal, root / 'library')

            symlink = root / 'symlink.zip'
            with zipfile.ZipFile(symlink, 'w') as package:
                entry = zipfile.ZipInfo('avatar/link.p2lrt')
                entry.create_system = 3
                entry.external_attr = 0o120777 << 16
                package.writestr(entry, 'target')
            with self.assertRaises(Live2DModelError):
                import_live2d_zip(symlink, root / 'library')

    def test_builtin_avatar_mapping_covers_standard_emotions_and_actions(self) -> None:
        builtin = builtin_live2d_model_path()
        self.assertIsNotNone(builtin)
        mapping, sources = load_avatar_mapping(None, builtin)
        self.assertTrue(STANDARD_EMOTIONS.issubset(mapping['emotions']))
        self.assertTrue(STANDARD_ACTIONS.issubset(mapping['actions']))
        self.assertTrue(any(Path(src).name == 'maica_avatar_map.json' for src in sources))

    def test_resolve_action_name_supports_expanded_actions_and_markers(self) -> None:
        self.assertEqual(len(STANDARD_ACTIONS), 9)
        for name in STANDARD_ACTIONS:
            self.assertEqual(resolve_action_name(name), name)
            self.assertEqual(resolve_action_name({'gesture': name}), name)
            self.assertEqual(resolve_action_name({'action': name}), name)
            self.assertEqual(resolve_action_name({'type': name}), name)
        self.assertEqual(resolve_action_name({'removed_markers': ['轻笑']}), 'chuckle')
        self.assertEqual(resolve_action_name({'removed_markers': ['叹气']}), 'sigh')
        self.assertEqual(resolve_action_name({'removed_markers': ['害羞']}), 'blush_away')
        self.assertEqual(resolve_action_name({'removed_markers': ['歪头']}), 'think')
        self.assertEqual(resolve_action_name({'removed_markers': ['cheer']}), 'cheer')
        self.assertEqual(resolve_action_name({'removed_markers': ['unrelated']}), '')
        self.assertEqual(resolve_action_name(None), '')

    def test_defaults_prefer_live2d_with_png_option(self) -> None:
        self.assertEqual(DEFAULT_CONFIG['avatar_backend'], 'embedded_live2d')
        self.assertEqual(DEFAULT_CONFIG['live2d_model_path'], '')
        example = json.loads((CLI_DIR / 'config.example.json').read_text(encoding='utf-8'))
        self.assertEqual(example['avatar_backend'], 'embedded_live2d')
        self.assertEqual(example['live2d_model_path'], '')
        self.assertEqual(AVATAR_BACKENDS[0], 'embedded_live2d')
        self.assertIn('png', AVATAR_BACKENDS)

    def test_package_audit_and_manifest_allow_p2lrt_and_block_cubism_artifacts(self) -> None:
        asset_dir = ROOT / 'maica gui assets' / 'runtime' / 'live2d_monika'
        for name in ('monika_master_a.p2lrt', 'maica_avatar_map.json', 'PROVENANCE.md'):
            path = asset_dir / name
            self.assertEqual(is_blocked_path(path, ROOT), '')
            self.assertEqual(has_secret_like_content(path), '')
        wasm = GUI_DIR / 'live2d_web' / 'dist' / 'p2l_runtime.wasm'
        self.assertTrue(wasm.is_file())
        self.assertEqual(is_blocked_path(wasm, ROOT), '')
        self.assertEqual(has_secret_like_content(wasm), '')
        for blocked in ('avatar.moc3', 'avatar.model3.json', 'live2dcubismcore.min.js'):
            self.assertTrue(is_blocked_path(ROOT / blocked, ROOT))
        self.assertEqual(audit_runtime_files(ROOT), [])
        self.assertGreater(len(validate_manifest(ROOT)), 80)


@unittest.skipUnless(HAS_PYSIDE6, 'PySide6 not installed')
class P2LRTQtTests(unittest.TestCase):
    def test_resource_policy_allows_p2lrt_and_wasm_without_core(self) -> None:
        from live2d_access import Live2DResourcePolicy

        with tempfile.TemporaryDirectory(prefix='maica-p2lrt-policy-') as tmp:
            root = Path(tmp)
            web = root / 'web'
            web.mkdir()
            index = web / 'index.html'
            index.write_text('ok', encoding='utf-8')
            wasm = web / 'p2l_runtime.wasm'
            wasm.write_bytes(b'\x00asm\x01\x00\x00\x00')
            model = root / 'monika.p2lrt'
            model.write_bytes(P2LRT_MAGIC + b'\x00' * 16)
            private = root / 'private.txt'
            private.write_text('secret', encoding='utf-8')
            policy = Live2DResourcePolicy(web, model, None)
            self.assertTrue(policy.allows(QUrl.fromLocalFile(str(index))))
            self.assertTrue(policy.allows(QUrl.fromLocalFile(str(wasm))))
            self.assertTrue(policy.allows(QUrl.fromLocalFile(str(model))))
            self.assertFalse(policy.allows(QUrl.fromLocalFile(str(wasm)), script=True))
            self.assertFalse(policy.allows(QUrl.fromLocalFile(str(model)), script=True))
            self.assertFalse(policy.allows(QUrl.fromLocalFile(str(private))))
            self.assertFalse(policy.allows(QUrl('https://example.com')))
            model.unlink()
            model.symlink_to(private)
            self.assertFalse(policy.allows(QUrl.fromLocalFile(str(model))))

    def test_driver_validation_and_offscreen_png_fallback(self) -> None:
        from assets import AssetManager
        from avatar_controller import AvatarController
        from avatar_live2d import EmbeddedLive2DDriver

        builtin = builtin_live2d_model_path()
        self.assertIsNotNone(builtin)
        ok, error, entry = EmbeddedLive2DDriver.validate_config({
            'live2d_model_path': '',
            'live2d_core_path': '',
        })
        self.assertTrue(ok, error)
        self.assertEqual(entry, str(builtin))

        QApplication.instance() or QApplication([])
        stack = QStackedWidget()
        label = QLabel(stack)
        stack.addWidget(label)
        controller = AvatarController(
            AssetManager(ROOT / 'maica gui assets' / 'runtime' / 'manifest.json'),
            label,
            stack=stack,
            config={'avatar_backend': 'embedded_live2d'},
        )
        self.assertIsNone(controller.embedded)
        self.assertIn('offscreen', controller.status_text())
        controller.configure({'avatar_backend': 'png'})
        self.assertEqual(controller.status_text(), 'png')
        controller.stop()
        stack.close()

    def test_text_lip_frames_and_tts_preemption(self) -> None:
        from assets import AssetManager
        from avatar_controller import AvatarController, text_to_lip_frames

        self.assertEqual(text_to_lip_frames(''), [])
        self.assertEqual(text_to_lip_frames('[smile]'), [])
        zh_frames = text_to_lip_frames('[smile]你好呀，今天过得怎么样？')
        self.assertTrue(any(v > 0.3 for v in zh_frames))
        self.assertIn(0.0, zh_frames)
        en_frames = text_to_lip_frames('Hello there, how are you?')
        self.assertTrue(any(v > 0.3 for v in en_frames))

        QApplication.instance() or QApplication([])
        stack = QStackedWidget()
        label = QLabel(stack)
        stack.addWidget(label)
        controller = AvatarController(
            AssetManager(ROOT / 'maica gui assets' / 'runtime' / 'manifest.json'),
            label,
            stack=stack,
            config={'avatar_backend': 'png'},
        )
        seen_mouth: list[float] = []
        seen_speaking: list[bool] = []
        orig_mouth = controller.png.set_mouth_open
        orig_speak = controller.png.set_speaking
        controller.png.set_mouth_open = lambda v: (seen_mouth.append(v), orig_mouth(v))
        controller.png.set_speaking = lambda s: (seen_speaking.append(s), orig_speak(s))

        controller.feed_text_speech('turn-1', '你好，欢迎回来！')
        self.assertTrue(controller._text_speaking)
        self.assertTrue(controller._text_lip_timer.isActive())
        controller._tick_text_lip()
        self.assertTrue(seen_mouth and seen_mouth[0] > 0.3)

        # Real TTS audio speaking immediately preempts text lip-sync.
        controller.set_speaking(True)
        self.assertFalse(controller._text_speaking)
        self.assertFalse(controller._text_lip_timer.isActive())
        controller.feed_text_speech('turn-1', 'ignored while audio speaks')
        self.assertFalse(controller._text_speaking)
        controller.set_speaking(False)
        self.assertEqual(seen_mouth[-1], 0.0)

        # Stale turn cancellation does not clear active turn's queue.
        controller.feed_text_speech('turn-2', 'testing turn ownership')
        controller.cancel_text_speech('turn-1')
        self.assertTrue(controller._text_speaking)
        controller.cancel_text_speech('turn-2')
        self.assertFalse(controller._text_speaking)
        self.assertEqual(seen_mouth[-1], 0.0)

        controller.stop()
        stack.close()

    def test_avatar_visibility_dispose_suppresses_late_refresh(self) -> None:
        from PySide6.QtCore import QEvent
        from avatar_updates import AvatarVisibility

        app = QApplication.instance() or QApplication([])
        window = QStackedWidget()
        view = QLabel(window)
        window.addWidget(view)
        seen: list[bool] = []
        visibility = AvatarVisibility(view, seen.append)
        window.show()
        app.processEvents()
        visibility.dispose()
        view.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        visibility.refresh()
        window.close()

    def test_stage_clears_dialogue_card_for_live2d_without_breaking_png_or_split(self) -> None:
        from unittest.mock import Mock
        from PySide6.QtWidgets import QMainWindow, QWidget
        from assets import AssetManager
        from companion_shell import CompanionShell
        from presentation import PresentationController

        app = QApplication.instance() or QApplication([])
        owner = QMainWindow()
        for name in (
            'listen_once', 'cancel_voice_input', 'send_or_cancel', 'send_spire', 'toggle_tts',
            'stop_tts', 'toggle_voice_conversation', 'interrupt_interaction',
            'insert_recognized_text', 'discard_recognized_text', 'open_settings',
            'open_data_manager', 'export_diagnostics', 'open_eval', 'toggle_pet',
            'toggle_debug_panel', 'open_pressed_page', 'open_connection_setup',
            'open_reading_desk', 'toggle_hold_to_talk', 'open_quiet_company',
            'open_return_threads', 'open_listening_desk', 'open_table_desk',
        ):
            setattr(owner, name, Mock())
        shell = CompanionShell(owner, AssetManager(ROOT / 'maica gui assets' / 'runtime' / 'manifest.json'))
        owner.setCentralWidget(shell)
        pres = PresentationController(owner)
        pres.changed.connect(shell.apply_state)
        pres.configure({'gui_layout_mode': 'stage', 'gui_motion_level': 'subtle'})
        owner.resize(1280, 800)
        owner.show()
        app.processEvents()

        stage = shell.stage
        # PNG mode keeps full stage height so the desk sprite stays intact.
        self.assertIs(stage.avatar_stack.currentWidget(), stage.avatar_label)
        self.assertEqual(stage.avatar_stack.height(), stage.height() - 12)
        self.assertTrue(stage.avatar_stack.geometry().intersects(shell.latest.geometry()))

        # Switching to an embedded Live2D view immediately trims avatar_stack above latestCard.
        live2d_stub = QWidget(stage.avatar_stack)
        stage.avatar_stack.addWidget(live2d_stub)
        stage.avatar_stack.setCurrentWidget(live2d_stub)
        app.processEvents()

        for width, height, debug_open in (
            (1280, 800, False),
            (1440, 900, False),
            (980, 640, False),
            (980, 640, True),
        ):
            shell.debug_panel.setVisible(debug_open)
            owner.resize(width, height)
            app.processEvents()
            self.assertTrue(shell.latest.isVisible())
            self.assertFalse(
                stage.avatar_stack.geometry().intersects(shell.latest.geometry()),
                f'Live2D stack overlapped latestCard at {width}x{height} dbg={debug_open}: '
                f'{stage.avatar_stack.geometry()} vs {shell.latest.geometry()}',
            )
            self.assertLess(stage.avatar_stack.geometry().bottom(), shell.latest.geometry().top())
            ratio = stage.dialogue_visible_height_ratio()
            self.assertGreaterEqual(ratio, 0.50)
            self.assertLess(ratio, 0.90)

        # Reveal slide animation must never cause overlap or thrash avatar_stack geometry.
        shell.debug_panel.setVisible(False)
        owner.resize(1280, 800)
        app.processEvents()
        steady_rect = stage.avatar_stack.geometry()
        for progress in (0.3, 0.6, 1.0):
            shell._reveal(progress)
            self.assertEqual(stage.avatar_stack.geometry(), steady_rect)
            self.assertFalse(stage.avatar_stack.geometry().intersects(shell.latest.geometry()))

        # Split mode hides latestCard and restores full height + 1.0 framing ratio.
        pres.configure({'gui_layout_mode': 'split', 'gui_motion_level': 'off'})
        app.processEvents()
        self.assertFalse(shell.latest.isVisible())
        self.assertEqual(stage.avatar_stack.height(), stage.height() - 12)
        self.assertAlmostEqual(stage.dialogue_visible_height_ratio(), 1.0, places=3)

        # Returning to stage mode re-applies clearance; falling back to PNG restores full height.
        pres.configure({'gui_layout_mode': 'stage', 'gui_motion_level': 'off'})
        app.processEvents()
        self.assertFalse(stage.avatar_stack.geometry().intersects(shell.latest.geometry()))
        stage.avatar_stack.setCurrentWidget(stage.avatar_label)
        app.processEvents()
        self.assertEqual(stage.avatar_stack.height(), stage.height() - 12)

        owner.close()


if __name__ == '__main__':
    unittest.main()
