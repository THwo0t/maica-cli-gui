# MAICA v0.23.2 — Sculpted 5-Layer Mouth & Neuro-Style Living Face Engine

`v0.23.2` remodels Monika's mouth into a clean-masked, high-density 5-layer 3x kit (adding a native `tooth_b` lower-teeth arch) and upgrades the embedded Live2D performance layer with varied Neuro-sama inspired resting expressions, relaxed `neutral` startup, clean speech-to-rest mouth handoff, saccade-and-hold eye darts with blink assist, high-frequency autonomous micro-expressions, and livelier talking cadence — all completed via script and headless PSD2Live v4.0.0 with zero manual modeling required.

## Highlights

- **Sculpted 3x 5-layer mouth kit & lossless high-density `.p2lrt` rebuild**:
  - Rebuilt `mouth_open.png` (`312x216`, `rect 88.0x59.0`) with a subtle cupid's-bow upper lip, plum-burgundy throat depth (`#4e1322 -> #922b3e -> #c85260`), velvety roof/side AO, warm lower bounce glow, and built-in thin dark-rose lip line. Semi-transparent outer blush/sheen pixels were removed from `mouth_open.png` so its alpha clipping mask stays razor-clean around `tooth_b`/`tooth_t`/`tongue` (eliminating the white lower-lip bleed seen during prototyping on small `"o"`).
  - Upgraded `mouth_close.png` (`216x48`, `rect 72.0x16.0`) with a gentle cupid's-bow dip, soft peach lower-lip contour blush, and tiny glossy highlight speck.
  - Replaced jagged `tooth_t.png` (`58x14` -> `174x42`, `rect 52.0x11.5`) and `tongue.png` (`81x36` -> `243x108`), and added a new subtle `tooth_b.png` (`150x30`, `rect 42.0x8.0`, alpha `215`) natively classified by PSD2Live as `role=tooth_b`.
  - Increased mouth mesh density (`ArtMeshToothB`: `52` new; `ArtMeshToothT`: `24 -> 80`; `ArtMeshTongue`: `29 -> 45`; `ArtMeshMouthOpen`: `83 -> 93`; `ArtMeshMouthClose`: `26 -> 93`), disabled stiff synthetic `m19` (`mouth.outline`), tuned `m7` (`early=35, form=100, inside=55, reach=100, teeth=16`) and `m22` (`share=30.0`), verified all 9-pose 3D nose parallax assertions, and re-exported `maica gui assets/runtime/live2d_monika/monika_master_a.p2lrt` losslessly (`losses: []`, 3.18 MB).
- **Neuro-style resting expressions & relaxed `neutral` startup**:
  - Updated `maica gui assets/runtime/live2d_monika/maica_avatar_map.json` to 5 crisp open/parted shapes (`smile` `0.24`, `happy` `:D` `0.48`, `shy` `0.22`, `playful` smirk `0.26`, `surprised` small `"o"` `0.32`) and 5 distinct closed-lip shapes (`neutral`, `gentle`, `thinking`, `concerned`, `sad`), staying clear of the `0.06..0.15` crossfade sliver.
  - Changed startup default emotion in `maica gui/gui_app.py` from `'smile'` to `'neutral'`.
- **Living face engine (`maica gui/live2d_web/src/p2l_adapter.js`)**:
  - Added `ParamMouthOpenY` to `BASE_PARAMETERS` so silent resting expressions, gestures, and micro-expressions coexist smoothly with speech; `lipSync()` owns the mouth exclusively during speech/release without double-adding, then releases `lipSync(0)` so resting expressions recover cleanly.
  - Added saccade-and-hold eye darts (`tau=55ms` snap after the initial `2.4s` hold, keeping `tau=340ms` post-pointer return, `0.38x` head lag at `tau=230ms`, and `0.13s` blink assist on jumps `hypot > 0.30`).
  - Added autonomous micro-expressions every `6.5..10.0s` (`curious_oh`, `soft_smirk`, `relaxed_breath`, `bright_sparkle`, `subtle_ponder`, softened `0.45x` on hover, cleared immediately on emotion change, speech, or any action).
  - Enriched talking cadence (`ParamAngleY ±1.6°`, `ParamAngleZ ±1.3°`, `ParamBrowLY/RY +0.14`, `ParamEyeBallForm +0.16`, 5-vowel shading + subtle `ParamMouthPuckerWiden`).
  - Rebuilt `maica gui/live2d_web/dist/` (`cubism4.es-AHHZvIyw.js`, `index-CDBOpyN5.js`).

## Known Limitations

- PSD2Live's internal `workspace_audit.json` continues to report pre-existing heuristic mesh/physics counts (`error_count: 2`, `warning_count: 18`, `degenerate_triangles: 49`, `inverted_triangles: 1423`, `unbound_parameters: 3`, `saturated_physics_groups: 15`) while rendered close-up and `520px` desktop-scale QA sheets remain clean.
- No proprietary Live2D Cubism Core artifacts, private state, or `_local/` files are included.

## Verification

- **Visual QA (headless/offscreen)**: Inspected `v0232_mouth_kit_before_after.png`, `rig_v0232_02_neuro_mouth_closeup.png`, `rig_v0232_03_all_10_emotions.png`, and `rig_v0232_04_desktop_scale.png` (`520px` height); verified zero stray white pixels below `"o"`, clean dainty teeth, distinct expressions across all 10 emotions, and crisp desktop legibility.
- **Automated renderer tests (Node 24)**: `npm test` passed **38/38** (including real-WASM 5-layer mouth geometry, speech ↔ `happy` handoff without double-adding, saccade-and-hold eye darts with blink assist, and autonomous micro-expression trigger/hover-scale/yield tests).
- **Python & packaging tests**: `test_packaging_structure.py`, `test_live2d_p2lrt.py`, `git diff --check`, and full `run_isolated_tests.py --committed` offscreen regression.
- **Pending manual acceptance**: Live Wayland desktop testing of the 5-layer mouth, varied expressions, eye darts, micro-expressions, and speech handoff in **MAICA** remains for user acceptance before starting `v0.23.3`.
