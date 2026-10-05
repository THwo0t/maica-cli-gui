# v0.16.4 - Draft-safe voice controls (preview)

- Typed, image and proactive-topic requests cancel an active single-shot microphone
  session before reaching the Engine, avoiding capture of the generated reply.
- A recognized phrase waiting for an interrupted turn is sent only if that exact
  draft is still present and no attachment is loading or selected. User changes
  pause voice conversation and remain editable; queued sends stop at shutdown.
- Windows Speech now shares the owned cancellation contract. Cancel terminates its
  recognizer without waiting on the Qt thread; the worker reaps that process, with
  bounded kill fallback. Finish cannot recover an incomplete Windows phrase and
  reports this limitation rather than inventing successful recognition.
- Cross-platform smoke checks no longer invoke native Windows capture or speech.
  All automated voice/process tests remain synthetic and microphone/speaker-free.

## Validation and boundaries

Eleven new regressions extend the voice input suite to 21 cases. They cover all
request kinds, unchanged/edited/attached/cleared drafts, shutdown, pre-cancellation,
UTF-8 Windows output, late cancellation, termination, timeout cleanup and redaction.
Repeat clean-copy/committed suites, offscreen startup, UTF-8, whitespace, pinned
resources and source/package audits before publication.

No extra button, dependency, provider call, privilege, database migration, real
memory edit or Live2D integration. Native Windows recognition/real-device silence
and cloud latency remain unverified. This is a source preview, not hardware
acceptance or a Windows binary. Roll back code with `v0.16.3`.

## Post-publication CI status

The uploaded source asset is verified against its local SHA-256. GitHub run
`37329674977` passed Python 3.13 and Windows packaging, but Python 3.14 timed out
waiting for the GUI's initialization/history in `test_presentation.py`. This
preview is not fully CI-accepted; v0.16.5 scopes the startup handoff repair.
