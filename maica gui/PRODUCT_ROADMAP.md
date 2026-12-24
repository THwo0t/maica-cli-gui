# MAICA product roadmap

## Current delivery

v0.22.0 integrates MAICA's first built-in original Monika Live2D avatar
(`monika_master_a.p2lrt`) using the MIT-licensed PSD2Live `p2l-runtime`
WebAssembly renderer. `embedded_live2d` is now the preferred default backend,
with zero Cubism Core requirement for `.p2lrt` models; classic MAS PNG sprites
remain active as automatic fallback and manual switch, and Cubism 4
`.model3.json` user-model support stays intact.

The [v0.22.0 plan](docs/plans/v0.22.0_PLAN.md) covers bundled `.p2lrt`
assets, dual-format web/Python integration, allowlist updates, Settings UI, and
regressions. Verification results and pending PySide6/CI checks belong in the
[release notes](docs/releases/RELEASE_NOTES_v0.22.0.md).

Previous baseline: v0.21.0 (`c4549be`, on top of v0.20.11 `842cd28`).
See [v0.21.0 plan](docs/plans/v0.21.0_PLAN.md) and
[release notes](docs/releases/RELEASE_NOTES_v0.21.0.md).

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
