# MAICA v0.22.2 Release Notes

Engine, sandbox, data-integrity, `.gitignore`, and desktop pet stability fixes
built on top of `v0.22.1`. Live2D `.p2lrt` assets from `v0.22.0` remain unchanged.

## Highlights

- **Secret & SQLite state hygiene**: root `.gitignore` and
  `maica cli/.gitignore` now exclude `*.db-wal`, `*.db-shm`, `*.db-journal`,
  `config.json.tmp`, `config.json.broken-*`, and pet temp JSON files.
- **Linux `bwrap` isolation fix**: `sandbox.py` mirrors host `/lib` and `/lib64`
  layouts (fixing `lib64 -> usr/lib64` distros such as Gentoo, Fedora, and
  Ubuntu 24.04+), fixes the `_STATUS` cache sentinel at low monotonic uptime,
  handles invalid roots inside `permission_info()`, and mounts only the single
  read-only allowlist directory required by each `invoke()` call.
- **Provider key isolation & cancellation**: `OpenAICompatibleClient` prefers
  explicit `config["api_key"]` over `MAICA_CLI_API_KEY`, respects
  `_allow_env_api_key=False` for split agent and distinct vision endpoints,
  redacts `MAICA_CLI_API_KEY` through `config_secrets()`, and guards malformed
  completion payloads. `screen_vision.py` supports keyless local endpoints,
  propagates `TurnCancelled`, and escapes PowerShell paths with single quotes.
  `engine.py` defaults `resolve_llm_provider` to `'unified'`, propagates
  `TurnCancelled` out of metadata extraction and language rewrite, uses
  `max(700, max_tokens)` for rewrites, and records the actual agent model in
  `token_usage`.
- **SQLite connection cleanup**: `DatabaseRuntime` prunes exited threads'
  connections on access and exposes `close_current_thread()`, called in
  `GuiEngineWorker._run_request()` cleanup.
- **Response parsing & formatting**: `parse_assistant_response()` no longer
  scrapes inline JSON out of prose and preserves fallback markers when JSON text
  is empty. `limit_dialogue_sentences()` preserves spaces/newlines and avoids
  splitting ellipses, decimals/versions, filenames, and common abbreviations.
- **Context, topics, data portability, and config safety**: `mfocus.py` keeps
  headers adjacent to their sections and labels translated facts/summaries
  accurately; `spire_topics.py` adds English topic pools and honors `0`/`0.0`;
  `context_translation.py` caches under resolved `source_id`; `style.py` always
  closes `StyleStore`; `image_attachments.py` normalizes locale codes;
  `eval/run_eval.py` disables agent/file/vision tools; `store.py` rejects
  non-finite affection values, refreshes row `language` on edits, and
  invalidates revisions on clears; `data_portability.py` bounds ZIP member reads,
  validates legacy JSON dict shape, and clears `token_usage` on replace;
  `config_io.py` deep-copies defaults, quarantines non-dict JSON, and creates
  parent directories on save.
- **Desktop pet & IPC**: `pet_link.py` clears `expected_turn` on disconnect and
  emits `connected_changed` while resetting `enabled` on errors/disconnects.
  `monika_pet.py` restarts animation/logic timers when reopened, persists window
  position, fixes double-click overwrite and drag state resets, wraps bubbles
  with `QFontMetrics` (handling `\n`, CJK width, and height caps), ensures save
  directories exist, and exits cleanly when no tray icon is visible.

## Verification Status

- Verified offline/offscreen (`QT_QPA_PLATFORM=offscreen`) with temporary state
  directories and isolated `MAICA_AUDIT_DIR`; no foreground windows were opened.
- Real host Linux bubblewrap isolation tests run against `/usr/bin/bwrap`.
- Not performed in this increment: native desktop visual/tray interaction
  acceptance, real microphone/audio playback, or paid cloud API calls.
