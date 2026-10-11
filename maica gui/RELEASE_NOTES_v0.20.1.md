# v0.20.1 - Speak a thought, then choose (local candidate)

- Dictate thought / Finish inside A second cup uses the existing STT controller
  after an explicit click. No second recorder or automatic voice conversation.
- Recognition appends only to this thought for editing/review, without sending
  a chat request, consuming main drafts/images or changing factual memory.
- Busy input/reply and IME guards protect drafts. Changed/composing target text
  holds the phrase for deliberate Insert dictation. Oversized phrases remain
  complete and require editing before the existing invitation limit is met.
- Closing/Escape, ending the moment, cancellation, STT Apply and shutdown retire
  capture. Recipient and generation checks reject late or wrong deliveries.
- Main Listen/F8 and the default finished signal remain compatible. Local music
  yields to input and resumes only according to its existing manual intent.

No migration, dependency, model, new provider or paused Live2D change. All sources
use UTF-8. Automated acceptance uses synthetic providers only: no real microphone,
cloud STT or physical audio acceptance is claimed. This is a local rollback
checkpoint, not a new remote push, tag or GitHub Release.

## Local validation

Clean-copy regression passes 32 groups / 437 cases, plus smoke and 24 Web tests.
Two Windows-specific cases are skipped on Arch. Nine new dictation cases use
synthetic providers, including close/Escape/end/shutdown and old results. The
maintained source/UTF-8/secrets audit passes 370 files, 142 Python/spec sources and
209 pinned runtime resources. Normal/2x sheet states and Stage layouts were
inspected offscreen. Exact committed validation and restored bundle/source receipts
belong under `build/checkpoints/v0.20.1-local/`; native hardware, IME and provider
acceptance are separate and unverified. The next shared-writing voice increment
is documented in v0.20.2_PLAN.md, not delivered by this checkpoint.
