# v0.20.5 local preview - Say what this song brings back

## Experience

- Listen together now has one compact Dictate thought / Finish control. Finish
  recognition, review/edit the words, then explicitly Share this thought.
- Recognition uses the existing configured STT (possibly cloud), after the
  user's click. A persistent disclosure distinguishes microphone audio from
  the song file, which is never sent to recognition or chat.
- An unchanged draft receives an appended, undoable phrase. Changed/composing
  drafts wait for Insert dictation or Discard waiting dictation in the arrow
  menu. Oversized recognition stays complete and editable, not silently trimmed.
- Changing song/title retires capture and pending insertion. Hide/Escape/close,
  settings cancellation, shutdown and late generations cannot deliver old
  words into a new context. Main drafts/images, shared writing and cups stay
  separate. Opening or dictating does not ask Monika, save a memory or change
  affection; ordinary chat rules apply only to an explicit Share.
- Music yields before capture; manual Stop music cancels playback intent. A
  paused manual reading retires on explicit dictation and does not restart.

## Implementation and verification

Reuses the shared DraftDictationController, the single voice input controller,
existing music focus and ordinary bilingual worker/Engine. No new recorder,
provider, dependency, schema, automatic invitation or permanent panel.

Thirteen bounded synthetic-provider/offscreen checks cover actual controls, no
partial/automatic sharing, other drafts and recipients, IME/changed drafts,
undo, pending discard, oversized words, source changes, close/cancel/settings,
late generations, failure, music intent, paused reading takeover and two
bilingual worker/Engine exchanges. The canonical note editor preserves NBSP,
CRLF, U+2028/U+2029 and non-BMP source through direct/pending insertion and
one-step undo/redo. Actual Share and direct-call limits use canonical 1600/1601
characters. A failed capture, cancellation, same-title playing song replacement
and successful retry keep old results/terminal events out of the new recipient.
Native microphone/speaker/provider timing
and native IME acceptance are separate and are not claimed.

Require clean-source and exact-commit regression/smoke, unchanged Web tests,
UTF-8/syntax/secrets/runtime-pin audits, compact normal/2x layouts and a restored
local public-development Git/source checkpoint. Exact SHA, counts and artifact
hashes belong in `build/checkpoints/v0.20.5-local/ACCEPTANCE.json` only after those
gates pass. No remote publication, real cloud/device operation, private config/
database/memory changes or original Live2D work. v0.20.4 rollback stays immutable.
Initial c6816df passed 482-case clean/exact regression but lacks these three raw
Unicode/retry checks. It is an intermediate rollback point, not final acceptance;
the follow-up final SHA must pass all 485 cases and the fixed-SHA history audit.
Targeted canonical/retry checks pass with explicit Python-thread yielding in the
offscreen wait helper and the same eight-second deadline. Owned successful worker
results, not merely cleared turn IDs, establish valid boundary shares. The initial
failed wait trace and comparative scheduling diagnostics remain checkpoint evidence;
no production database locking or turn guard was weakened to pass a test.

## Next review

This closes the existing listening activity's missing voice entry point, not a
reason to add more objects. Evaluate the complementary spoken question in Read
together next; reuse the same draft ownership and selected-source context rather
than a second recognizer or a new interface. Do not turn validation repairs into
the next product milestone.
