# CLAUDE.md

This handoff records architecture and working agreements for coding agents in this repository. Development is currently led from the original Codex chat.

## Project

A local Monika desktop companion modeled on MAS (Monika After Story) and MAICA, rewritten in Python:

- `maica cli/`: the dialogue engine, plus a slash-command CLI that serves only as a debugger.
- `maica gui/`: the PySide6 desktop app.
- `monika desktop pet/`: a standalone pet that stays offline by default.

Chat runs against any OpenAI-compatible API (DeepSeek by default).

The version is defined only in `maica cli/version.py`. The root `README.md` is the product entry point; `maica gui/README.md` maps frontend modules. Version plans and release notes live under `maica gui/docs/plans/` and `maica gui/docs/releases/`; `maica gui/docs/CHANGELOG.md` indexes them. `maica gui/PRODUCT_ROADMAP.md` remains the stable current-roadmap entry, with previous long guides preserved under `maica gui/docs/history/`.

`.gitignore` is default-deny (`*`) with an explicit whitelist. A new top-level file must be whitelisted as `!name`, or Git ignores it.

These sibling directories are untracked upstream references or local artifacts. Do not edit them:

- `MAS/`, the Ren'Py game
- `MAICA/`, the official server
- `MAICA_ChatSubmod/` and `MAICA_Server_Submod/`
- `MAICA_ds_basis/`, the dataset
- `Qwen3-Embedding-0.6B/`
- `build/`

Source runs store private state inside `maica cli/` itself, because `app_paths.STATE_DIR` equals the CLI directory. That state is `config.json` (real API keys), `maica_cli.db`, `logs/` and `backups/`. Never read, print or modify these files; `config.example.json` is the public template. Packaged builds store state under `~/.local/share/maica-cli-gui` (or `%LOCALAPPDATA%`).

## Commands

Interpreter on this workstation: `~/.venvs/maica-cli-gui/bin/python` (Python 3.14). `run_gui.sh` chooses `$MAICA_PYTHON` first, then `./.venv`, then that venv.

```bash
# Full regression: copies maintained files to a temp dir and runs every test_*.py plus smoke_tests.py offscreen.
# --committed tests HEAD blobs instead of the worktree; CI runs it this way. v0.20.11 baseline: 539 registered cases, 537 passed and 2 Windows-only skips.
~/.venvs/maica-cli-gui/bin/python -B "maica gui/run_isolated_tests.py" --committed

# One file or one test. Tests are plain unittest scripts that set up sys.path and use temp state.
# MAICA_AUDIT_DIR keeps sandbox audit writes out of ~/.local/state/maica.
MAICA_AUDIT_DIR="$(mktemp -d)" QT_QPA_PLATFORM=offscreen ~/.venvs/maica-cli-gui/bin/python -B \
  "maica gui/test_packaging_structure.py" PackagingTests.test_package_manifest_is_current

# Live2D renderer page (CI uses Node 22)
cd "maica gui/live2d_web" && npm test        # node --test; `npm run build` = vite

# GUI launch modes
QT_QPA_PLATFORM=offscreen bash run_gui.sh --self-test   # temp config + DB; no API, mic or user data
bash run_gui.sh --safe-test-db                           # isolated DB in maica gui/.safe_test/, but still the real config/API key
bash run_gui.sh                                          # REAL config and database

python "maica cli/maica_cli.py"                 # debugger CLI; --migrate-db approves a schema upgrade
python "maica cli/eval/run_eval.py" --offline   # character-fidelity eval with fake engine and judge
python "maica gui/build_package.py" --check     # validate packaging inputs; drop --check to build via maica_gui.spec
```

No linter is configured. CI (`.github/workflows/ci.yml`) also runs `git diff --check`.

### Package manifest digests

`maica gui/package_manifest.json` pins about 210 public resources by SHA-256. These include almost every runtime `.py` in `maica cli/` and `maica gui/`; test and build tooling are excluded. If any pinned file changes, `test_package_manifest_is_current` fails.

After an intentional edit, refresh the changed entries from the repo root. Add new runtime modules and assets the same way:

```bash
~/.venvs/maica-cli-gui/bin/python - "maica cli/engine.py" "maica gui/gui_app.py" <<'EOF'
import json, sys
from pathlib import Path
sys.path.insert(0, 'maica gui')
from package_manifest import resource_digest
path = Path('maica gui/package_manifest.json')
manifest = json.loads(path.read_text(encoding='utf-8'))
for name in sys.argv[1:]:
    manifest['files'][name] = resource_digest(Path(name))
path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
EOF
```

## Architecture

### Process and thread layout

- **`gui_app.MainWindow`** (Qt main thread) owns layout and user actions only. It delegates to:
  - `DialogueEventController`: turn and sequence filtering.
  - `SpeechController` (`speech.py`): speech output.
  - `VoiceInputController` (`voice_input.py`): microphone input.
  - `AvatarController`: PNG, VTube Studio or embedded Live2D.
  - `PresentationController`: read-only scene and motion state.
  - `RuntimeSettingsController`: settings application.
- **`GuiEngineWorker`** (`engine_worker.py`) lives on a QThread. It owns the single `MaicaEngine`, runs one daemon thread per turn and allows one turn at a time. It re-emits engine events as Qt signals.
- **`MaicaEngine`** (`maica cli/engine.py`) is the only entry point that the CLI and GUI share. It exposes `chat()` (with `purpose='chat'|'creative'`) and `spire()` (a proactive topic).
- **Optional subprocesses**:
  - `embedding_service.py` keeps torch/FAISS out of the GUI process. It is loopback-only, uses per-instance auth and receives its credentials over stdin.
  - `file_worker.py` runs inside bubblewrap through `sandbox.py`. Without Linux and `bwrap`, file tools are disabled.

### One chat turn (`engine.py`)

1. **Isolation.** `@isolated_turn` (`turn_lifecycle.py`) serializes on `_turn_lock`. It copies the engine with a deep-copied config and a fresh API client, then snapshots `store.database_state()`.
2. **Prompt.** `mfocus.build_messages` assembles:
   - a short persona (`persona.py`)
   - language rules and the output-format instruction
   - MFocus context: SFE facts, time, session stats, summaries, today's events, and memories retrieved by vector or LIKE search
   - a response plan from `response_planner.py`: a keyword category sets mode, emotion and length, and `example_bank.py` supplies 0–3 references

   Context in the other language goes through one batched translation, cached in `translation_cache`. Assistant history in the wrong language is dropped.
3. **Model call** (`client.py`). A stream counts as complete only when it ends with `[DONE]` and `finish_reason=stop`. Otherwise it raises `IncompleteResponse` and nothing is saved. With `agent_tools_enabled`, the call runs as a bounded tool loop instead.
4. **Post-processing.** `response.py` parses a leading `[emotion]` marker or JSON. Two extra API calls can follow: metadata extraction when emotion is neutral, and a language rewrite on mismatch.
5. **Commit.** `_commit_reply` runs inside `runtime.commit_barrier()` and one store transaction. It writes the messages and token usage, applies MTrigger and counts the turn. It aborts if the database identity changed mid-turn, for example after an import or clear. `dialogue.final` is emitted only after commit and is the authoritative text; streamed `text.delta` is a disposable draft. Once committed, Stop can halt playback but cannot remove the turn.
6. **After commit.** The summary job (when enabled) and memory-index maintenance run in the background.

### Ownership invariant

The engine emits `RuntimeEvent` dicts with these fields: `turn_id`, `sequence`, `kind` and `payload`. The kinds are:

- `turn.started`
- `text.delta` and `dialogue.final`
- `emotion.changed` and `action.requested`
- `tool.started`, `tool.finished` and `tool.error`
- exactly one terminal event: `turn.finished`, `turn.failed` or `turn.cancelled`

Every asynchronous producer carries a turn id or generation, and late or out-of-order callbacks must be dropped. This covers turns, speech sessions, microphone sessions, dictation recipients and activity dialogs. Cancellation is cooperative: `CancellationToken.check()` runs at safe boundaries. Most tests from v0.16 onward pin these races, so new async work must follow the same pattern.

### Speech

- **TTS.** Streamed text passes through `speech_text.StreamingSpeechFilter`, which drops brackets, JSON and stage directions. `SentenceSegmenter` then splits it, at most 2 syntheses run concurrently, and segments play in order. When the final text differs from the streamed draft, synthesis restarts from the final text. `audio.amplitude` events drive lip-sync. Providers: Bailian CosyVoice (streaming PCM), Windows SAPI, and system `say`/`spd-say`.
- **STT.** `stt.py` and `streaming_stt.py` provide Bailian Paraformer realtime over WebSocket and Windows Speech. Linux `auto` resolves to off. Only one capture runs at a time, with a bounded queue.
- **Dictation.** Recognized text lands in a reviewable draft; `draft_dictation.py` routes it to activity recipients. Only the opt-in voice-conversation mode auto-sends.

### Activities (v0.17–v0.20)

Each activity is a dialog module opened from the menu. It sends through `MainWindow._request_turn(source, prompt)` and the one engine.

- **Writing desk and second-cup table:** these use `purpose='creative'`, with prompts in `creative_writing.py` and `table_scene.py`. That path skips MTrigger, turn counting and factual memory, so fiction never becomes biography.
- **Reading, listening, quiet company and return threads:** these wrap their content into an ordinary `chat` prompt.

### Data

- **SQLite runtime.** `store.py` and `database_runtime.py` use per-thread connections, one RLock per database path and nestable `transaction()` savepoints. `SCHEMA_VERSION` is 6; migrations are explicit steps in `Store.run_migrations`. An older populated database raises `MigrationRequired`, which needs user approval and a verified backup. A newer database raises `FutureSchemaError`.
- **Revisions.** SQLite triggers maintain `runtime_state.revision` and `memory_revision`. Clear, replace and import must also call `bump_revision(invalidate=True)`. This invalidates in-flight turns, summaries and vector indexes.
- **Vector indexes.** FAISS indexes are disposable generations; SQLite is authoritative (`memory_index.hydrate`).
- **Export and import.** `data_portability.py` builds bounded manifest-plus-JSONL packages and shows a preview before any import. A new table needs export and import support.

### Configuration and language

- **Defaults** live in `config_defaults.DEFAULT_CONFIG`.
- **GUI-editable keys** must appear in `engine_worker._UPDATABLE_FIELDS`, which drives both save and snapshot. A key that affects a live subsystem must also be in a key set in `runtime_settings.py` (SPEECH, AVATAR, STT or APPEARANCE), so Apply reconfigures only that controller.
- **Secrets.** Keys containing key, token, secret or password are redacted everywhere through `text_utils`.
- **Language.** `language` is `en` or `zh` and selects fully separate prompts, Example Banks (`maica cli/data/dialogue_examples_{en,zh,core}.jsonl`) and speech language. `language_runtime.py` holds the shared checks. UI text and docs are English.

## Working agreements

- UTF-8 only, never GBK. LF line endings, enforced by `.gitattributes`.
- Work in small numbered increments. Write the plan for each increment and get the user's confirmation before implementing it.
- For each increment: update `version.py`, the release notes, changelog and current roadmap; commit, then push the working branch to origin as an off-site backup. Ask before tagging, creating GitHub Releases or merging into master.
- Never record from the real microphone, play audio, or call paid providers (the chat API, Bailian TTS or STT) without explicit per-session approval from the user.
- Fake and offscreen tests are not native or provider acceptance. Report which kind was done.
- Original Live2D model authoring was paused after the user rejected the model's proportions. It consists of `maica gui/model_art/`, `maica gui/ORIGINAL_MODEL_PLAN.md` and branch `codex/live2d-checkpoint-2026-10-05`. The user wants to resume it as a collaboration, so agree on the approach with them before editing model assets. The embedded Live2D backend for user-supplied models stays supported.
- Keep one engine; new activities reuse it. Do not introduce Rust without measured CPU need.
