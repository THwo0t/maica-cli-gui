# v0.20.7 local preview - Know where the voice goes

## Experience

- The existing global Finish control names its owned draft in the voice status,
  tooltip and accessible name: Read question, Write fragment, song thought or cup
  thought. Recognition still requires separate review and Ask/Invite/Share.
- Pause Read / Continue Read and Pause Write / Continue Write identify the source
  frozen when narration starts, even across tabs and edits. The same submitted
  text/audio and speech session remain authoritative; Stop stays independent.
- Listen together's Stop music and return names its existing close behavior.
  The chosen song, title and unsent thought remain session-local; reopening
  never starts music automatically.

## Evidence and scope

Before editing, one actual MainWindow daily journey ran at ordinary/2x scaling
with temporary UTF-8 documents/database and synthetic music/STT/TTS/model
providers. Chat, selected Read/Pause, Write/Read continuation, cancel/late input,
reviewed Ask, attributed Invite/adoption/local Save and song Share/return used
one worker/Engine and four deliberate model requests. Drafts/images, source,
approved authorship and saved identity survived. This found presentation
ambiguities, not a new data-ownership failure. Preserve that baseline evidence
separately from the follow-up checks.

Five new tests cover activity destinations, ordinary composer reset, both frozen
narration origins, unchanged local music intent, compact controls and the full
daily flow. Require clean-copy and fixed final-commit regression/smoke, applicable
Web tests, ordinary/2x offscreen layout inspection, UTF-8/syntax/secrets/resource
checks and an independently restored public Git/source checkpoint. Record the
final SHA/counts/hashes only after those gates in
`build/checkpoints/v0.20.7-local/ACCEPTANCE.json`.

No new panel, Engine, recorder, provider, setting, schema, dependency or activity.
No dialogue style, draft/source normalization, authorship or saving semantics
change. Native microphone, cloud, speaker and physical IME acceptance remain
separate; no remote push/tag/Release, private state or paused Live2D work. The
completed v0.20.6 and v0.20.5 checkpoints remain immutable rollback evidence.
