# v0.20.8 local preview - A spoken question when we return

The existing saved-thread shelf gains a compact Dictate question / Finish /
Insert control. Use the existing recognizer, review the question, then explicitly
Continue with Monika. Saved originals, notes and attributed shared work are not
edited or sent to STT. No new panel, activity, provider, recorder or schema.

Delivery belongs to the selected saved context. Source/title/note/thread changes,
hide/Escape, cancellation and shutdown retire old capture; late results cannot
insert into another question. Complete canonical text and undo remain editable;
the existing 1200-character invitation limit rejects rather than trims. Pending
IME/changed drafts require explicit insertion/discard. Save/delete/Continue wait
for that review. Global Finish names the saved-thread question, and existing
narration takeover and local music intent remain unchanged.

Before extending voice, the unchanged v0.20.7 implementation passed four actual
shared-work repeat-use journeys: two languages at normal/2x, three fresh windows
per journey, same-UUID update/reopen and exact UTF-8 export, one fake model call
per journey. This found no preservation blocker and did not cause a repair-only
version. Initial harness errors are separate from runtime evidence.

Ten new synthetic tests cover explicit capture, pending IME/undo, identity,
late results, lifecycle, retry/music focus, lengths and owned bilingual creative
continuation through the actual worker/Engine. Real temporary preview/replace/
reload also covers changed UUIDs and identical words/UUIDs under a new database
epoch. Its first run exposed pending dictation blocking post-import refresh;
successful import now invalidates the old recipient before loading the shelf.
If loading fails, recording/Continue stay unavailable until a successful owned
reload; the typed question survives. Ordinary hide does not invalidate storage.
Finish clean-copy/exact-commit
regression, visual/source/resource audits and independent rollback restore before
sealing `build/checkpoints/v0.20.8-local/ACCEPTANCE.json`. Native microphone,
speaker, provider timing and physical IME remain unverified. No remote push/tag/
Release, private-state changes or paused original Live2D work.
