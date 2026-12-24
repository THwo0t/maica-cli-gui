# -*- coding: utf-8 -*-
"""Screen vision: capture the active window and describe it with a vision model.

Privacy notes: this is off by default, captures only the *active window* (not
the whole screen where the platform allows), and the image is sent to a vision
model in the cloud. Use only with explicit opt-in.

Capture is platform-aware and dependency-free (OS-native tools only):
- Linux/KDE Wayland: Spectacle or GNOME active-window mode. No fullscreen fallback.
- macOS: AppleScript front-window bounds + ``screencapture -R`` (needs Accessibility
  + Screen Recording permission; fails closed if window bounds are unavailable).
- Windows: a PowerShell + Win32 ``GetForegroundWindow`` + ``CopyFromScreen`` capture.
Unknown platforms return None so the tool reports "not available yet".
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from client import OpenAICompatibleClient
from runtime_events import TurnCancelled
from text_utils import config_secrets, redact_secret

DEFAULT_VISION_MODEL = "qwen/qwen3.6-flash"
DEFAULT_PROMPT = (
    "In one short, casual sentence, describe what the user seems to be doing in this window — "
    "like a girlfriend glancing over your shoulder. Do not quote private text verbatim."
)


def _run(cmd: list[str], timeout: int = 12) -> None:
    subprocess.run(cmd, timeout=timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def _capture_linux(out: Path) -> bool:
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    if "KDE" in desktop and shutil.which("spectacle"):
        _run(["spectacle", "-a", "-b", "-n", "-o", str(out)])  # active window, background
    elif shutil.which("gnome-screenshot"):
        _run(["gnome-screenshot", "-w", "-f", str(out)])  # active window
    else:
        return False
    return out.exists()


def _capture_macos(out: Path) -> bool:
    # Front window bounds via AppleScript (needs Accessibility permission), then
    # Missing window bounds never authorize a fullscreen capture.
    script = (
        'tell application "System Events" to tell '
        '(first application process whose frontmost is true) to get {position, size} of front window'
    )
    rect: list[int] = []
    try:
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=8)
        rect = [int(float(part)) for part in result.stdout.replace(",", " ").split()]
    except Exception:
        rect = []
    if len(rect) == 4 and rect[2] > 0 and rect[3] > 0:
        _run(["screencapture", "-R", f"{rect[0]},{rect[1]},{rect[2]},{rect[3]}", "-o", "-x", str(out)])
    else:
        return False
    return out.exists()


_WINDOWS_CAPTURE_PS = r"""
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @"
using System;using System.Runtime.InteropServices;
public class Win {
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
 public struct RECT { public int L; public int T; public int R; public int B; }
}
"@
$h = [Win]::GetForegroundWindow()
$r = New-Object Win+RECT
[void][Win]::GetWindowRect($h, [ref]$r)
$w = $r.R - $r.L; $ht = $r.B - $r.T
if ($w -le 0 -or $ht -le 0) { exit 1 }
$bmp = New-Object System.Drawing.Bitmap $w, $ht
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($r.L, $r.T, 0, 0, $bmp.Size)
$bmp.Save('__OUT__', [System.Drawing.Imaging.ImageFormat]::Png)
"""


def _capture_windows(out: Path) -> bool:
    script = _WINDOWS_CAPTURE_PS.replace("__OUT__", str(out).replace("'", "''"))
    fd, name = tempfile.mkstemp(prefix='maica-vision-', suffix='.ps1')
    ps1 = Path(name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(script)
        _run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)])
    finally:
        try:
            ps1.unlink()
        except Exception:
            pass
    return out.exists()


def capture_active_window(out_path: str | Path | None = None) -> Path | None:
    if out_path:
        out = Path(out_path)
        if out.exists() or out.is_symlink():
            raise ValueError('Screen capture output must be a new path')
    else:
        fd, name = tempfile.mkstemp(prefix='maica-vision-', suffix='.png')
        os.close(fd)
        out = Path(name)
    try:
        if sys.platform.startswith("linux"):
            ok = _capture_linux(out)
        elif sys.platform == "darwin":
            ok = _capture_macos(out)
        elif sys.platform == "win32":
            ok = _capture_windows(out)
        else:
            ok = False
    except Exception:
        ok = False
    if ok and out.exists() and out.stat().st_size > 0:
        return out
    out.unlink(missing_ok=True)
    return None


def vision_provider(config: dict[str, Any]) -> dict[str, Any]:
    """Resolve the vision model endpoint, defaulting to the agent (OpenRouter) provider."""
    return {
        "api_base": config.get("vision_api_base") or config.get("agent_api_base") or config.get("api_base"),
        "api_key": config.get("vision_api_key") or config.get("agent_api_key") or config.get("api_key"),
        "model": config.get("vision_model") or DEFAULT_VISION_MODEL,
    }


def describe_screen(config: dict[str, Any], prompt: str | None = None, cancel_token: Any | None = None) -> dict[str, Any]:
    image = capture_active_window()
    if image is None:
        return {"ok": False, "error": "screen capture is not available on this platform/session yet"}
    try:
        data = image.read_bytes()
    finally:
        try:
            image.unlink()
        except Exception:
            pass
    provider = vision_provider(config)
    same_as_main = (not provider.get("api_base")) or (provider.get("api_base") == config.get("api_base"))
    api_key = str(provider.get("api_key") or "").strip()
    if not api_key and same_as_main:
        api_key = str(os.environ.get("MAICA_CLI_API_KEY") or "").strip()
    if not api_key and bool(config.get("api_key_required", True)):
        return {"ok": False, "error": "no vision API key configured"}
    b64 = base64.b64encode(data).decode("ascii")
    client = OpenAICompatibleClient({**config, **provider, "api_key": api_key,
                                     "_allow_env_api_key": same_as_main, "streaming_enabled": False})
    client.set_cancel_token(cancel_token)
    messages = [{
        "role": "user",
        "content": [
            {"type": "text", "text": prompt or DEFAULT_PROMPT},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}},
        ],
    }]
    try:
        out = client.chat_with_usage(messages, overrides={"max_tokens": int(config.get("vision_max_tokens", 300))})
        return {"ok": True, "description": str(out.get("content") or "").strip()}
    except TurnCancelled:
        raise
    except Exception as exc:
        return {"ok": False, "error": redact_secret(str(exc), *config_secrets(config), api_key)}
