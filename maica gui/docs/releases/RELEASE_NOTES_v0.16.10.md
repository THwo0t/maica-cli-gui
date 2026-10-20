# v0.16.10 - Owned PCM interruption (preview)

- Recheck synthesis errors and cancellation at the PCM drain boundary. A stream
  interrupted between checks must not emit successful playback completion.
- Associate each pump and play request with an output generation. Synchronous
  start/amplitude callbacks may stop or replace output; the invalidated pump
  returns without touching the newer stream or cleaned objects.
- A newer playback request made during the old output's zero-amplitude signal
  wins over the suspended replacement request. Ordinary completion continues to
  start the next ordered segment without resetting its timeline.
- No new control, runtime module, dependency, TTS configuration, dialogue change,
  database migration or original Live2D authoring/activation.

## Validation and boundaries

Six new synthetic regressions fail against the previous PCM implementation:
error/cancellation between pump checks, stop from start/amplitude callbacks,
replacement from a start callback, and replacement during the stop notification.
An additional positive regression verifies the normal completion-to-next-output
handoff. All checks use synthetic PCM, a fake sink and temporary state, not a
microphone, physical output device, private memories or a cloud provider.

The complete clean-copy suite, isolated launcher, UTF-8/compilation/diff checks,
resource and credential audits, committed-snapshot tests and exact-revision
Linux/Windows CI are publication gates. Final outcomes and the source-asset digest
are recorded in the Release body/publication receipt. Fake playback and offscreen
tests do not establish native device, real-provider or acoustic acceptance.

This is a source preview, not a native Windows installer. Private configurations,
databases/WAL/SHM, backups, logs, models, Cubism Core and voice caches are excluded.
Roll back code to `v0.16.9`; no database migration is required.
