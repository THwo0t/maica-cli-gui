# MAICA v0.23.1 — Nose & Mouth Clarity, Text-Driven Lip-Sync, and Expanded Natural Actions

`v0.23.1` addresses desktop-scale nose/mouth visibility and quiet-mouth stiffness by refining Monika's nose and closed smile artwork, adding a TTS-preemptible text-driven lip-sync fallback for text-only chat, and expanding the Live2D procedural action library with subtle idle habits and emotion-transition accents.

## Highlights

- **Sculpted 3x nose and desktop-legible closed smile**:
  - Upgraded `nose.png` (`38x55` -> `114x165`) using straight-alpha Gaussian-blurred warm peach shading, a soft ivory bridge highlight, and a delicate warm-chestnut tip accent anchored to the original `(0.404, 0.577)` alpha centroid (zero grey halo; 9-pose 3D nose parallax assertions pass).
  - Upgraded `mouth_close.png` to a continuous `216x48` rose-terracotta smile ribbon with contiguous soft lower-lip glow and expanded its `layout.json` rect (centered identically at `(832.43, 665.66)`) from `61.02x9.45` to `72.0x16.0`, fixing dot-pinching when scaled down to 520px desktop height.
  - Re-exported `maica gui assets/runtime/live2d_monika/monika_master_a.p2lrt` losslessly (`losses: []`, 2.9 MB) with PSD2Live v4.0.0.
- **Text-driven lip-sync fallback (zero extra API or audio)**:
  - Added `text_to_lip_frames()` and turn-owned `feed_text_speech()` / `cancel_text_speech()` / `_tick_text_lip()` (55ms queue) in `maica gui/avatar_controller.py`.
  - Wired into `maica gui/gui_app.py` for `text.delta` (and non-streamed `dialogue.final`) when TTS is off, cleared cleanly on `turn.started` / `turn.cancelled` / stop, and unconditionally preempted by `set_speaking()` whenever real TTS audio plays.
- **Expanded 9-action choreography, 5-vowel speech cadence, and quiet-time habits**:
  - Expanded `STANDARD_ACTIONS` in `maica gui/avatar_mapping.py` to 9 actions (`wave`, `nod`, `surprise`, `pout`, `chuckle`, `sigh`, `blush_away`, `think`, `cheer`) and added `resolve_action_name()` with Chinese/English `removed_markers` inference; updated `avatar_live2d.py`, `live2d_expression_map.json`, and `maica_avatar_map.json`.
  - Implemented smooth procedural animations for all 5 new actions in `maica gui/live2d_web/src/p2l_adapter.js`, balanced 5-vowel (`A`/`E`/`O`/`I`/`U`) speech shaping, subtle breath-coupled idle `ParamMouthForm` micro-life, emotion-transition micro-accents (`scale = 0.75`), and low-frequency spontaneous idle habits (`26/33/29/36s`, `scale = 0.65`) that yield immediately to mouse movement or speech.
  - Rebuilt `maica gui/live2d_web/dist/` (`cubism4.es-04onNgUw.js`, `index-DE6OUrqB.js`).

## Known Limitations

- PSD2Live's internal `workspace_audit.json` continues to report mesh-modifier heuristic warnings/counts (`error_count: 2`, `warning_count: 18`, `degenerate_triangles: 37`, `inverted_triangles: 1355`, `unbound_parameters: 3`, `saturated_physics_groups: 15`) while rendered QA sheets across close-up and 520px desktop scale remain clean.
- No proprietary Live2D Cubism Core artifacts, private state, or `_local/` files are included.

## Verification

- **Visual QA (headless/offscreen)**: Inspected `v0231_nose_mouth_before_after.png`, `rig_v0231_02_face_expressions.png`, `rig_v0231_03_all_10_emotions.png`, and `rig_v0231_04_desktop_scale.png` (`520px` height); sculpted nose and continuous closed smile read clearly across neutral, smile, side-left, open-mouth, and all 10 emotion poses.
- **Automated renderer tests (Node 24)**: `npm test` passed **35/35** (including real-WASM animation, zero-residual settle, and non-freezing blink tests for all 5 new actions plus spontaneous idle habit trigger/yield tests).
- **Python & packaging tests**: `test_packaging_structure.py`, `test_live2d_p2lrt.py` (including `resolve_action_name`, `text_to_lip_frames`, and TTS preemption), `git diff --check`, and full `run_isolated_tests.py --committed` offscreen regression.
- **Pending manual acceptance**: Live Wayland desktop testing of nose/mouth clarity, text-only lip-sync feel, and natural action transitions in **MAICA** remains for user acceptance before starting `v0.23.2`.
