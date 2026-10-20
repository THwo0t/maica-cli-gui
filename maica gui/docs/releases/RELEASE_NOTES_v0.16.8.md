# v0.16.8 - Dictation without lost composition (preview)

- Reproduce and fix completed recognition replacing the editor document while
  Chinese preedit is pending. The draft, cursor and preedit now remain untouched;
  completed text is held locally and automatic turn-taking pauses.
- Conditional Insert / Discard actions live in the existing Voice menu, with a
  compact waiting status. No new permanent button, configuration or timer.
- Insertion requires enabled, committed input. It appends text as an undoable
  draft edit without sending, starting capture or forcing a candidate commit.
  Committing an IME candidate does not insert the held text automatically.
- Ordinary dictation preserves typed whitespace and previous undo history.
  Empty results do not replace the document or send a draft.
- New capture waits for review; voice resumption and idle topics respect pending
  composition and held text. The topic-hint path does not clear unfinished input.
  Manual Insert / Discard count as activity, avoiding immediate idle chatter.
- Escape preserves held completed dictation; Discard and window close clear it.
  Held text is not written to configuration, logs, memories or a database.

## Validation and boundaries

The complete clean-copy regression/smoke suite, all 41 recognition/draft and 26
presentation tests, isolated offscreen launcher, 197-resource manifest and
323-file working source audit pass. Publication also requires committed-snapshot
regressions and exact-revision CI. Final outcomes, revision and uploaded asset
digest are recorded in the Release body/publication receipt.

Synthetic Qt input-method events, mocked recognition and temporary state are not
native fcitx/IBus, microphone, real-provider latency, acoustic output or Windows
hardware acceptance. No real recording or voice-provider request is started by
development tests. No private configuration/database/memory, dependency, schema,
runtime module or original Live2D authoring/activation changes.

This is an audited source preview, not a native Windows installer. Roll back code
with `v0.16.7`; no database migration is required.
