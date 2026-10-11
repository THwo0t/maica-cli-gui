# v0.20.6 local preview - A spoken question in the margin

## Experience

- Read together accepts a deliberately dictated question about the chosen
  passage. Finish, review/edit, then explicitly Ask Monika. No automatic chat.
- One compact Dictate question / Finish / Insert control reuses the existing
  recorder and draft recipient; Discard lives in its arrow menu. A persistent
  disclosure distinguishes configured STT (possibly cloud) from sending the
  selected document and reviewed question on Ask.
- Canonical questions retain NBSP, CRLF, Unicode separators, non-BMP characters
  and undo/redo. Oversized words remain editable; UI and direct discussion
  validate the complete 1200-character source without trimming it.
- Document generation, selection offsets/whole-text scope, title and Read/Write
  tab isolate recipients, even when two selected passages have identical words.
  Source changes discard stale capture/pending text, never the typed question.
- Hide/Escape/close, cancellation, settings and shutdown retire input ownership.
  Old results cannot reach another draft. Explicit dictation retires paused
  narration; music respects manual Stop and hidden-song intent.
- Input acquires audio focus before old narration is retired, so music cannot
  briefly resume between the paused narrator and the new microphone owner.

## Scope and gates

No new Engine, provider, recorder, dependency, permanent panel, dialogue mode,
memory schema or automatic factual memory. Existing writing, table, music and
main drafts/images remain separate. Ordinary chat applies only to an explicit
Ask. Source normalization in the existing reading document is unchanged; the
canonical editor preserves the question, not a newly promised document format.

Require targeted synthetic-provider controls/ownership/IME/Unicode/boundary and
bilingual worker/Engine tests; clean-copy and final exact-commit regression/smoke;
applicable unchanged Web tests; UTF-8/syntax/secrets/resource/diff checks and
normal/high-DPI layout inspection. Record final SHA, counts, independently
restored public Git bundle/source ZIP and fixed-SHA historical audit only after
their gates in `build/checkpoints/v0.20.6-local/ACCEPTANCE.json`.

Native microphone, provider timing, actual speaker and native IME acceptance
remain separate. No remote push/tag/Release, real recording, cloud/paid calls,
private state or paused Live2D work. v0.20.5 remains an immutable rollback.

Eleven targeted synthetic cases pass, including two bilingual actual
worker/Engine successes with complete leading/trailing question whitespace,
NBSP/CRLF/Unicode separators/non-BMP characters. Source identity uses actual
UTF-16 cursor ranges; repeated identical selected words at different offsets
remain separate. An initial combined narration/music test exposed the focus
handoff gap; keep its failed log, not only the passing follow-up. The complete
clean-copy and committed-snapshot gates still precede final acceptance.
