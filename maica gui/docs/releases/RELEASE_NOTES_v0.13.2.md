# v0.13.2 - Atomic data management and explicit upgrades

## Changes
- Per-thread SQLite connections, serialized writes and nested transactions with rollback.
- Schema 5 adds database identity, revisions, import provenance and maintenance state.
- Ordered migrations require explicit approval and a verified pre-upgrade backup.
- Future schemas are rejected, never downgraded; read-only inspections do not migrate.
- GUI imports now require a validated preview, with record/change counts. Merge
  preserves profile values by default. Replacement requires password verification,
  an acknowledgement and a separate confirmation.
- Package and database fingerprints prevent importing against a stale preview.
- Import is atomic and repeatable. Source IDs are mapped to local IDs; translation
  hashes must match the current source record. Missing/deleted records cannot adopt
  stale translations. Changed records produce conflicts rather than duplicates.
- Foreign summaries retain provenance but cannot advance local summary progress.
- Exports use a consistent SQLite read snapshot and table-wise UTF-8 JSONL. Internal
  maintenance state, credentials, models, logs, FAISS and TTS cache are excluded.

## Compatibility and rollback
- Existing schema 4 databases are not upgraded during development. At runtime,
  approve the GUI prompt or explicitly use the CLI `--migrate-db` option.
- Maximum package expansion: 512 MiB; maximum record: 1 MiB; fixed member allowlist.
- Legacy v1 packages remain readable with a 32 MiB limit on their single JSON
  payload to bound memory usage. Larger legacy packages need offline conversion;
  no automatic modification of an old package is performed.
- Roll back code using Git tags and data using the verified pre-upgrade backup.
  Older code is not guaranteed compatible with schema 5.

## Validation scope
- Synthetic transaction, migration, import/export and Qt preview regressions.
- Existing security tests, clean-copy smoke suite, UTF-8 syntax and release audit.
- Development uses temporary databases and simulated credentials only.
- Real account API calls, playback, Live2D, Windows and Python 3.13 are not part
  of this release's local validation. Local Python is 3.14.7.
