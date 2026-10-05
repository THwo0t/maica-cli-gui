# v0.16.3 - Voice readiness review (preview)

- Menu > Details exposes recognition and speech stage timing without adding a
  permanent technical overlay. Diagnostics can explicitly export the last 24
  completed in-memory summaries; no transcript, audio, path, ID or key is included.
- First transcript, first segment-ready and first Qt playback are measured from
  their owned session. Text-ready-to-playback separates chat waiting from synthesis.
  Missing/failed/cancelled phases are not reported as successful measurements.
- Cancelled or replaced sessions keep their own timing; stale recognition/audio
  cannot alter a later session or advance its playback. Two-turn interruption
  replays cover this boundary with fake transports and players.
- `run_gui.sh` supports the existing Arch virtual environment, project `.venv`
  and explicit MAICA_PYTHON, preserving paths with spaces and forwarded arguments.
- `VOICE_ACCEPTANCE.md` documents a reproducible isolated check and optional native
  provider/microphone acceptance. It distinguishes Qt events from audible latency.

## Validation and delivery

Six new timing/replay tests plus a quoted-path launcher test cover the new behavior.
The clean-copy suite and committed Git snapshot, smoke/UTF-8 checks, pinned package
manifest, whitespace check and source credential audits are repeated before release.
The clean source asset includes reviewed public style data, prebuilt renderer and
licensed public room resources, not real state, audio, models or proprietary Core.

Actual cloud response speed, native recording/output, acoustic echo cancellation,
Wayland visual acceptance and a Windows binary remain unverified. This release is
therefore a preview, not a production/hardware acceptance claim. No automatic
recording, model activation, database migration, real-memory edit or new privilege.

Roll back code with `v0.16.2`. Original model progress remains preserved at
`live2d-checkpoint-2026-10-05` and is not integrated into the main project.
