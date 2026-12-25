# MAICA product roadmap

## Current delivery

v0.23.3 adds pure animation, expression, and physics mouse interaction to
Monika's built-in `.p2lrt` avatar: thresholded headpat stroking with warm
afterglow, directional cheek poke/combo and dwell nuzzle, bounded hair/bow
`p2l_physics_wind` and gentle `p2l_sim_wind` cloth brush response, close-gaze
warmth, and non-clobbering local tap reactions (zero forced bubbles or popups).

The [v0.23.3 plan](docs/plans/v0.23.3_PLAN.md) and
[release notes](docs/releases/RELEASE_NOTES_v0.23.3.md) record the real-WASM
interaction/physics tests and offscreen regression verification. Live Wayland
desktop acceptance is pending.

Previous baselines: v0.23.2 (`153bd0d`), v0.23.1 (`5105e43`), v0.23.0
(`bc78bdd`), v0.22.3 (`b7970d8`), v0.22.2 (`4ac89bf`), v0.22.1 (`d4a523e`),
v0.22.0 (`91e913c`), and v0.21.0 (`c4549be`). See
[v0.23.2 plan](docs/plans/v0.23.2_PLAN.md) and
[release notes](docs/releases/RELEASE_NOTES_v0.23.2.md).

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
