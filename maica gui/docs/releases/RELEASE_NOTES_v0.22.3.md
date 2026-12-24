# MAICA v0.22.3 Release Notes

Repository hygiene, redundant asset/dataset/module removal, CRLF normalization,
and launcher/audit hardening completing the `v0.22.1`–`v0.22.3` debug and
cleanup series. Live2D `.p2lrt` assets from `v0.22.0` remain unchanged.

## Highlights

- **Duplicate dataset removed (~993 KB)**: deleted
  `maica cli/data/dialogue_examples_maica_cleaned.jsonl` (all 991 Chinese
  `(user, assistant)` pairs already live in `dialogue_examples_zh.jsonl`).
  Updated `config_defaults.py`, `config.example.json` (also adding
  `example_bank_*_by_language` and fixing indentation), `embedding_index.py`,
  and `maica_dataset_cleaner.py`, while keeping transparent fallback from the old
  filename to `dialogue_examples_zh.jsonl` for existing user configs.
- **Duplicate desktop pet runtime assets removed (~5.6 MB)**: deleted 44 unused
  files under `monika desktop pet/assets/runtime/` duplicated from
  `maica gui assets/runtime/`. `PetAssets` in `monika_pet.py` now loads
  `assets/chibi/` directly without requiring a runtime manifest.
- **Dead code & unused imports cleaned**: removed unreferenced
  `maica gui/avatar_driver.py` and verified unused imports across 12 runtime
  modules while preserving compatibility re-exports.
- **Launcher, audit, and LF consistency**: `monika desktop pet/run_pet.sh` now
  matches `run_gui.sh` venv resolution; `source_inventory.py` and
  `package_audit.py` exclude/block `-journal`, `.broken-*`, and `*.json.tmp`;
  5 asset inventory/manifest files were normalized from CRLF to LF; and
  `.gitattributes` now enforces LF on `*.spec`, `*.sh`, `*.js`, `*.css`,
  `*.html`, and `*.yml`.
- **Manifest synced**: removed 46 deleted entries and refreshed SHA-256 digests
  in `maica gui/package_manifest.json`.

## Verification Status

- Verified offline/offscreen (`QT_QPA_PLATFORM=offscreen`) with temporary state
  and isolated `MAICA_AUDIT_DIR`; no foreground windows were opened.
- Verified manifest integrity (`validate_manifest`: 169 hash-pinned public
  resources) and `audit_runtime_files(ROOT)` (0 findings).
- Not performed in this increment: `build_package.py --check --without-vectors`
  (`PyInstaller` is not installed in `~/.venvs/maica-cli-gui`), native desktop
  visual/tray interaction acceptance, real microphone/audio playback, or paid
  cloud API calls.
