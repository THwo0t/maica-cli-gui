# v0.13.4 - Committed turns, effective cancellation and background summaries

## Changes
- GUI registers a turn ID before sending. Unexpected starts, reordered events,
  duplicate terminal states and old-generation results are rejected.
- Runtime callbacks are delivered in sequence. Each turn has one terminal event,
  and a fixed config/client snapshot prevents mixed-language or mixed-model turns.
- Dialogue messages, MTrigger state, usage, metadata and turn count commit in one
  transaction. Cancellation before commit rolls back all of them; after commit,
  Stop only stops playback. Completed tool effects retain their real host audit.
- Mutation guards reject cancelled context/cache writes. Data replacement or a
  memory revision change invalidates an in-flight reply before its commit.
- `dialogue.final` follows database commit and precedes summary/index scheduling.
  Optional local log failure does not turn a successfully saved reply into failure.
- Streaming checks completion markers/reason instead of saving a partial draft.
  Malformed streams, EOF and length truncation fail without automatic fallback.
  The GUI marks interrupted drafts as unsaved and stops pending speech.
- Summaries process contiguous batches after N completed turns. They run in an
  independent cancellable job, track successful progress only, reject changed
  source data, and never start on exit. Clearing history resets summary progress
  while retaining old summaries as archived text.
- Engine owns session start/end and periodic activity heartbeats for CLI and GUI.
- Affection uses separate positive/negative allowances, actual clamped deltas,
  once-per-date absence settlement and date/event-identity holiday rewards.

## Compatibility and limits
- No additional schema migration beyond v0.13.2.
- Compatible streaming providers must send `finish_reason=stop` and `[DONE]`.
  Non-stream replies also need an explicit successful completion reason.
- Audio already heard and file operations already executed cannot be undone.
  Detailed streaming speech/session/Live2D fixes remain scheduled for v0.13.5.
- Cancelling an established HTTP stream shuts down its socket; initial network
  connection establishment still relies on the configured transport timeout.
- Automatic summaries remain opt-in through the existing settings.

## Validation
- Added 22 synthetic lifecycle regressions: two rounds, staged cancellation,
  rollback, stale starts, malformed/truncated SSE, config snapshots, summary
  continuity and failure, session ownership and affection quotas.
- Existing 43 security/data/vector regressions and clean-copy Qt/smoke suite.
- Temporary stores, fake model responses and explicit network rejection in the
  new lifecycle tests. No private profile or account API was used.
- Python 3.14.7 on Arch. Real provider cancellation, live audio/model performance,
  Python 3.13 and Windows remain separate acceptance work.
