# MAICA v0.23.2 — Sculpted 5-Layer Mouth, Closed-at-Rest Emotions & Neck-Shear Fix

`v0.23.2` remodels Monika's mouth into a clean-masked, high-density 5-layer 3x kit (adding a native `tooth_b` lower-teeth arch) and delivers the Neuro-sama inspired living face engine — updated after live Wayland acceptance caught two bugs in the first `v0.23.2` build (resting emotions holding the mouth open, and PSD2Live's `m9` `face.neck` modifier shearing the neck mid-band during head tilts).

## Highlights

- **Sculpted 3x 5-layer mouth kit & lossless high-density `.p2lrt` rebuild**:
  - Rebuilt `mouth_open.png` (`312x216`, `rect 88.0x59.0`) with a subtle cupid's-bow upper lip, plum-burgundy throat depth (`#4e1322 -> #922b3e -> #c85260`), velvety roof/side AO, warm lower bounce glow, and built-in thin dark-rose lip line. Outer semi-transparent blush/sheen was omitted so `ArtMeshMouthOpen` remains a clean alpha clipping mask around teeth/tongue.
  - Upgraded `mouth_close.png` (`216x48`, `rect 72.0x16.0`), `tooth_t.png` (`174x42`, `rect 52.0x11.5`), and `tongue.png` (`243x108`), and added a new subtle `tooth_b.png` (`150x30`, `rect 42.0x8.0`, natively classified as `role=tooth_b`).
  - Increased mouth mesh density (`ArtMeshToothB`: `52` new; `ArtMeshToothT`: `24 -> 80`; `ArtMeshTongue`: `29 -> 45`; `ArtMeshMouthOpen`: `83 -> 93`; `ArtMeshMouthClose`: `26 -> 93`), disabled stiff synthetic `m19` (`mouth.outline`), tuned `m7` (`early=35, form=100, inside=55, reach=100, teeth=16`) and `m22` (`share=20.0`), verified all 9-pose 3D nose parallax assertions, and re-exported `maica gui assets/runtime/live2d_monika/monika_master_a.p2lrt` losslessly (`losses: []`).
- **Fixed broken-neck shear (`m9` `face.neck` disabled + collar seam polish)**:
  - Live Wayland testing revealed that PSD2Live's `m9` (`face.neck`) sheared `ArtMeshNeck` mid-band `+25.5px` right at `AngleZ +14°` while the chin rotated `-18.3px` left (a 44px opposite-direction kink). Disabling `m9` reduces mid-band shear to `0.00px` at both `AngleZ -14°` and `+14°`.
  - Softened `neck.png`'s collar boundary down to `y=142` and cleaned the two tiny residual grey V-corner smudges.
  - Tightened `BASE_SAFE_LIMITS.ParamAngleZ` to `[-6.5, 6.5]` (leaving headroom for built-in `BREATH ±5°`) and softened gesture tilts.
- **Closed-at-rest expressive emotions & living face engine**:
  - Removed static `ParamMouthOpenY` from **all 10 resting emotions** in `maica gui assets/runtime/live2d_monika/maica_avatar_map.json` (each differentiates cleanly via lip curve, corners, shift, pucker/widen, brows, eyes, and gentle tilt `<= 3.8°`) and switched startup defaults to `'neutral'` in `maica gui/gui_app.py` and `maica gui/avatar_controller.py`.
  - Kept all 5 high-frequency autonomous micro-expressions (`6.5..10.0s`, softened `0.45x` on hover, cleared on emotion change/speech/actions) **closed-mouth** with gentle tilt (`<= 2.2°`), and kept spontaneous idle `sigh` closed.
  - Reserved open mouth strictly for **speech** (clean base-layer handoff with `lipSync()`, zero double-adding, closes cleanly when silent) and **brief reactive gestures** (`surprise` gasp, `chuckle`, `cheer`).
  - Kept saccade-and-hold eye darts (`tau=55ms` snap after initial `2.4s` hold, `tau=340ms` post-pointer return, `0.38x` head lag, `0.13s` blink assist) and enriched talking cadence.
  - Rebuilt `maica gui/live2d_web/dist/` (`cubism4.es-C8oNuCtT.js`, `index-BSns08QT.js`).

## Known Limitations

- PSD2Live's internal `workspace_audit.json` continues to report pre-existing heuristic mesh/physics counts (`error_count: 2`, `warning_count: 18`, `degenerate_triangles: 49`, `inverted_triangles: 1423`, `unbound_parameters: 3`, `saturated_physics_groups: 15`) while rendered close-up, neck-stress, and `520px` desktop-scale QA sheets remain clean.
- No proprietary Live2D Cubism Core artifacts, private state, or `_local/` files are included.

## Verification

- **Visual QA (headless/offscreen)**: Inspected `rig_v0232_05_neck_fixed.png` (all 9 neck/chin stress poses clean with zero shear/kink), `rig_v0232_03_all_10_emotions.png` (all 10 closed-at-rest emotions distinct), and `rig_v0232_04_desktop_scale.png` (`520px` height closed rest + open speech/laugh).
- **Automated renderer tests (Node 24)**: `npm test` passed **39/39** (including all 10 resting emotions closed, reactive gesture open/close, 5-layer geometry, speech handoff, closed micro-expressions, and real-WASM `ArtMeshNeck` zero-shear check).
- **Python & packaging tests**: `test_packaging_structure.py`, `test_live2d_p2lrt.py`, `git diff --check`, and full `run_isolated_tests.py --committed` offscreen regression.
- **Pending manual acceptance**: Live Wayland desktop re-verification of closed resting expressions, natural neck motion, speaking mouth transitions, eye darts, and micro-expressions in **MAICA** remains for user acceptance before starting `v0.23.3`.
