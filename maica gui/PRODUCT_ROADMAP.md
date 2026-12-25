# MAICA product roadmap

## Current delivery

v0.23.2 remodels Monika's mouth into a clean-masked, high-density 5-layer 3x
kit (adding a native `tooth_b` lower-teeth arch, disabling stiff `m19` outline
and broken `m9` `face.neck` shear, smoothing `neck.png`, tuning `m7` `teeth=16`
and `m22` `share=20.0`, lossless `.p2lrt` rebuild) and adds a living face
engine with closed-at-rest varied emotions (`neutral` startup; open mouth
reserved for speech and brief reactive `surprise`/`chuckle`/`cheer` gestures),
tightened `AngleZ` headroom (`[-6.5, 6.5]`), saccade-and-hold eye darts with
blink assist, closed autonomous micro-expressions, and livelier talking
cadence.

The [v0.23.2 plan](docs/plans/v0.23.2_PLAN.md) and
[release notes](docs/releases/RELEASE_NOTES_v0.23.2.md) record the visual QA
(close-up, 9-pose neck stress check, and 520px desktop scale), real-WASM tests,
and offscreen regression verification. Live Wayland desktop re-acceptance is
pending before continuing to:

- **v0.23.3**: Pure animation, expression, and physics mouse interaction
  (intimate feedback without forced dialogue bubbles or popups).

Previous baselines: v0.23.1 (`5105e43`), v0.23.0 (`bc78bdd`), v0.22.3
(`b7970d8`), v0.22.2 (`4ac89bf`), v0.22.1 (`d4a523e`), v0.22.0 (`91e913c`), and
v0.21.0 (`c4549be`). See [v0.23.1 plan](docs/plans/v0.23.1_PLAN.md) and
[release notes](docs/releases/RELEASE_NOTES_v0.23.1.md).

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
