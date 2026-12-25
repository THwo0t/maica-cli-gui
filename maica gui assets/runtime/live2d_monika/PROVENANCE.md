# Original Monika Live2D Avatar (`monika_master_a.p2lrt`)

This bundled runtime asset provides MAICA's preferred embedded Live2D avatar
without requiring Live2D Cubism Core or any external model download. The
classic MAS PNG sprite renderer remains intact as an automatic fallback (for
example, in offscreen environments or if WebGL fails) and as a manual backend
option in Settings -> Avatar.

## Source

- **Artwork**: Original Master A Monika concept illustration (`832 x 1248`,
  front symmetrical knees-up A-pose) developed collaboratively for this project
  and decomposed into a 38-layer RGBA Live2D kit aligned to the approved master
  (`blush_r`/`blush_l`, cleaned bangs, smooth anatomical neck, upper-only
  eyelashes, open mouth/teeth/tongue, and closed eyelids).
- **Rigging and Export**: Rigged with PSD2Live v4.0.0 (`modern-standard`
  preset) with tuned side-profile/upward deformation, calibrated 3D nose
  parallax across 24 non-neutral `(AngleX, AngleY, BodyLean)` keyforms, 21
  physics chains, 2 live cloth simulations, 5 expressions (`smile`, `sad`,
  `angry`, `surprised`, `shy`), 5 motion clips (`Idle`, `Blink`, `Nod`,
  `Shake`, `Talk`), and 2 hit areas (`HitAreaHead`, `HitAreaBody`). Exported
  losslessly to `monika_master_a.p2lrt` (`1664 x 2496` canvas, 69 parameters).
  In `v0.23.0`, 11 hero facial/neck layers were polished (3x crisp closed
  eyelids and mouths, smooth neck shading, soft upper-sclera shadow, refined
  emerald irises with consistent upper-left catchlights, and eyelash alpha
  defringing), 18 upscaled hair/bow/uniform/limb layers received a subtle
  clarity/defringe pass, rig modifiers (`m2`, `m6`, `m11`, `m15`, `m19`, `m28`,
  `m34`, `m35`) were tuned, and the `.p2lrt` was re-exported losslessly.
  In `v0.23.1`, `nose.png` was upgraded 3x (`114x165`) with soft straight-alpha
  sculpted shading anchored to the original alpha centroid, `mouth_close.png`
  was rebuilt as a continuous `216x48` rose-terracotta smile ribbon with an
  expanded `72x16` rect for 520px desktop legibility, and the `.p2lrt` was
  re-exported losslessly (`losses: []`).
  In `v0.23.2`, Monika's mouth was remodeled into a sculpted 3x 5-layer kit
  with clean alpha masking (`mouth_open.png` `312x216` without outer blush so
  teeth/tongue clip cleanly, `mouth_close.png` `216x48` with subtle cupid's
  bow and sheen, `tooth_t.png` `174x42`, new `tooth_b.png` `150x30` natively
  classified as `role=tooth_b`, and dual-lobe `tongue.png` `243x108`), mouth
  meshes were upgraded (`ArtMeshToothB`: `52`, `ArtMeshToothT`: `80`,
  `ArtMeshTongue`: `45`, `ArtMeshMouthOpen`: `93`, `ArtMeshMouthClose`: `93`),
  `m19` (`mouth.outline`) and `m9` (`face.neck`, which sheared `ArtMeshNeck`
  mid-band oppositely under `AngleZ` tilts) were disabled, `neck.png`'s collar
  blend was smoothed, `m7` (`teeth=16`) and `m22` (`share=20.0`) were tuned,
  and the `.p2lrt` was re-exported losslessly (`losses: []`, 3.18 MB).
- **Runtime**: Played locally by the MIT-licensed `p2l-runtime` WebAssembly
  module and player (`maica gui/live2d_web/src/p2l.js` and
  `maica gui/live2d_web/public/p2l_runtime.wasm`), driven by `p2l_adapter.js`
  with closed-at-rest varied emotions (`neutral` startup, open mouth reserved
  for speech and brief reactive `surprise`/`chuckle`/`cheer` gestures),
  non-locking base-parameter pose/blink/resting-mouth composition (tightened
  `AngleZ` limits `[-6.5, 6.5]`, clean speech handoff without double-adding),
  eye-led soft mouse gaze centered on eye level (built-in `LOOK` disabled to
  avoid ±30° corner head roll), saccade-and-hold eye darts with blink assist,
  closed high-frequency autonomous micro-expressions, organic idle life,
  enriched 5-vowel speech cadence, smooth gaze return, emotion-transition
  micro-accents, quiet-time spontaneous habits, 9 procedural gestures
  (`nod`, `wave`, `surprise`, `pout`, `chuckle`, `sigh`, `blush_away`, `think`,
  `cheer`), and (`v0.23.3`) zoned pure animation/expression/physics mouse
  interaction (thresholded headpat with afterglow, directional cheek poke/combo
  and dwell nuzzle, close-gaze warmth, bounded `p2l_physics_wind` hair/bow
  brushing, gentle `p2l_sim_wind` body breeze, and non-clobbering local taps).
- **Mapping**: `maica_avatar_map.json` maps all 10 MAICA standard emotions
  (using non-locking parameter sets with `expressions: []` so baked presets
  cannot freeze blinking or prop the mouth open) and 9 standard actions (with
  non-`Talk` clip fallbacks).

## Separation and Licensing Notes

- No proprietary Live2D Cubism Core (`live2dcubismcore*.js`), `.moc3`, or
  `.model3.json` files are included here or in the packaged renderer.
- Existing upstream MAS PNG sprites remain untouched as fallback artwork.
- The earlier paused authoring checkpoint in `maica gui/model_art/` remains
  untouched.
- All files in this directory are hash-pinned in
  `maica gui/package_manifest.json`.
