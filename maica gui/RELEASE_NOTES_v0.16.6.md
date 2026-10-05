# v0.16.6 - Clear voice handoffs (preview)

- Keep recognition phase and interim text in the owned microphone session.
  Finish is idempotent; delayed Connecting/Listening updates cannot regress a
  finalizing session, while its final transcript remains accepted.
- Reuse the compact voice status line for connection, listening, recognition,
  response generation, synthesis preparation, actual playback and opt-in resume.
  Partial text remains visibly a recognition preview, not a saved chat message.
- Only real audio-start events display Speaking. Old-turn audio completion does
  not clear current playback status; stop, replacement and output reconfiguration
  discard obsolete status. High-frequency amplitude does not rewrite the label.
- Applying an output-device/concurrency change that cancels active speech pauses
  voice conversation; it cannot stay enabled waiting for a cancelled completion.
- Cancel recording explicitly exits voice conversation and cancels its resume
  timer, without changing drafts or requesting a model reply. Closed windows
  ignore recognition/playback callbacks.
- Add deterministic phase, consecutive-session, cancellation, menu-routing,
  synthesis-versus-playback and shutdown regressions.

## Validation and boundaries

Thirty-one recognition/turn-taking tests include ten new regressions. A speech
identity check covers quiet output-device cancellation, and an offscreen menu
check covers explicit recording cancellation. The full clean-copy suite, isolated
offscreen startup/history/shutdown, UTF-8/diff checks, 197 pinned resources and
321-file source credential audit passed locally. Committed-snapshot tests and CI
remain publication gates; verified CI and asset results will be included in the
GitHub release notes. Native microphone, cloud-provider latency, acoustic
playback and Windows hardware remain unverified.

No added controls, runtime module or dependency; no microphone recording, real
speaker playback or voice-provider request during development. No private state,
database migration, model edit or Live2D activation. This is an audited source
preview, not hardware acceptance or a compiled Windows installer. Roll back code
with `v0.16.5`.
