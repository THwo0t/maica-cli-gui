# -*- coding: utf-8 -*-
"""Regression checks for v0.22.3 repository hygiene, deduplication, and CRLF fixes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / 'maica cli'),
    str(ROOT / 'maica gui'),
    str(ROOT / 'monika desktop pet'),
]

from PySide6.QtWidgets import QApplication

APP = QApplication.instance() or QApplication([])


class ProjectHygieneTests(unittest.TestCase):
    def test_redundant_files_removed(self):
        self.assertFalse((ROOT / 'maica cli/data/dialogue_examples_maica_cleaned.jsonl').exists())
        self.assertFalse((ROOT / 'maica gui/avatar_driver.py').exists())
        self.assertFalse((ROOT / 'monika desktop pet/assets/runtime').exists())

    def test_legacy_cleaned_dataset_falls_back_to_zh(self):
        import embedding_index
        import example_bank

        rows = example_bank.load_dialogue_examples(['data/dialogue_examples_maica_cleaned.jsonl'])
        self.assertGreater(len(rows), 0)
        self.assertTrue(all(row.get('language') == 'zh' for row in rows[:20]))

        paths = embedding_index._example_paths({
            'language': 'zh',
            'example_bank_core_paths': [],
            'example_bank_paths': ['data/dialogue_examples_maica_cleaned.jsonl'],
        })
        self.assertEqual([path.name for path in paths], ['dialogue_examples_zh.jsonl'])
        self.assertTrue(paths[0].is_file())

    def test_pet_assets_loads_chibi_without_runtime_manifest(self):
        import monika_pet as pet

        assets = pet.PetAssets()
        for expr in pet.EXPRESSIONS:
            pix = assets.compose(expr)
            self.assertFalse(pix.isNull(), f'Null pixmap for expression: {expr}')

    def test_run_pet_sh_resolves_venv_and_is_executable(self):
        launcher = ROOT / 'monika desktop pet/run_pet.sh'
        text = launcher.read_text(encoding='utf-8')
        self.assertTrue(text.startswith('#!/usr/bin/env bash\n'))
        self.assertIn('MAICA_PYTHON', text)
        self.assertIn('.venvs/maica-cli-gui/bin/python', text)
        # run_isolated_tests.py --committed writes blobs with write_bytes(),
        # dropping POSIX mode bits in temp copies; verify the Git mode when in a repo.
        if (ROOT / '.git').exists():
            import subprocess
            entry = subprocess.check_output(
                ['git', 'ls-files', '-s', 'monika desktop pet/run_pet.sh'],
                cwd=ROOT, text=True,
            ).strip()
            self.assertTrue(entry.startswith('100755 '), f'Expected 100755 mode, got: {entry}')

    def test_inventory_and_audit_block_sidecars_and_temp_configs(self):
        from package_audit import is_blocked_path
        from source_inventory import is_maintained

        blocked = (
            'maica cli/maica_cli.db-journal',
            'maica cli/config.json.tmp',
            'maica cli/config.json.broken-20260101-000000',
            'monika desktop pet/pet_config.json.tmp',
            'monika desktop pet/pet_state.json.tmp',
        )
        for rel in blocked:
            self.assertFalse(is_maintained(rel), f'Should not be maintained: {rel}')

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in blocked:
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('x', encoding='utf-8')
                self.assertTrue(is_blocked_path(path, root), f'Should be blocked: {rel}')

    def test_config_example_has_bilingual_example_banks(self):
        cfg = json.loads((ROOT / 'maica cli/config.example.json').read_text(encoding='utf-8'))
        by_lang = cfg.get('example_bank_paths_by_language')
        self.assertIsInstance(by_lang, dict)
        for lang in ('en', 'zh'):
            entries = by_lang.get(lang) or []
            self.assertTrue(entries, f'Missing example_bank_paths_by_language[{lang}]')
            for rel in entries:
                self.assertTrue((ROOT / 'maica cli' / rel).is_file(), f'Missing file: {rel}')

    def test_normalized_inventory_and_manifest_files_use_lf(self):
        targets = (
            'maica gui asset inventory/category_summary.md',
            'maica gui asset inventory/representative_assets.md',
            'maica gui asset inventory/summary.json',
            'maica gui assets/copy_summary.json',
            'maica gui assets/runtime/manifest.json',
        )
        for rel in targets:
            path = ROOT / rel
            if path.is_file():
                self.assertNotIn(b'\r\n', path.read_bytes(), f'CRLF found in {rel}')


if __name__ == '__main__':
    unittest.main()
