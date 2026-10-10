# v0.17.3 - A thread to return to (preview)

**Menu > Threads to return to** keeps a deliberately chosen question or passage
available for another day. Save the original and your note locally, then choose
Continue with Monika when you actually want a conversation. The same final reply
appears in both views, separate from the original. This is not automatic memory
harvesting, another summary system or a new database.

- Save, edit, close, reopen and confirm deletion. Closed threads remain readable;
  discussion resumes only from an open thread. No automatic closure after a reply.
- Read together's Keep passage prefills an unsaved thread from selected text.
  Saving does not upload it. Only deliberate continuation enters normal chat and
  memory behavior; existing tools retain their normal sandbox and authorization.
- Main drafts/images, IME, configured reply language and owned cancellation remain
  intact. An unsaved note is not discarded by reload, failure or stale responses.
- Reuse versioned profile JSON and transactions, stable item UUIDs and
  database identity/epoch/fingerprint checks. No schema migration or dependency.
- Existing portable packages include the shelf. Merge preserves local edits and
  adds new IDs, repeated import deduplicates, profile overwrite permits matching
  imported edits, and replacement restores the incoming collection. Preview
  reports thread-level changes. Capacity overflow aborts without partial import.
- Preview close stops its pending render timer and its resize filter no longer
  dereferences a scroll area during destruction. Standalone Qt test windows now
  have explicit cleanup; the Qt 6.12 shutdown failure reproduced in a disposable
  environment, without changing the user's installed Qt or weakening CI.

## Acceptance scenario

1. Keep a selected reading passage; inspect the original and save locally.
2. Restart, reopen the thread and explicitly continue in either reply language.
3. See separate new thoughts in both views, without losing a main draft/image.
4. Cancel a second discussion; the thread and current question remain available.
5. Close/reopen the thread and export/import using a temporary second profile.

## Validation and limits

Deterministic temporary-store and Qt-offscreen tests cover persistence, local
CRUD, concurrent/stale saves, limits, portable merge/duplicate/conflict/replace,
rollback, no automatic facts injection, IME, two consecutive fake replies,
reading prefill, idle suppression and owned stop. Clean-copy and exact committed
regressions, source/resource/secret audits and exact-revision CI remain publication
gates; verified outcomes belong in the Release receipt.

No unattended microphone, chat/voice provider or real-memory acceptance was
performed. Native desktop/input-method and provider/audio acceptance are separate.
The shelf is deliberately small: at most 50 threads. It is not an archive of every
conversation. Unsaved editor changes are session-local. Saving a thread is not
automatic factual-memory creation; explicitly discussing it uses ordinary chat.

Resetting profile/database removes the shelf. Existing memory-only clear does not.
No database schema upgrade is needed. Rollback tag: v0.17.2. Older importers may
skip the shelf, so keep the portable ZIP. Original Live2D authoring stays paused;
no models, Core, credentials, logs, private DBs or caches enter this source preview.
