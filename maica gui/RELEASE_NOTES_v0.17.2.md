# v0.17.2 - Quiet company (preview)

- **Menu > Quiet company** starts a deliberately chosen, unhurried shared
  interval. Name a little activity or leave it blank. No compulsory timer,
  grade, deadline, guilt or desktop monitoring is introduced.
- Start quiet time stops old speech and automatic voice turn-taking. Idle
  topics wait even when the panel is hidden. The existing header reads
  **Menu (quiet)** while active; no permanent dashboard or extra toolbar is added.
- **Finish quietly** makes no request. Ending resets the normal idle delay so
  an old idle deadline does not immediately interrupt the moment.
- An optional note stays local until **Talk about it**. That explicit action
  shares the chosen activity, approximate minutes and the user's own account
  through the existing Engine and ordinary chat/memory rules. Monika's final
  response is separate from the note and appears in the panel and main chat.
- Main drafts, attached images, IME composition and configured reply language
  are preserved. Stop applies only to the owned discussion. Cancellation or
  failure keeps the note; reopening retains it within the app session.
- Closing the app ends the interval without automatically discussing or
  storing it. Another quiet moment resets the local note/reply deliberately.
  The independent original Live2D authoring checkpoint remains paused.

## Acceptance scenario

1. Open Quiet company, name an activity, and start. No provider setup is needed.
2. Return to chat. The Menu marker remains; automatic idle topics stay quiet.
3. Reopen and finish without talking, or write a note and explicitly discuss it.
4. See the final response in both views without losing a draft or attached image.
5. Repeat with the other reply language. Cancel a discussion and keep its note.

## Validation and limits

Fourteen fake/offscreen checks cover local lifecycle, optional activity, field
limits, IME, quoted bilingual accounts, turn ownership, two consecutive replies,
hidden-panel suppression, idle reset, unavailable providers and shutdown.
Clean-copy/committed-snapshot suites, exact-commit CI and UTF-8/resource/secret
audits remain publication gates; verified outcomes go in the Release receipt.
Normal and 2x-DPI offscreen layout checks cover the dialog buttons and compact
header marker; these checks do not substitute for native desktop acceptance.

No unattended test opens the microphone, invokes chat/voice providers or uses
private memories. Real desktop appearance and actual provider/voice interaction
remain unverified. The interval does not change the OS, silence other programs,
observe what was achieved or record notes automatically. Explicit discussion
still follows normal chat history and memory behavior. Local notes disappear
on app restart; this is not a persistent task list.

No new dependency, database migration or saved setting is required. Rollback
checkpoint: `v0.17.1`. Public source previews exclude personal config, databases,
logs, voice/model caches, original model authoring and Cubism Core.
