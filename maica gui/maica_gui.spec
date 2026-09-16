# -*- mode: python ; coding: utf-8 -*-
"""The single packaging definition for both Windows and Linux builds."""
import os
from pathlib import Path
import sys

ROOT = Path(SPECPATH).resolve().parent
GUI = ROOT / 'maica gui'
CLI = ROOT / 'maica cli'
PET = ROOT / 'monika desktop pet'
sys.path[:0] = [str(GUI), str(CLI)]
from package_manifest import validate_manifest
from version import VERSION

paths = validate_manifest(ROOT)
datas = [(str(path), str(path.relative_to(ROOT).parent)) for path in paths]
datas.append((str(GUI / 'package_manifest.json'), 'maica gui'))
vector_modules = ['torch', 'transformers', 'sentence_transformers', 'faiss']
vectors = os.environ.get('MAICA_PACKAGE_VECTORS', '1') == '1'

gui = Analysis([str(GUI / 'gui_app.py')], pathex=[str(GUI), str(CLI), str(PET)],
    datas=datas, hiddenimports=['PySide6.QtMultimedia', 'PySide6.QtWebChannel',
    'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'monika_pet'],
    excludes=vector_modules)
service = Analysis([str(CLI / 'embedding_service.py')], pathex=[str(CLI)],
    hiddenimports=vector_modules if vectors else [],
    excludes=['PySide6', 'tkinter'] + ([] if vectors else vector_modules))
gui_exe = EXE(PYZ(gui.pure), gui.scripts, [], exclude_binaries=True,
    name='maica-gui', console=False, upx=False)
service_exe = EXE(PYZ(service.pure), service.scripts, [], exclude_binaries=True,
    name='maica-embedding-service', console=True, upx=False)
# Both dependency graphs belong in the same onedir tree. Copying only the
# service executable would silently lose its native embedding dependencies.
bundle = COLLECT(gui_exe, service_exe, gui.binaries, service.binaries,
    gui.datas, service.datas, name='maica-gui', strip=False, upx=False)
Path(bundle.name, 'VERSION').write_text(VERSION + '\n', encoding='utf-8')
