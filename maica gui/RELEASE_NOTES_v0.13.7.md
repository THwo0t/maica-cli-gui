# v0.13.7 - Structure and native packaging preview

## Changes
- Split settings, data management, chat widgets, options and visual tokens out of
  the main window without changing the public GUI entry point. Existing imports
  remain compatible. CLI postprocessing, metadata fallback, compact debug and
  logging now reuse Engine helpers; logs share the same redaction path.
- Chat text and metadata explicitly use plain-text Qt labels. Model-produced HTML
  cannot be interpreted as local image/resource markup in the chat area.
- GUI close requests cooperatively cancel and await the request worker. No normal
  shutdown path terminates a QThread. New requests and late events are rejected
  once closing begins. Packaged service selection uses the native filename and
  fails explicitly if the service executable is missing.
- `maica cli/version.py` is the canonical desktop/CLI/diagnostic/package version.
  Source paths stay unchanged. Frozen packages separate bundled resources from
  writable state under XDG_DATA_HOME or LOCALAPPDATA. Runtime style lookup opens
  the public style database read-only. Pet state and TTS cache stay outside bundles.
- One maintained PyInstaller spec builds GUI plus service with both native dependency
  graphs. The PowerShell launcher delegates to the same Python builder, respects an
  active virtual environment and no longer installs packages or copies wildcard paths.
- Hash-pinned, reviewed public resource allowlist includes the style DB, native-language
  example banks, renderer, expression mapping and public PNG art. Private configuration,
  DB/WAL/SHM, backups, logs, vectors, model weights, Cubism Core and TTS cache are excluded.
- Packaging validates resources, audits output and boots a temporary-profile GUI.
  The service has an explicit no-weights dependency import check and a tested
  authenticated startup path. Reduced builds are explicitly `--without-vectors`.
- Source discovery checks all maintained Python/spec files instead of a hard-coded
  subset. Clean-copy regression tests work without private configuration. CI defines
  Python 3.13/3.14 Linux Qt tests and a separate Windows native packaging check.
- Added a reproducible synthetic performance baseline. A one-record edit re-encodes
  one record; index assembly remains linear. No unsupported Rust/performance claims.

## Validation boundary
- Local Python 3.14.7: 97 deterministic regressions plus clean-copy smoke tests,
  including offscreen GUI startup and cooperative shutdown. UTF-8, source credential
  scanning and whitespace checks pass. All development data is synthetic/temporary.
- Native Arch build: output audit, packaged GUI startup/shutdown, actual imports of
  torch/transformers/sentence-transformers/FAISS, CPU tensor execution and an
  authenticated service handshake against a temporary database passed.
- This is a **preview**, not complete real-world acceptance. Real Aliyun voice,
  microphone, VTS/Cubism model behavior, real embedding weights and live two-round
  API conversations were not tested in this stabilization run.
- CI being defined is not the same as CI passing. Windows binaries require a
  successful Windows run; a Linux build is never presented as Windows acceptance.
- No user database was migrated, imported, cleared or rebuilt. Schema 5 migrations
  still require explicit approval and verified backups. Roll back code by tag and
  use a corresponding verified database backup when the schema differs.
- Source archives are provided by GitHub; no models, Core or large binary bundle
  are uploaded automatically. Linux bundles built on Arch are host-specific previews,
  not a promise of compatibility with older distributions.

## Remaining acceptance
Record actual device/model tests before promoting the preview to stable. UI
appearance and Chinese IME still require a real desktop session. Performance
figures in PERFORMANCE_BASELINE.md do not measure network latency, real embedding
loading, large databases or a loaded Live2D/audio UI.
