# v0.16.12 - Retire speech before handoff (preview)

- Retire the completed speech session and finalize its timing before notifying
  observers. Immediate next-turn callbacks cannot turn successful completion
  into cancellation or produce an invalid duplicate timing signal.
- Cancel synthesis, stop old output and release owned audio before cancellation
  notifications. New output started by those callbacks is not stopped afterward.
- Recheck generation when replacement/final correction resumes after callbacks;
  a newer turn or closed controller cannot be overwritten or revived.
- Commit audio-segment progress before its completion event. Stop old failure
  delivery and playback scheduling when session ownership changes.
- Preserve queued ordering, late-result rejection, streamed/final cleanup,
  bilingual decisions, PCM/file providers and current controls. No new module,
  option, dependency, schema change or original Live2D work.

## Validation and boundaries

Nine new synthetic handoff checks run against the old runtime: eight reproduce
failures (six failed assertions and two errors), and one verifies the existing
normal three-turn queue order. The final-correction/close regression reproduces
an attempt to schedule synthesis after executor shutdown. All 32 speech-integrity
checks, 15 PCM checks and six timing checks pass after the repair.

The full clean-copy and committed-snapshot regression/smoke suites, isolated
startup, UTF-8/compilation/JSON/diff checks, public resource/credential audits and
exact-revision Linux/Windows CI remain publication gates. Final outcomes and the
source asset digest belong in the Release body/publication receipt.

All tests use temporary files and fake output, not a microphone, private memory
or chat/voice provider. Synthetic/CI evidence does not establish native acoustic,
real-service timing or input-method acceptance. Model authoring remains paused.

This is a source preview, not a Windows installer. It excludes private settings,
databases/WAL/SHM, backups/logs, voice caches, models and Cubism Core. Roll back code
to `v0.16.11`; no database migration is required.
