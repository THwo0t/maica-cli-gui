# v0.18.1 - Keep the original words (preview)

This bounded maintenance milestone fixes a blocking preservation defect in
**Menu > Read together > Write** and saved creative threads. No new activity,
Engine, dependency, model or migration step is added. The v0.18.0 tag is retained.

- Canonical NBSP, CRLF and Unicode line/paragraph separators survive proposal adoption,
  local saving, reopening, portable import and UTF-8 TXT export. Untouched Monika
  contributions are not marked edited. Local edits/undo/redo retain unchanged
  source spans, including repeated paragraphs and compound Qt edit blocks.
- Title/note-only changes do not re-encode attributed work. Strict validation
  still rejects disagreement between the saved text and structured author parts.
  Open shared page is local; only explicit Continue requests another contribution.
- Successful save/export callbacks compare the actual committed snapshot with
  the current work; a late result cannot mark newer edits preserved.
- Approved upgrades retain verified SQLite recovery copies under
  `backups/migrations/<old>-to-<new>/`, independently of rolling keep=8 backups.
  Integrity/schema checks, private new directories, rejected directory links,
  no-clobber publication and fsync precede migration. Publication failure stops
  the upgrade. Existing migration consent and transaction rules are unchanged.

## Data compatibility and rollback

Schema stays 6; this release does not rewrite existing prose or user databases.
An older populated database still requires explicit migration approval. Recovery
copies are local and excluded from source packages, Git and user-data exports.
Existing rolling copies are not retroactively converted into pinned copies.

Development tested only temporary databases; no user database was upgraded and
no actual user schema-5 recovery copy is claimed. Before an explicitly authorized
upgrade, confirm its recovery copy is verified. Returning to v0.18.0 keeps schema
6; returning to v0.17.3 also requires an authorized old-schema restore. A code
tag does not downgrade a database, and a portable ZIP is not a schema snapshot.

## Validation and limits

Fixed original NBSP/CRLF/U+2028/U+2029 fixtures cover save, ZIP export/import/dedup, a new
MainWindow, clean load/Save with the same ID, local Open shared page, exactly one
explicit creative continuation and actual TXT `read_bytes()` equality. Additional
fake/offscreen checks cover author/edit flags, selection, metadata-only changes,
undo/redo, repeated-paragraph edits, paste, strict mismatch rejection and late
callbacks. The real worker/dialog 50+1 replacement path includes one mixed-Unicode
creative item without consuming the main draft or unsaved shelf note.

Temporary schema-5 fixtures prove recovery after more than eight rolling backups,
no overwrite on name collision, and no migration on missing consent, publication,
fsync, integrity/schema or linked-directory failure. Clean-copy/exact-commit
regressions, UTF-8/secret/resource audits and exact-SHA CI are publication gates;
verified outcomes are recorded separately in the publication receipt.

No unattended microphone, native input-method/audio device, actual chat/TTS/STT
provider or Live2D authoring acceptance is claimed. This source preview contains
no private database/configuration, credentials, logs, backup, cache, model or
Cubism Core. Original Live2D authoring remains paused and independently preserved.
