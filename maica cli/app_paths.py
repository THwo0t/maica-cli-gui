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
    state_override = os.environ.get('MAICA_STATE_DIR')
    if state_override:
        # Owned services receive one explicit state path, not the user's HOME.
        STATE_DIR = Path(state_override).resolve()
    else:
        if sys.platform == 'win32':
            configured = os.environ.get('LOCALAPPDATA')
            base = Path(configured) if configured else Path.home() / 'AppData' / 'Local'
        else:
            configured = os.environ.get('XDG_DATA_HOME')
            base = Path(configured) if configured else Path.home() / '.local' / 'share'
        STATE_DIR = base / 'maica-cli-gui'
else:
    STATE_DIR = CLI_DIR
