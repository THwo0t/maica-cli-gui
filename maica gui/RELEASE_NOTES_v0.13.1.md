# v0.13.1 - Filesystem security and verified backups

## Changes
- Linux file tools run as fixed operations in a network-isolated bubblewrap
  worker. No shell, sudo, arbitrary Python, inherited credentials, or host HOME.
- Startup tests namespaces, no-new-privileges, dropped capabilities, and the
  cleaned environment. Unsupported or failed isolation disables file operations;
  chat, TTS, and the metadata-only filesystem permission report remain available.
- Directory-descriptor operations reject traversal, symlinks, hard-linked files,
  special files, unsafe backup targets, unknown arguments and oversized content.
  Writes use same-directory atomic replacement rather than truncating a target.
- Audit intents and results live outside the tool mounts in the host state
  directory. Audit failure before execution denies the operation. A failure after
  an operation is not a rollback; the durable intent record remains available.
- SQLite backup now uses a verified snapshot, including committed WAL content.
  Backup names are unique and retention always keeps the newly created snapshot.
- Shared credential redaction covers CLI settings, auxiliary provider errors,
  GUI diagnostics and logs. Tool traces retain status, not full private results.
- Active-window capture fails closed; it never falls back to a whole display.
- Release audits scan large files and reject SQLite sidecars and backups.

## Compatibility
- No database schema migration or personal data rewrite in this release.
- Linux requires working bubblewrap and /usr/bin/python3 for file tools. On
  Windows/macOS file operations are intentionally disabled until an equivalent
  system-isolation backend is implemented. There is no path-only fallback.
- Explicitly allowed external folders are read-only. Broad mounts exposing
  account/application data, symlinked directory ancestry, or the audit store
  are rejected. The GUI privacy panel displays effective availability.
- The host audit defaults to $XDG_STATE_HOME/maica/file-tools.jsonl, or
  ~/.local/state/maica/file-tools.jsonl. The model cannot change that destination.
- This is a boundary for registered model tools, not protection against a
  malicious host administrator or another process already controlling the user
  account. Authorized file text can still be sent to the configured chat API.
- No Live2D model, Cubism Core, private config, user database or cache is included.

## Validation
- Python 3.14.7 on Arch: 13 synthetic security regressions, including actual
  bubblewrap read/write, approved read-only access, and WAL snapshot recovery.
- Full smoke suite in a clean temporary source copy: fake engine turns, Qt
  offscreen GUI, speech pipeline, language routing, avatar helpers, and package
  checks. No personal config, memories or paid API calls used.
- Real microphone, paid TTS playback, real Live2D/VTS, Windows packaging and
  Python 3.13 were not exercised for this patch.

Run isolated validation with the project venv:

```sh
~/.venvs/maica-cli-gui/bin/python -B 'maica gui/run_isolated_tests.py'
```

Set MAICA_REQUIRE_OS_ISOLATION=1 to require working host isolation during the
security tests. A restricted development sandbox may legitimately block nested
namespaces; the application must still fail closed there.
