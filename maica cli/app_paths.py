"""Separate read-only bundled resources from writable packaged user state."""
import os
from pathlib import Path
import sys

FROZEN = bool(getattr(sys, 'frozen', False))
if FROZEN:
    sys.dont_write_bytecode = True
ROOT_DIR = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parents[1]
CLI_DIR = ROOT_DIR / 'maica cli'
GUI_DIR = ROOT_DIR / 'maica gui'
if FROZEN:
    if sys.platform == 'win32':
        base = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local')))
    else:
        base = Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local' / 'share')))
    STATE_DIR = base / 'maica-cli-gui'
else:
    STATE_DIR = CLI_DIR
