# v0.16.7 - Intentional keyboard interruption (preview)

- Unmodified Esc in the companion window stops owned microphone recognition,
  automatic listening resumption, speech playback and the active response.
  Drafts, attachments and committed messages are not cleared or sent.
- Idle Escape creates no work. Modified Escape, IME preedit, popup menus and
  separate dialogs keep their native handling. There is no global hotkey.
- The existing Voice menu exposes the same stop action; the composer tooltip
  explains the keys without adding a permanent button.
- Ctrl+Enter and Send do not send an unfinished IME composition. Pending
  dictation auto-send also pauses if composition begins. The check reads Qt's
  actual layout rather than duplicating input-method state in another flag.
- Add offscreen owned-stop, draft/attachment preservation, IME send, popup/dialog,
  idle/modified/shutdown and pending-dictation regressions. Keyboard test windows
  use a fake initializer and never open their database or a provider session.

## Validation and boundaries

The full clean-copy regression/smoke suite, isolated offscreen launcher, all 22
presentation and 32 recognition tests, 197-resource manifest and 322-file working
source audit pass. Publication also requires committed-snapshot tests and the
existing GitHub CI gates. Final outcomes and the source asset digest are recorded
in the Release body.

Tests use synthetic Qt input-method events, fake providers and temporary state.
Native fcitx/IBus interaction, microphone, acoustic output, cloud latency and
Windows hardware remain unverified. No real recording or voice-provider request
was started during development. No private configuration/database/memory,
schema change, dependency, runtime module or Live2D authoring/activation.

This increment protects sending and interruption during composition. Preserving
preedit when a completed recognition result is inserted is a separate follow-up;
it is not claimed fixed by these keyboard tests.

This is an audited source preview, not a compiled Windows installer or device
acceptance. Roll back code with `v0.16.6`; no database migration is required.
