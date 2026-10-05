# MAICA v0.16 - Voice and everyday companionship

Baseline: v0.15.0. Revised by user direction on 2026-10-05.

Original Live2D authoring is preserved separately at `live2d-checkpoint-2026-10-05`,
on `codex/live2d-checkpoint-2026-10-05`. It remains unfinished. Continue the PNG
companion, existing Engine, bilingual memory and sandbox without activating it.

## Milestones

1. **v0.16.0 - Real-time voice input.** Stream microphone PCM while receiving
   Paraformer interim/final recognition. Show progress, preserve typed drafts,
   allow finish/cancel, and reject late callbacks. Add optional voice conversation
   that sends complete utterances and resumes listening after actual playback.
   Clicking the microphone interrupts speech. Microphone use stays visible and
   begins with a user action, never at startup.
2. **v0.16.1 - Earlier speech playback.** Feed incoming CosyVoice PCM to a bounded
   Qt audio queue before task completion. Keep sentence filtering, ordered
   synthesis, cancellation, bilingual correction and real audio events. Retain
   file playback for other providers and explicit compatibility.
3. **v0.16.2 - A welcoming product.** Focus first-run provider setup and concise
   device diagnostics; keep advanced settings out of the companion view. Add
   an optional literary keepsake from selected conversation text, with preview,
   editing and export; do not invent quotes or write memories automatically.
4. **v0.16.3 - Submission review.** Measure first transcript/first audio latency,
   exercise consecutive turns and interruption, check a clean source package,
   and update demo and release instructions. Record native-device and provider
   acceptance separately from simulated tests.

## Working agreement

Finish and check each increment, commit and create a rollback tag. Publish when
an increment is usable, and revisit the next scope after each checkpoint.
Tests use temporary state and synthetic text, not private memories. All maintained
text uses UTF-8. API, microphone and model acceptance are reported honestly.

AIRI is a design reference for voice-session ownership, cancellation and the
separation of audio playback from remote generation. Implement with Python/Qt;
record the reviewed upstream revision. MAS inspires quiet literature and everyday
interaction. Keep the shell compact. Consider Rust only for a measured CPU
hotspot; current avoidable latency is recording/upload sequencing and buffering.

## Review log

- 2026-10-05: User paused model creation and requested an independent upload.
  Preserve neck18/face19 and prepared jacket art without further model edits.
  STT records the whole clip before networking. Start with duplex streaming.
- AIRI source revision reviewed: `edbbcf5384b5ed183979fa1ccadf1f1e15cb66b5`.
  Review voice input ownership, output suppression and streaming session boundaries.
- v0.16.0: Duplex recognition, draft-safe interim preview, microphone interruption
  and opt-in playback-aware turn-taking pass deterministic and clean-copy checks.
  Keep voice conversation half-duplex until echo cancellation has real-device
  evidence. The next avoidable wait is full-sentence audio buffering, not Python
  CPU work; continue with bounded PCM playback rather than Rust or model changes.
- v0.16.1: Incoming PCM can play before provider task completion, with 512 KiB
  per-stream backpressure, ordered two-worker synthesis and processed-audio RMS.
  Deterministic tests cover drain, cancellation, late callbacks and incomplete
  transport. Native device/provider latency remains unmeasured. Proceed to compact
  onboarding and an editable literary keepsake, not echo cancellation or Rust.
- v0.16.2: Compact configuration guidance, explicit microphone-name discovery and
  editable selected-text Pressed Pages pass deterministic offscreen checks. Device
  selection supports typed names and Apply without starting capture. The existing
  sounddevice dependency was missing on this workstation and has been installed;
  real recording remains unverified. Proceed to reproducible latency traces and
  clean-source delivery, not new models or a second state store.
- v0.16.3: Timing now follows owned recognition and speech sessions and reports
  only bounded, payload-free stage durations. Interruption replays and a quoted-path
  Linux launcher strengthen clean-source delivery. The v0.16 voice increments are
  feature-complete for preview, not native acceptance; defer echo cancellation,
  automatic always-listening and Rust until real device/provider measurements exist.
  Continue with small measured product improvements rather than unplanned modules.
- v0.16.4: Microphone cancellation now precedes every GUI Engine request; auto-send
  owns the exact recognized draft rather than a boolean permission. Twenty-one
  recognition tests, including eleven new draft/process regressions, and the full
  clean-copy/offscreen suite pass. The pinned resource list remains at 197, with
  no new runtime module or dependency. Keep Windows Finish explicitly limited to
  completed phrases; native acceptance is still pending. Next work should improve
  voice status clarity and interruption evidence, not add always-listening or Rust.
- v0.16.5: Deterministic early-close and delayed-observation tests pass, alongside
  all 17 presentation tests, the full clean-copy suite, isolated startup/history
  check and 197 pinned resources. Readiness is durable and each startup phase is
  awaited independently. No runtime module or dependency was added. Wait for the
  committed snapshot and both Linux CI versions/Windows package gate before
  publication. Committed-snapshot tests and GitHub run `37342070279` subsequently
  passed all three jobs; the published preview's asset digest is verified. Resume
  small voice status/product improvements, with native acceptance still separate.
- v0.16.6: The existing status line now retains recognition phase with its bounded
  hypothesis and separates synthesis from actual playback. Finish cannot regress
  to Listening; explicit recording cancellation exits automatic turn-taking.
  Thirty-one recognition checks, quiet-output identity, menu routing and the
  complete clean-copy suite pass. The isolated launcher and 197 pinned resources
  pass without native voice activity. The final committed snapshot and GitHub run
  `37352700685` subsequently passed all three jobs; the published preview's digest
  matches its audited source. Continue compact interruption/product polish; no
  always-listening, echo-cancellation, new model work or Rust without native
  performance evidence.
- v0.16.7: Four new offscreen window tests verify owned Escape interruption,
  draft/attachment preservation, IME composition, native popup/dialog handling
  and idle/modified/shutdown boundaries. Pending dictation also respects actual
  preedit; all 32 recognition and 22 presentation tests pass with the complete
  clean-copy suite, isolated launcher and 197 pinned runtime resources. The
  working source audit contains 322 allowed files. Committed-snapshot tests, CI
  and remote asset verification remain publication gates. No real input-method,
  microphone or voice-provider acceptance is implied. A distinct follow-up is
  preserving preedit when a recognition result arrives: keyboard protection does
  not make replacing an actively composed draft safe. Keep that change bounded
  and locally reviewed, without forced IME commit or automatic provider calls.

## Next bounded increment: v0.16.7 - Intentional keyboard interruption

The v0.16.6 preview is published, with green committed-snapshot/CI gates and an
audited asset. Keyboard handling still sends Ctrl+Enter without checking IME
preedit, so an unfinished Chinese composition can be omitted from a request.
Voice interruption also requires locating individual controls rather than one
deliberate keyboard action.

1. Read the QTextEdit layout's actual preedit text instead of keeping a duplicate
   IME flag. Never send Ctrl+Enter or a button request while composition is pending.
2. Handle unmodified Esc within the companion window to stop active recognition,
   opt-in listening resumption, playback and the current generation. Preserve draft,
   attachments and committed history; an idle Esc performs no new operation.
3. Respect IME composition, popup menus and separate dialogs. Expose the same stop
   operation in the existing Voice menu and a tooltip, not another visible button
   or global desktop hotkey. No keyboard action starts recording or contacts a
   provider.
4. Add deterministic offscreen keyboard/IME/owned-cancellation tests; repeat clean
   and committed tests, manifest/source audits and CI before publication.

No new module, dependency, provider call, memory migration or Live2D work.
Native voice/device acceptance remains a separate explicit user-session check.

## Submission review

v0.16.0-v0.16.3 are committed, tagged, pushed and published as previews. GitHub
CI passed their Linux Python 3.13/3.14 and Windows package jobs. This is build and
test evidence, not microphone, cloud latency or acoustic acceptance.

v0.16.3 passed the clean-copy suite, isolated offscreen startup, 197-resource
manifest, UTF-8/diff checks, committed-snapshot regression and source credential
audit. Its release asset digest was verified against the local archive. Approval
service overload was resolved through a normal reviewed retry, not a permission
change. For each next increment repeat the same checks before publication; a
working-preview ZIP is not an official release asset. No private state or model
was edited. Native voice acceptance remains separate from CI and fake tests.

v0.16.4 publication and asset digest are verified. The workstation's direct/HTTP
GitHub route timed out; its existing proxy's remote-DNS route worked without any
system setting, permission or certificate-verification change. Python 3.14 CI
initialization remains a verified failure until repaired; do not call it green.
