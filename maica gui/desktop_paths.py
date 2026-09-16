"""Allow GUI modules to be imported independently in source and frozen builds."""
from pathlib import Path
import sys

_root = Path(sys._MEIPASS) if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1]
_cli = str(_root / 'maica cli')
if _cli not in sys.path:
    sys.path.insert(0, _cli)
from app_paths import ROOT_DIR, GUI_DIR, CLI_DIR, STATE_DIR, FROZEN
