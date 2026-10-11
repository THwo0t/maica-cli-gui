# v0.20.2 - Speak a fragment, keep your authorship (local candidate)

- A compact Dictate fragment / Finish control inside the existing Write tab.
  Recognition enters only an unapplied fragment; authorship, model invitation,
  saving and proposal adoption remain explicit separate decisions.
- Complete recognition preserves canonical literary source characters and one-step
  undo. Oversized prose remains editable instead of being trimmed or adopted.
- A changed/composing draft holds words for Insert dictation; its small arrow
  menu can discard waiting recognition without altering the existing draft.
- Owned page/fragment identities retire capture on changed targets, reset/restore,
  tab change, closing/Escape, STT Apply and shutdown. Late results cannot enter
  main/table drafts, another page or an approved fragment.
- The shared draft-delivery controller replaces duplicated scene-specific routing;
  main Listen/F8, the existing recognizer and music focus remain compatible.
- Both activity sheets now state persistently that explicit dictation sends audio
  to configured STT (possibly cloud). Only a deliberate invitation sends a Monika
  dialogue request; offline cup actions are not confused with voice transport.

## Validation

Clean-copy regression passes 33 groups / 446 cases (two Windows-only skips),
smoke checks and 24 Web cases. A subsequent one-case combined review passes
pending IME, non-BMP/CRLF source, selection and undo when revising an existing
Monika fragment: explicit Apply retains her authorship and marks the edit.
The ten new cases also include two bilingual worker/Engine exchanges using
synthetic STT/chat. The final committed-snapshot gate must cover all 447 cases.
UTF-8, source, credential and resource audits
pass 373 maintained files / 144 Python/spec sources / 210 runtime pins. Normal/2x
offscreen layouts cover 980x640, 1280x800 and 1920x1080 viewports; static sheets
do not establish native microphone, cloud provider, speaker or IME acceptance.

No schema, dependency, model, new provider or paused Live2D change. UTF-8 only.
Keep separate exact-commit regression, audited source ZIP and restored Git bundle
receipts with the local checkpoint; working-copy tests are not exact-commit
evidence. No new remote push, tag or GitHub Release in this continuation scope.
