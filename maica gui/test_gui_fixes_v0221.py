# -*- coding: utf-8 -*-
"""Offscreen regressions for v0.22.1 GUI occlusion, readability, and interaction fixes."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
GUI_DIR = ROOT / 'maica gui'
CLI_DIR = ROOT / 'maica cli'
for _entry in (str(GUI_DIR), str(CLI_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from PySide6.QtCore import Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from avatar_controller import AvatarController
from avatar_mapping import load_avatar_mapping
from config_defaults import DEFAULT_CONFIG
from data_manager_dialog import DataManagerDialog
from gui_app import MainWindow
from gui_theme import atelier_style_sheet
from live2d_model import builtin_live2d_model_path
from runtime_settings import merge_runtime_config
from settings_dialog import SettingsDialog
from table_desk import TableDeskDialog

APP = QApplication.instance() or QApplication([])


def _hex_lum(color: str) -> float:
    color = color.lstrip('#')
    rgb = [int(color[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(fg: str, bg: str) -> float:
    la, lb = _hex_lum(fg), _hex_lum(bg)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _rule_color(sheet: str, selector_substring: str, prop: str) -> str:
    matches = re.findall(r'([^{}]+)\{([^{}]+)\}', sheet)
    found = ''
    for sel, body in matches:
        if selector_substring in sel:
            m = re.search(rf'\b{prop}\s*:\s*(#[0-9a-fA-F]{{6}})', body)
            if m:
                found = m.group(1)
    return found


class GuiFixesV0221Tests(unittest.TestCase):
    def test_theme_contrast_classic_and_rose_gold(self) -> None:
        for night, classic in ((False, False), (True, False), (False, True), (True, True)):
            sheet = atelier_style_sheet(night=night, classic=classic)
            dlg_bg = _rule_color(sheet, 'QDialog {', 'background')
            dlg_fg = _rule_color(sheet, 'QDialog QLabel', 'color')
            if not dlg_bg:
                m = re.search(r'QDialog\s*\{[^}]*background:\s*(#[0-9a-fA-F]{6})', sheet)
                dlg_bg = m.group(1) if m else ''
            self.assertTrue(dlg_bg and dlg_fg, f'missing colors for night={night}, classic={classic}')
            self.assertGreaterEqual(
                _contrast(dlg_fg, dlg_bg), 4.5,
                f'low dialog contrast {dlg_fg} on {dlg_bg} (night={night}, classic={classic})',
            )
            dbg_fg = _rule_color(sheet, '#debugPanel', 'color')
            self.assertGreaterEqual(_contrast(dbg_fg, '#1a1019'), 4.5)
            ctx_fg = _rule_color(sheet, '#contextLabel', 'color')
            self.assertGreaterEqual(_contrast(ctx_fg, '#1a1019'), 4.5)
            title_fg = _rule_color(sheet, 'QDialog QLabel#sectionTitle', 'color')
            self.assertGreaterEqual(_contrast(title_fg, dlg_bg), 4.5)
            card_bg = '#36272f' if (night and not classic) else '#fff9f5'
            card_fg = _rule_color(sheet, 'QFrame#latestCard QLabel', 'color')
            self.assertGreaterEqual(_contrast(card_fg, card_bg), 4.5)

    def test_first_run_hidden_secret_updates_empty_slot_only(self) -> None:
        empty = {'api_key': ''}
        changed = merge_runtime_config(empty, {'api_key': '<hidden>'})
        self.assertEqual(empty['api_key'], '<hidden>')
        self.assertIn('api_key', changed)

        populated = {'api_key': 'sk-real-key'}
        changed2 = merge_runtime_config(populated, {'api_key': '<hidden>'})
        self.assertEqual(populated['api_key'], 'sk-real-key')
        self.assertNotIn('api_key', changed2)

    def test_custom_avatar_mapping_overrides_builtin_model_map(self) -> None:
        builtin = builtin_live2d_model_path()
        self.assertIsNotNone(builtin)
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / 'custom.json'
            custom.write_text(json.dumps({
                'version': 1,
                'emotions': {'shy': {'expressions': ['custom_shy'], 'parameters': {'ParamCheek': 0.99}}},
                'actions': {},
            }), encoding='utf-8')
            merged, sources = load_avatar_mapping(custom, builtin)
            self.assertEqual(merged['emotions']['shy']['expressions'], ['custom_shy'])
            self.assertEqual(merged['emotions']['shy']['parameters']['ParamCheek'], 0.99)
            self.assertEqual(Path(sources[-1]), custom.resolve())

    def test_default_config_includes_context_translation_enabled(self) -> None:
        self.assertIn('context_translation_enabled', DEFAULT_CONFIG)
        self.assertIs(DEFAULT_CONFIG['context_translation_enabled'], True)

    def test_settings_dialog_avatar_test_keeps_keys_for_apply(self) -> None:
        class Owner(QWidget):
            config_save_requested = Signal(dict)
            def __init__(self) -> None:
                super().__init__()
                self.current_config = dict(DEFAULT_CONFIG)
            def reconnect_avatar_backend(self, updates, force=False) -> None:
                self.current_config.update(updates)
            def avatar_status_text(self) -> str:
                return 'png'

        owner = Owner()
        saved: list[dict] = []
        owner.config_save_requested.connect(saved.append)
        dialog = SettingsDialog(owner)
        dialog.render(owner.current_config)
        tab_titles = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
        self.assertIn('Tools && Vision', tab_titles)
        self.assertIn('Presence && GUI', tab_titles)
        dialog.live2d_render_fps.setValue(30)
        dialog._test_avatar_connection()
        dialog.save()
        self.assertEqual(saved[-1].get('live2d_render_fps'), 30)
        dialog.close()
        owner.deleteLater()

    def test_data_manager_profile_save_only_emits_changed_nonempty_affection(self) -> None:
        class Owner(QWidget):
            profile_set_requested = Signal(str, str)
            summarize_memory_requested = Signal()
            def __init__(self) -> None:
                super().__init__()
                self.notices: list[str] = []
            def request_data_snapshot(self) -> None:
                pass
            def add_system_message(self, text: str) -> None:
                self.notices.append(text)

        owner = Owner()
        emitted: list[tuple[str, str]] = []
        owner.profile_set_requested.connect(lambda k, v: emitted.append((k, v)))
        dialog = DataManagerDialog(owner)
        dialog.render({'profile': {'player_name': 'Player', 'affection': '200'}, 'nicknames': ['Darling']})
        dialog.profile_inputs['affection'].setText('')
        dialog.profile_inputs['player_name'].setText('Alex')
        dialog.save_profile()
        self.assertEqual(emitted, [('player_name', 'Alex')])
        dialog.close()
        owner.deleteLater()

    def test_table_desk_exposes_discard_for_pending_dictation(self) -> None:
        desk = TableDeskDialog()
        discarded = []
        desk.discard_dictation_requested.connect(lambda: discarded.append(True))
        desk.set_dictation_phase('pending')
        self.assertTrue(desk.discard_dictation_action.isEnabled())
        self.assertIs(desk.dictate_button.menu(), desk.dictation_menu)
        desk.discard_dictation_action.trigger()
        self.assertEqual(discarded, [True])
        desk.set_dictation_phase('')
        self.assertIsNone(desk.dictate_button.menu())
        desk.close()

    def test_mainwindow_png_rescale_stream_clear_and_split_980x640(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / 'config.json'
            cfg.write_text(json.dumps(dict(
                DEFAULT_CONFIG, api_key_required=False, api_key='', tts_enabled=False, tts_provider='off',
                stt_provider='off', embedding_enabled=False, memory_embedding_enabled=False,
                embedding_service_enabled=False, jsonl_logs_enabled=False, auto_backup_enabled=False,
                gui_startup_greeting_enabled=False, gui_idle_spire_enabled=False, avatar_backend='png',
            )), encoding='utf-8')
            with patch('gui_app.GuiEngineWorker.initialize', autospec=True,
                       side_effect=lambda w: w.ready.emit({'ok': True, 'error': ''})), \
                 patch('gui_app.GuiEngineWorker.data_snapshot', autospec=True):
                win = MainWindow(config_path=cfg, db_path=Path(tmp) / 'test.db', safe_test_mode=True)
                win.show()
                APP.processEvents()
                # PNG refresh called instead of early-returning set_emotion
                win.avatar_controller.refresh = Mock()
                win._refresh_avatar_geometry()
                win.avatar_controller.refresh.assert_called_once()

                # Mid-stream clear does not crash subsequent deltas/finish
                win._handle_stream_started({'source': 'chat'})
                win.chat_log.clear()
                APP.processEvents()
                win._handle_stream_chunk('Hello after clear')
                win._finish_streaming_message('smile', '', final_text='Hello after clear')

                # toggle_tts keeps current_config in sync
                win.toggle_tts()
                self.assertIs(win.current_config['tts_enabled'], win.tts_enabled)

                # split mode at 980x640 keeps BOTH stage and history visible side-by-side
                win.runtime_settings.apply({'gui_layout_mode': 'split', 'gui_motion_level': 'off'})
                win.resize(980, 640)
                APP.processEvents()
                self.assertTrue(win.root_widget.stage.isVisible())
                self.assertTrue(win.root_widget.history_panel.isVisible())
                self.assertGreaterEqual(win.root_widget.stage.width(), 450)

                # short stage adapts latestCard height (no 60% occlusion)
                win.runtime_settings.apply({'gui_layout_mode': 'stage', 'show_debug': True})
                win.resize(980, 640)
                APP.processEvents()
                self.assertLessEqual(win.root_widget.latest.height(), 90)

                win.close()
                deadline = time.monotonic() + 5.0
                while win.thread.isRunning() and time.monotonic() < deadline:
                    QTest.qWait(20)
                self.assertFalse(win.thread.isRunning())
                win.deleteLater()
                APP.processEvents()


if __name__ == '__main__':
    unittest.main()
