# MAICA v0.23.3 — Intimate Mouse Interaction & Physics Feedback

`v0.23.3` adds pure animation, expression, and physics mouse interaction to the built-in Monika `.p2lrt` avatar — zero forced dialogue bubbles, zero automatic chat sends, and zero artificial minigame UI. All interactions respect the `v0.23.2` safety invariants (closed mouths at rest, preserved natural blinking, `ParamAngleZ ∈ [-6.5, 6.5]` headroom with `m9` disabled, and immediate smooth yield during speech).

## Highlights

- **Headpat (crown stroking with threshold & warm afterglow)**:
  - Ignores teleports and fast pass-through swipes so casual cursor movement never mis-triggers.
  - Sustained gentle stroking across the crown engages soft relaxed lids (blinking stays live), warm blush, a gentle closed smile, subtle head tilt following stroke direction, and soft hair wind — then fades slowly over ~2s after leaving.
- **Directional cheek poke, combo & dwell nuzzle**:
  - Tapping the left or right cheek pushes the head slightly away directionally while her eyes glance back playfully with a rosy blush and closed pout; rapid taps (up to 3x within `3.2s`) deepen the shy nuance.
  - Lingering calmly near a cheek (`>= 0.55s`) leans gently *toward* the cursor with warm blush and relaxed eyes.
- **Hair, ribbon & cloth brush physics**:
  - Brushing across hair, ponytail, or bow tails drives bounded, damped velocity into native `p2l_physics_wind` (`|wx| <= 0.42`, moving all 21 hair/bow chains) and gentle `p2l_sim_wind` on the uniform/body, resetting cleanly to `(0, 0)` when the pointer stops.
- **Close gaze warmth**:
  - Lingering calmly near the face center (`>= 0.45s`) warms eye expression, adds subtle blush/smile, and softens autonomous micro-expressions (`0.45x`).
- **Non-clobbering taps (`maica gui/gui_app.py`)**:
  - Built-in `.p2lrt` taps now play brief local reactions on crown, nose, hair, and body without overwriting the active conversation emotion; PNG and Cubism 4 fallback hit handlers remain unchanged.
- **Calm idle vs livelier speaking blink cadence (`maica gui/live2d_web/src/p2l_adapter.js`)**:
  - Removed idle saccade-triggered blink assist (which had inflated idle blinking to **41/min**); built-in WASM `BLINK` now owns calm idle blinking (**14/min**, avg `4.32s`), idle saccade holds are relaxed (`1.7–4.0s`) and paused during speech.
  - Added speaking-only natural blinks (`2.2–3.4s`, guarded against mid-blink overlap) so Monika blinks livelier while speaking (**36/min** measured over 60s continuous speech).
- **Zero-occlusion Live2D stage clearance & waist-up framing (`stage_widget.py`, `companion_shell.py`, `avatar_live2d.py`, `p2l_adapter.js`)**:
  - In Qt 6, a translucent `QWebEngineView` hosts an internal `QQuickWidget` with `WA_AlwaysStackOnTop=True`, which paints over sibling raster widgets (`#latestCard` dialogue box) regardless of `raise_()`.
  - `StageWidget` now trims `avatar_stack` strictly above the resting `#latestCard` top edge whenever a non-PNG avatar widget is active in `stage` mode (leaving PNG mode's desk sprite and `split` mode untouched, and avoiding resize thrash during the 180ms reveal slide).
  - `EmbeddedLive2DDriver` forwards `stageVisibleRatio` to `p2l_adapter.js`, where `computeStageView` preserves Monika's visual scale and top headroom as a clean waist-up VN framing (`zoom` capped at `1.48x`) standing behind the dialogue card, with full `toRig()` pointer-interaction accuracy.
  - Rebuilt `maica gui/live2d_web/dist/` (`cubism4.es-CX1JNIMF.js`, `index-BP9-uMQD.js`).

## Known Limitations

- No `.p2lrt` model re-export was needed (`monika_master_a.p2lrt` is unchanged from `v0.23.2`).
- Note that `p2l_sim_wind` cloth response on the uniform top stays very subtle in the current `.p2lrt` rig while all 21 `p2l_physics_wind` hair/bow chains respond visibly.
- No proprietary Live2D Cubism Core artifacts, private state, or `_local/` files are included.

## Verification

- **Automated renderer & real-WASM tests (Node 24)**: `npm test` passed **45/45** (including zone mapping, headpat swipe threshold/afterglow/blink/neck/mouth safety, directional cheek poke/combo/nuzzle/close-gaze warmth, bounded real-WASM `p2l_physics_wind` sway + settle, 60s idle `14/min` vs speaking `36/min` blink cadence, and `computeStageView` waist-up framing + hit-coord accuracy).
- **Python & packaging tests**: `test_packaging_structure.py`, `test_live2d_p2lrt.py` (including multi-resolution Live2D dialogue-card clearance, reveal stability, and stage/split/PNG transitions), `git diff --check`, and full `run_isolated_tests.py --committed` offscreen regression.
- **Pending manual acceptance**: Live Wayland desktop verification of dialogue-box clearance, waist-up framing, blink cadence, headpat threshold/afterglow, cheek poke/nuzzle comfort, close-gaze warmth, and hair-brush physics feel in **MAICA** remains for user acceptance.
