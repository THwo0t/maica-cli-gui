# v0.18.0 - A shared page (preview)

**Menu > Read together > Write** makes a short poem or vignette with Monika.
Add an opening, deliberately invite a contribution or discuss a writing choice,
then adopt, revise or discard the separate proposal. No fixed line length,
grading, daily chores, affection gates or automatic adoption.

- Approved work retains You / Monika attribution, including an edited marker.
  Literary blank stanzas, indentation, brackets and ordinary "player" are preserved.
- Opening/editing/adopting is local. Only an explicit invitation calls the one
  existing Engine; main drafts, images and IME remain intact. Cancelled, failed,
  duplicate and late results do not become approved writing.
- Creative turns cannot run file tools, factual MTrigger, affection increments
  or factual summaries. They are retained with explicit fictional purpose and
  excluded from ordinary prompt history. Ordinary chat keeps its existing path.
- Keep for later deliberately saves an attributed creative return thread.
  Restore and continuation preserve purpose, authors and original text. Existing
  portable packages retain this structure without exporting credentials/caches.
- Make Pressed Page reuses editable PNG/UTF-8 export; actual export, not preview,
  preserves matching work. Read page is an explicit whole-page voice action.
  Reply language changes new proposals, not the user's original fragments.
- Work remains session-local until save/export. Reset/exit warns for unsaved work;
  hiding and reopening preserves it. Initial cap: 40 fragments / 2400 characters
  including attribution, aligned with current shelf/export; nothing is trimmed.
- A full 50-thread shelf now allows import preview to show replacement even if
  merge overflows. Merge remains rejected; replacement still needs the original
  password, explicit confirmation, current file/database state and verified backup.
  Reload detaches removed IDs while preserving unsaved shelf notes and main drafts.

## Data compatibility and rollback

Schema 6 adds `messages.purpose`, defaulting existing rows to chat. A populated
older database requires explicit upgrade approval and a verified SQLite backup.
No real database was opened/migrated during development tests. Keep the backup:
rolling code back to v0.17.3 does not downgrade schema 6. Restore the old-schema
backup under explicit user authorization rather than forcing old code to open it.
Saved-thread version 1 remains readable with optional creative fields; older
apps will reject creative items, so retain the new portable package as well.

## Validation scope

Temporary-state/fake-provider checks cover fiction/tool/memory/affection isolation,
normal chat after writing, summary progress, cancelled commits, literary text and
language rewrite, schema-5 migration consent/backups and creative portability.
Qt offscreen checks cover two invitations, explicit adoption/editing/discard,
late/failure ownership, IME, limits, unsaved exit/reset, narration reuse, saved-page
restoration and creative continuation. A 50+1 import fixture exercises worker
preview, selected-mode UI, rejected merge, wrong password, missing confirmation,
backup/file/state failures, successful replacement and draft-preserving reload.
Clean-copy/exact-commit suites, resource/secret audits and CI are publication
gates; verified results belong in the publication receipt.

No unattended microphone, real chat/TTS/STT API, audio-device or native input-method
acceptance was performed. This is a usable preview, not a claim about literary
quality or real voice acceptance. Original Live2D authoring remains paused and
independently preserved. No model/Core, private database, credential, logs or
cache is included. No new dependency, Rust or external service was introduced.
