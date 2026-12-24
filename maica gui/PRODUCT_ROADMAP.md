# MAICA product roadmap

## Current delivery

v0.22.1 fixes GUI occlusion, theme contrast (`classic` and day `rose_gold`),
PNG avatar rescaling, startup double-WebEngine initialization, mid-stream clear
crashes, Settings persistence/UX, custom Live2D mapping precedence, `TableDeskDialog`
dictation discard, and early Live2D command buffering on top of the v0.22.0
built-in MIT `p2l-runtime` Monika avatar.

The [v0.22.1 plan](docs/plans/v0.22.1_PLAN.md) and
[release notes](docs/releases/RELEASE_NOTES_v0.22.1.md) record the offscreen
fixes and verification. Next planned increment: v0.22.2 (engine, sandbox,
data-integrity, `.gitignore`, and desktop-pet bug fixes), followed by v0.22.3
(repository hygiene and redundant asset cleanup).

Previous baseline: v0.22.0 (`91e913c`) and v0.21.0 (`c4549be`).
See [v0.22.0 plan](docs/plans/v0.22.0_PLAN.md) and
[release notes](docs/releases/RELEASE_NOTES_v0.22.0.md).

## Next: character dialogue quality

Prepare fixed English and Chinese scenes for everyday chat, affection,
comfort, ordinary philosophy, serious discussion and memory references.
Compare response quality and request count before changing persona, example
retrieval or metadata prompting. Keep curated core examples under user control.
Real API evaluation needs an explicitly authorized session.

## Later: companion experiences

Review how people use reading, shared writing, listening, saved threads and the
second-cup scene. Choose a compact useful addition from observed experience;
reuse the one Engine and existing ownership rules.

## Collaborative Live2D

Original Master A artwork, the 38-layer kit, and the PSD2Live v4.0.0 `.p2lrt`
rig with tuned profile deformation and calibrated 3D nose parallax are now
integrated as MAICA's built-in avatar in v0.22.0. Further framing, expression,
and motion polish can proceed in small follow-up increments while preserving
the paused `maica gui/model_art/` checkpoint and Cubism 4 user-model support.

## Working agreements

Plan each numbered increment before implementation. Commit and push the working
branch as a backup; tagging, Releases and a master merge are publication decisions.
Use UTF-8, temporary test data and the existing engine. Native audio and cloud
acceptance require direct interaction. Keep real memories and credentials intact.

The full preceding roadmap is preserved in
[development history](docs/history/PRODUCT_ROADMAP_v0.20.11.md).
See the [changelog](docs/CHANGELOG.md) for versioned links.
