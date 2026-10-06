# MAICA CLI GUI

A MAICA/MAS-inspired local desktop companion prototype.

Current preview: **v0.16.12 - Retire speech before handoff**. See
[`PRODUCT_ROADMAP.md`](maica%20gui/PRODUCT_ROADMAP.md) for the product milestones and
[`RELEASE_NOTES_v0.16.12.md`](maica%20gui/RELEASE_NOTES_v0.16.12.md) for completed
session retirement, cancellation cleanup and callback-safe next-turn playback. See
[`RELEASE_NOTES_v0.16.11.md`](maica%20gui/RELEASE_NOTES_v0.16.11.md) for consistent
final/streamed speech cleanup without reading action or code fragments. See
[`RELEASE_NOTES_v0.16.10.md`](maica%20gui/RELEASE_NOTES_v0.16.10.md) for cancellation,
producer failures and playback callback ownership. See
[`RELEASE_NOTES_v0.16.9.md`](maica%20gui/RELEASE_NOTES_v0.16.9.md) for viewport-fit
keepsakes and atomic export. See
[`RELEASE_NOTES_v0.16.8.md`](maica%20gui/RELEASE_NOTES_v0.16.8.md) for manual
dictation review and undoable insertion during input-method composition. See
[`RELEASE_NOTES_v0.16.7.md`](maica%20gui/RELEASE_NOTES_v0.16.7.md) for window-scoped
Esc interruption and IME-aware sending. See
[`RELEASE_NOTES_v0.16.6.md`](maica%20gui/RELEASE_NOTES_v0.16.6.md) for compact voice
phase feedback and explicit recording cancellation. See
[`RELEASE_NOTES_v0.16.5.md`](maica%20gui/RELEASE_NOTES_v0.16.5.md) for startup
ownership, persistent readiness and early-close checks. See
[`RELEASE_NOTES_v0.16.4.md`](maica%20gui/RELEASE_NOTES_v0.16.4.md) for microphone
cancellation and draft-safe sending. See
[`RELEASE_NOTES_v0.16.3.md`](maica%20gui/RELEASE_NOTES_v0.16.3.md) and
[`VOICE_ACCEPTANCE.md`](maica%20gui/VOICE_ACCEPTANCE.md) for stage timing and
reproducible acceptance. The preceding
[`v0.16.2`](maica%20gui/RELEASE_NOTES_v0.16.2.md) adds connection guidance,
microphone choices and selected-text keepsakes;
[`v0.16.1`](maica%20gui/RELEASE_NOTES_v0.16.1.md) adds bounded streaming PCM and
[`v0.16.0`](maica%20gui/RELEASE_NOTES_v0.16.0.md) adds duplex recognition and voice
turn-taking. Original Live2D authoring
is paused and preserved in a separate unfinished checkpoint release; it is not
enabled or bundled with this update. Previous image-message support is described in
[`RELEASE_NOTES_v0.14.1.md`](maica%20gui/RELEASE_NOTES_v0.14.1.md) for explicit
image uploads through the configured vision-capable chat API. See
[`RELEASE_NOTES_v0.14.0.md`](maica%20gui/RELEASE_NOTES_v0.14.0.md) and
[`ROSE_ATELIER_VALIDATION.md`](maica%20gui/ROSE_ATELIER_VALIDATION.md) for the new
character-first interface and its validation boundaries. See
[`STABILIZATION_PROGRESS.md`](maica%20gui/STABILIZATION_PROGRESS.md) for the
v0.13.1-v0.13.7 milestones and validation boundaries.

The project currently focuses on an independent PySide6 GUI. The CLI remains a
debugger and maintenance console. The GUI supports layered PNG, VTube Studio,
and an embedded Cubism 4 renderer; licensed Live2D models and Cubism Core are
provided by the user and are never bundled with a Release.

## Current Features

- OpenAI-compatible chat backend.
- Local image attachments with removable previews and DeepSeek Flash native vision.
- MAICA/MAS-style context planning, memory, profile, affection, facts, and events.
- Independent PySide6 GUI with live streaming display for compatible APIs.
- Layered PNG, VTube Studio, and embedded Cubism 4 avatar backends.
- Real Qt audio playback state and RMS-driven Live2D lip sync.
- Generation-safe runtime events, cancellation, and stale-result rejection.
- Rose Atelier Stage/Split layouts with expandable conversation history and a compact tool menu.
- Date/time, affection, relationship stage and event cards in Menu > Details.
- Auto/day/night/rain room scenes, subtle audio/emotion feedback and Classic classroom fallback.
- Aliyun Bailian CosyVoice TTS provider.
- Bounded streaming PCM playback before remote synthesis finishes, with file compatibility.
- Windows SAPI fallback TTS.
- Windows Speech Recognition STT MVP.
- Duplex Bailian Paraformer STT with interim text, phrase finishing and draft preservation.
- Opt-in voice conversation with playback-aware listening and microphone interruption.
- Compact connection guidance and explicitly refreshed microphone choices.
- Pressed Page: editable, locally exported passages selected from your conversation.
- GUI Data Manager for profile, memories, facts, import preview, export/import, and safe debug snapshots.
- GUI Settings for common non-secret options.
- GUI Diagnostics export for safe troubleshooting reports.
- GUI Debug panel for compact per-reply MFocus/Response Planner summaries.
- Optional out-of-process embedding service for GUI vector/RAG retrieval and memory-vector rebuilds.
- Startup greetings and event-aware context inspired by MAS daily behavior.
- CLI debugger for advanced maintenance.

## Run

### Linux / macOS

Use Python 3.13 or 3.14 in a virtual environment, then install the GUI requirements:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r "maica gui/requirements.txt"
bash run_gui.sh
```

The launcher prefers `MAICA_PYTHON`, the project's `.venv`, then the existing
`~/.venvs/maica-cli-gui` environment. It works from another directory and preserves
paths containing spaces. On this Arch workstation the existing environment is
Python 3.14.7; do not use a Windows interpreter from the mounted drive. A dependency
installation alone does not configure chat or voice credentials. Settings holds
those choices; microphone use requires an explicit Listen/Voice conversation action.

Linux needs PortAudio for microphone capture and PipeWire/PulseAudio for playback.
On Arch, install the `portaudio` system package if missing. Optional embedding/RAG
requirements are separate in `maica cli/requirements.txt`; they are not needed for
basic chat. No new Live2D model is required.

For a resource/startup check with temporary configuration and database, no API or
microphone activity:

```bash
QT_QPA_PLATFORM=offscreen bash run_gui.sh --self-test
```

### Windows

```powershell
.\run_gui.ps1
```

For isolated GUI testing without touching the real memory/profile database:

```powershell
.\run_gui_safe.ps1
```

If needed:

```powershell
py -3.13 "maica gui\gui_app.py"
```

## Configuration

Private runtime configuration lives in:

```text
maica cli/config.json
```

This file is ignored by Git. API keys, local databases, logs, model files,
runtime caches, and raw MAS assets are not committed.

Use:

```text
maica cli/config.example.json
```

as the public-safe template.

## Smoke Test

Run the clean-copy regression and smoke suite (no personal config or database):

```bash
python -B "maica gui/run_isolated_tests.py"
```

Before publishing a committed change, also use `--committed`. This mode tests
the Git HEAD blobs in a temporary directory, including Git-normalized line endings,
rather than trusting the local working copy. It never copies untracked user data.

On this Arch workstation, use `~/.venvs/maica-cli-gui/bin/python`. A virtual
environment is recommended on all platforms. The legacy smoke-only wrapper is:

```powershell
.\run_smoke_tests.ps1
```

The smoke test checks Python compilation, public JSON config validity, TTS text
cleaning, STT disabled-provider behavior, diagnostics, and GUI offscreen
startup. v0.11.1 also validates the Engine streaming path with a fake client.

The suite also launches the GUI once with an isolated safe test database under
`maica gui/.safe_test/` and runs a no-API fake-client chat through `MaicaEngine`
against a temporary database.

## Build Executable

Experimental Windows packaging support is available:

```powershell
.\build_gui_exe.ps1
```

Both platforms now use one build entry point:

```bash
python "maica gui/build_package.py" --check
python "maica gui/build_package.py"
```

Install PyInstaller and the selected runtime dependencies in the build environment
first; the script never installs software automatically. `maica_gui.spec` is the
only packaging definition, independent of the working directory. The reviewed
`package_manifest.json` pins each public resource by path and SHA-256. Source
changes require reviewing and updating affected digests. Unlisted personal files
are not copied. Build output in `dist/maica-gui/` is ignored by Git.

Manifest format 2 uses UTF-8 with CRLF normalized to LF for explicit text suffixes;
all other text characters and all binary bytes remain significant. Format 1 retains
its original raw-byte checks. This avoids platform-only checksum failures without
loosening the binary/style-database allowlist.

The default build includes the optional embedding dependencies in the **service**,
not the GUI process. `--without-vectors` explicitly produces a reduced package;
it is not evidence of a working packaged vector service. Both executables share
their collected native dependencies, rather than copying only an EXE.

The spec builds two executables: `maica-gui.exe` and
`maica-embedding-service.exe`. The second executable is used only when external
embedding service mode is enabled.

First-time PyInstaller builds can take several minutes because PySide6 analysis
is heavy. Generated output stays outside Git.

The build validates the allowlist, audits output, starts an isolated offscreen
GUI with a temporary database, and checks the service entry point. The public
`maica cli/data/style.db` is allowed only at its exact path with a reviewed hash;
private databases and WAL/SHM, backups, credentials, FAISS, models, Core, logs and
TTS caches are excluded. Pattern scanning is an additional check, not a proof
that arbitrary secrets can always be detected.

Source runs keep their existing data paths. Packaged runs use
`$XDG_DATA_HOME/maica-cli-gui` (default `~/.local/share/maica-cli-gui`) on Linux,
or `%LOCALAPPDATA%/maica-cli-gui` on Windows. Bundled resources are read-only;
configuration, SQLite, indexes and audio cache live in user state. No existing
personal data is moved or migrated automatically.

Windows binaries must be built/tested on Windows. Linux packaging on this Arch
host is not a portable Linux compatibility guarantee. CI defines Python 3.13/3.14
Linux regression and a native Windows package check; pending CI is not acceptance.

CI keeps the Linux jobs on `ubuntu-24.04` and pins the official checkout/Python/
Node actions to reviewed commit SHAs. Their internal Node 24 runtime is separate
from Node 22 used by the renderer tests. Checkout does not persist credentials,
automatic npm caching is disabled, and the workflow retains read-only repository
permissions. See `maica gui/PRODUCT_ROADMAP.md` for the upstream revision review.
This build-maintenance checkpoint does not change the desktop product version.

## Diagnostics

Create a local troubleshooting report without exposing API keys, memories, logs,
or database rows:

```powershell
python "maica gui\diagnostics.py"
```

The report includes Python, Git, module availability, key path checks, and a
safe configuration summary. Secret-like fields are reported only as present or
empty.

## GUI Background

The Settings dialog supports `auto`, `day`, `night`, and `rain` background
modes. `auto` follows local time; `rain` uses the runtime rain spaceroom asset.
The context strip also shows the active background mode and today's detected
events.

## GUI Vector Retrieval

The GUI can keep torch/sentence-transformers out of the Qt worker by using the
optional localhost embedding service:

```json
{
  "embedding_enabled": true,
  "embedding_service_enabled": true,
  "embedding_service_autostart": true,
  "embedding_service_port": 8766
}
```

When enabled, the GUI autostarts `maica cli/embedding_service.py` and Example
Bank retrieval calls the service instead of loading embeddings inside the GUI
process. If the service is unavailable or still cold-starting, chat falls back
to non-vector retrieval. Increase `embedding_service_timeout` if you prefer the
first vector request to wait for the local model to finish loading. When
`memory_vector_auto_rebuild` is enabled, memory edits mark the memory index
dirty and the GUI asks the service to rebuild it when possible.

## Releases

Each validated increment is tagged and published as a GitHub Release. Preview
releases explicitly list outstanding real-device/model/platform acceptance.
Do not treat a preview as a fully accepted stable restore point.

v0.13.2 introduced schema 5 with explicit migration approval and a verified backup
before a populated database upgrade. Development uses temporary data only. Restore
code using a Git tag and, when schema changed, restore the matching verified DB
backup too. Do not assume older code can safely write a newer database.

## Safety Notes

- Do not commit `config.json`, `maica_cli.db`, `logs/`, `.tts_cache/`, model
  directories, or raw MAS assets.
- GUI settings intentionally do not expose API keys.
- Debug exports hide secret-like config values, but may include local profile or
  memory content if you choose to export them.
