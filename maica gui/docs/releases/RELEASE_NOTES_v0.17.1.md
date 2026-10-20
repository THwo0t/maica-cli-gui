# v0.17.1 - Hold to talk (preview)

- Hold **F8** in the focused main window, or enable **Voice > Hold-to-talk
  button** and press/release the existing Listen button. Release finishes the
  phrase; recognition stays in your draft until you choose Send. No global key
  hook or extra permanent button is added. Click-to-listen remains the default.
- A small input meter displays existing recognition levels during capture,
  without adding chat records or another polling/capture process.
- Beginning a held phrase interrupts old playback and exits automatic voice
  conversation. It preserves typed drafts, attachments and IME composition.
  The existing bounded timeout remains; silence finishing is overridden for the
  held session only, without changing saved microphone settings.
- Window deactivation, hiding, Esc and shutdown cancel owned held capture.
  Auto-repeat and old releases cannot restart or finish a newer recording.
  A quick release during connection does not later open microphone capture.
- Bundle reading handoff with this interaction: replacement speech retires the
  previous narration controls. Shared reading and normal speech use one Engine
  and the same voice controller. Original Live2D authoring remains paused.

## Acceptance scenario

1. Focus the main window with an optional typed draft already present.
2. Hold F8: old speech stops, capture status appears and the live meter responds.
3. Release: final recognition is appended; review it before pressing Send.
4. Repeat with the optional button mode. Switch windows during a hold to cancel.
5. Normal Listen/Finish and explicitly enabled voice conversation still work.

## Validation and limits

Gesture, repeat, release-outside, ownership, IME, dialog, draft, level and reading
handoff checks use fake capture/offscreen Qt. Held recognition uses a fake socket;
it checks session-local configuration and release-before-capture, not provider
latency. Full clean-copy/committed-snapshot suites, exact-commit CI, UTF-8/resource
and secret audits remain publication gates. Publication results are recorded in
the Release/receipt after verification.

No unattended test records audio or calls a voice/chat provider. Physical key
handling, native desktop visuals, actual microphone levels, cloud recognition and
audio interruption remain unverified. The Windows Speech compatibility adapter
cannot recover an incomplete phrase stopped on release; use Bailian for realtime
recognition. Local shortcuts can be reserved by a user's desktop; no global
override is attempted.

No dependency, database migration or saved-setting change is needed. Roll back
code to `v0.17.0`. Source previews exclude private configuration, memories, logs,
audio/model caches, original authoring and Cubism Core.
