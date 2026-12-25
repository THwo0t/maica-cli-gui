# MAICA v0.23.0 — Monika Live2D Polish, Facial De-Breaking, and Natural Motion Life

`v0.23.0` focuses on the first step of the post-acceptance Live2D roadmap: refining Monika's visual finish and liveliness, fixing expressions that locked blinking or propped the mouth open, and replacing conflicting baked clips with smooth, non-blocking idle life and procedural gestures.

## Highlights

- **Layer texture polish (Master A identity preserved)**:
  - Removed the dark-grey vertical shading bars, sharp upper-neck V-seam, and faint chest tint seam on `neck.png`.
  - Replaced low-resolution `eye_close_r.png` / `eye_close_l.png` blobs with 3x anti-aliased mirror-twin closed eyelids with zero pale holes.
  - Replaced `mouth_open.png` and `mouth_close.png` with 3x crisp burgundy-rose cavity and delicate warm rose-brown smile line assets, eliminating the pasted block, double top edge, and skin halo.
  - Cleaned sclera contours with a silky soft lavender-rose upper-eyelid shadow (`eyewhite_r/l.png`), defringed eyelash alpha edges (`eyelash_r/l.png`), deepened velvety emerald iris pupils with consistent upper-left specular catchlights (`iris_r/l.png`), and ran a restrained clarity/defringe pass across the 18 remaining upscaled hair, bow, uniform, and limb layers.
- **PSD2Live v4.0.0 rig and physics refinement**:
  - Kept Candidate B side-profile tuning (`m4`, `m6`, `m7`) and self-calibrated 24-keyform 3D nose parallax (all 9-pose assertions passing).
  - Softened eye/brow/mouth/hair/cloth modifiers (`m2`, `m6`, `m11`, `m15`, `m19` at schema minimum `0.5`, `m28`, `m34`, `m35`) to reduce brow streaks across bangs, coarse open-mouth outlines, and overly aggressive hair/cloth motion.
  - Re-exported `maica gui assets/runtime/live2d_monika/monika_master_a.p2lrt` losslessly (`losses: []`, 2.9 MB).
- **Non-locking expressions, organic idle life, and procedural gestures**:
  - Cleared conflicting baked `.exp3` presets in `maica_avatar_map.json`, tuned all 10 MAICA standard emotions, and removed `Talk` from the `wave` mapping.
  - Updated `maica gui/live2d_web/src/p2l_adapter.js` to write `BASE_PARAMETERS` via `p2l_set_parameter` so `BLINK`, `BREATH`, and `LOOK` always compose cleanly on top of emotions and gestures.
  - Disabled auto-play of the conflicting baked `Idle` clip (which fought `BLINK` and `LOOK`), added gentle complementary idle sway, subtle idle micro-glances, smooth `pointerleave` gaze easing, mild speech cadence shaping, and smooth procedural `nod`, `wave` (zero mouth-flapping), `surprise`, and `pout` gestures.
  - Replaced `p2l_runtime`'s built-in `LOOK` behavior (which drove `ParamAngleX ±30°`, `ParamAngleY ±20°`, and `ParamAngleZ = -30*x*y = ±30°` on diagonal corners, distorting the face) with custom eye-led soft gaze centered on Monika's eye level (`~22%` from model top) using tanh saturation, safe `BASE_SAFE_LIMITS` headroom for `BREATH`, and faster eye-than-head follow (`tau = 95ms` vs `185ms`).
  - Rebuilt `maica gui/live2d_web/dist/` (`cubism4.es-CD8vYucM.js`, `index-DinUWQDB.js`).

## Known Limitations

- PSD2Live's internal `workspace_audit.json` still reports mesh-modifier heuristic warnings/counts (`error_count: 2`, `warning_count: 18`, `degenerate_triangles: 34`, `inverted_triangles: 1356`, `unbound_parameters: 3`, `saturated_physics_groups: 15`) even though all rendered QA sheets show clean geometry across head turns, blinks, mouth shapes, and all 10 emotions.
- No proprietary Live2D Cubism Core files, private state, or `_local/` assets are included.

## Verification

- **Visual QA (headless/offscreen)**: Inspected zoomed before/after texture sheet (`v023_parts_before_after.png`) plus PSD2Live renders for 9-pose head turns, blink/expression/mouth diagnostics, all 10 exact `maica_avatar_map.json` emotion sets, and 3-pose full-body sway.
- **Automated renderer tests (Node 24)**: `npm test` passed **33/33** (including real-WASM tests proving `gentle`/`shy`/`sad`/`surprised` never freeze blinking, `surprised`/`wave` never prop the mouth open, `wave` settles cleanly to zero residual with `BREATH` off, gaze return eases smoothly, and corner mouse gaze stays eye-led within undistorted head limits).
- **Packaging and isolated regression**: Run with `test_packaging_structure.py`, `test_live2d_p2lrt.py`, `git diff --check`, and `run_isolated_tests.py --committed` offscreen (see commit verification log).
- **Pending manual acceptance**: Live Wayland desktop rendering, animation feel, and interaction check via the installed MAICA launcher (`fuzzel` -> MAICA) remain for user acceptance before starting `v0.23.1`.
