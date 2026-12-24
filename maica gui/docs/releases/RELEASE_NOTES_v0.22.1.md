# v0.22.1 - GUI occlusion, readability, and interaction fixes

Branch: `codex/v0.22.1-gui-debug` (from `codex/v0.22-live2d-p2lrt`, `91e913c`).

## Highlights

- **Avatar lifecycle and scaling**: `_refresh_avatar_geometry()` now calls
  `avatar_controller.refresh()` so PNG sprites rescale on startup, resize, and
  fallback; `MainWindow.__init__` starts with a lightweight PNG placeholder
  until `config_ready` arrives (eliminating double `QWebEngineView` startup);
  early commands in `live2d_web/src/main.js` are queued until async model load
  completes; `AvatarController.configure()` includes `vts_plugin_name` and
  `vts_plugin_developer` in its signature.
- **Theme contrast and readability**: Fixed `classic` theme dark-on-dark dialog
  labels/titles and white-on-white `setup_card` banner/buttons; fixed day
  `rose_gold` contrast on `#debugPanel` and `#contextLabel`; made important
  notice color theme-aware; kept user bubbles white-on-rose-gold.
- **Stage layout and occlusion**: Lowered side-by-side `split` threshold from
  `1100px` to `960px` so `980x640` shows both Monika and chat history; scaled
  `latestCard` height proportionally on short stages (`<= 85px` at `980x640`);
  fixed `toggle_history` animation state ordering.
- **Settings, streaming, and dictation**: Added `context_translation_enabled`
  to `DEFAULT_CONFIG`; allowed first-run empty secret slots to transition to
  `<hidden>` without overwriting real secrets; gave user-configured
  `live2d_expression_map_path` precedence over model-bundled
  `maica_avatar_map.json`; prevented mid-stream `chat_log.clear()` crashes;
  synced `toggle_tts()` with `current_config`; preserved tested avatar keys
  for `SettingsDialog.save()`; escaped `&&` in tab titles, widened Settings,
  gave `live2d_model_path` full width, cached refreshed audio devices, fixed
  fallback defaults, and moved `speech_pcm_streaming_enabled` next to TTS
  streaming; added pending dictation discard menu to `TableDeskDialog`; made
  `DataManagerDialog.save_profile()` emit only changed fields and skip empty
  affection.

## Verification status

- **Offscreen only (zero foreground windows)** in `~/.venvs/maica-cli-gui`
  (Python 3.14.7, PySide6 6.12.1, Node 24.14.1):
  - `maica gui/live2d_web`: `npm test` (29/29) and `npm run build`.
  - `test_gui_fixes_v0221.py` (8/8) and `test_presentation.py` (26/26).
  - Offscreen visual re-check confirmed PNG scaling, side-by-side `980x640`
    split, `classic` dialogs/`setup_card`, `SettingsDialog` Avatar tab, and
    `TableDeskDialog` dictation menu.
  - Full `run_isolated_tests.py --committed` on HEAD before pushing.
- **Next**: `v0.22.2` covers engine, sandbox, data-integrity, `.gitignore`,
  and desktop-pet fixes.
