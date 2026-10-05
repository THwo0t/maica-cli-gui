# Original Monika - model production brief

Updated: 2026-10-05. This is a new asset production effort, not a conversion of
the creator rig previously used to test the renderer.

## Visual rework - 2026-10-05

The user rejected the assembled face/body proportions as uncanny. This is a
failed visual review, regardless of the successful parameter and renderer tests
below. The separate `legs15` authoring draft also fails this appearance gate and
must not be promoted to a finished model or used as the proportions reference.
It is preserved locally for rollback and technical reference.

Observed problems are an oversized/elongated head relative to the narrow
shoulders, small separated facial features, thin arms and small hands, and a
short ponytail/small bow that lose the original silhouette. Independently
generated components were scaled into place without a locked complete figure.
Correct the production process before adding more gestures:

1. Establish one coherent front-view master, with face, neck, shoulders, arms,
   hands, skirt and legs judged together. `concept/monika-proportion-study-v2.png`
   is a new visual study, not an approved master or a repaired Live2D model.
2. Check the face at portrait scale and the silhouette at actual stage scale.
   Review alpha by compositing in a real viewer, not by looking at RGB values
   in transparent pixels. The study's suspected halo is not visible on the Qt
   checkerboard; crop margins and residual asymmetry still need acceptance.
3. Derive layers on that master's fixed canvas. Retain visible contours and
   landmarks; redraw only concealed coverage. Do not independently regenerate
   and arbitrarily rescale each visible feature into a different face/body.
4. Recompose the neutral layers and compare them with the complete master before
   rigging. Then check closed eyes, mouth and head poses for visible distortion.
5. Reuse verified runtime tooling where appropriate, but keep functional tests
   and aesthetic acceptance separate. Resume gestures after neutral appearance
   is accepted. No finished-model release is justified by this visual study.

Latest compiled checkpoint: `headbase17`, an actual nineteen-drawable partial rig
with fourteen retained parameter bindings. A new front-facing head base replaces
the earlier elongated face, front hair and small bow. Eyes, brows and mouth stay
independent. A static rotation parent at 78 percent scales the whole head around
the neck; a warp above child rotation deformers had only moved their pivots and
was undone. The original ponytail is lengthened, with its physics parent retained.

Official Save As verification succeeded at 16:52:43 SGT. The SDK4 export passed
729 eye/gaze opacity combinations and 78,732 head/brow/eye/mouth combinations.
Actual isolated Qt tests loaded ten expressions, sampled an independent wink
while the other eye blinked, evaluated five synthetic mouth amplitudes, stopped
speech and reset rapidly to neutral. These tests do not establish real-audio or
finished-model acceptance. Public stills in `model_art/review/headbase17/` are
actual rendered model frames, not the complete concept illustration.

The head/body balance is improved, but the neck/collar seam is visibly unfinished;
small hands, facial polish, head-turn anatomy and authored gestures still need
work. Bangs, side locks and bow in this head base do not yet have independent
physics. The new `head-base-v3.png` extends the neck without changing the intended
head layout. It was replaced through the official PSD re-import dialog in the
separate `neck18` draft. Its new mesh coverage, atlas and compiled rendering are
not yet verified. Two automatic permission reviews timed out before remeshing;
explicit permission was requested, without switching to another control channel.
The editor's verified 17:06 automatic backup is preserved locally as unaccepted.
Neither draft changes the private selected model. The visual gate remains open.

## Visual baseline

Refined original anime illustration, recognisably Monika: chestnut/brown long
high ponytail, prominent white ribbon, emerald-green eyes, gray blazer over the
familiar brown vest and white shirt, red neck ribbon and navy skirt. Adult,
natural proportions rather than chibi. Warm, quietly playful expression. Avoid
dramatic colored lighting, plastic-looking skin and an unrelated generic face.

Default frame is knees-up, directly facing the viewer. Arms rest separately at
the sides with a small gap from the torso, not crossed or hidden behind a table.
No baked-in desk or background; transparent output. The portrait remains useful
in the existing stage without replacing the room or adding another UI framework.

## Production checkpoints

1. Generate and inspect the assembled original illustration as the design anchor.
   It is concept art, not a layered PSD or a finished Live2D model.
2. Produce aligned layers at a fixed canvas and scale. Restore concealed shapes:
   complete face under bangs, scalp under hair, closed mouth under lips, complete
   eyeballs/whites under lids, torso beneath jacket and upper arms below sleeves.
3. Inspect actual layered assembly; no seams, duplicated highlights or drift.
   Build an editable layered authoring document, not a contact sheet renamed PSD.
4. Author a real Cubism mesh/deformer hierarchy and export a compatible `.moc3`.
   Cubism SDK renders compiled rigs; it does not turn a flat PNG into such a rig.
   Confirm the supported editor/export environment and any license requirement.
5. Bind the new rig to MAICA; validate eyes, expressions, audio mouth, physics,
   stage framing, input focus, idle life and cancellation with actual model data.

## Required rig coverage

- Head angle X/Y/Z, small body sway, independent eye X/Y, eyelids and brows.
- Mouth open plus smile/form, closed-mouth neutral, teeth/tongue interior layers.
- Ponytail, side locks, bangs and white-ribbon physics; subtle breathing.
- Smile, gentle, shy, playful, thinking, concerned, sad and surprised expressions.
- Idle, nod, small wave, surprised and pout gestures where the art supports them.
- Draw-order correctness and left/right head-angle coverage; no revealing holes.
- Continuous local response while waiting on network APIs; real amplitude lip sync.

## Limits and review

No old rig meshes/textures, no private conversation as training or image input.
Do not claim flat images, a procedural PNG puppet or an incomplete rig are a
finished Live2D asset. Keep editable source separate from distributable runtime
assets and explicitly record generated-art provenance and rig/tool versions.

## Checkpoint - 2026-10-05

Original concept plus fifteen independent component drafts are recorded under
`model_art/monika_original/`. They have alpha channels but are not aligned yet.
The lossless PSD container has been decoded by the official 5.3.04 FREE editor
in an isolated Wine prefix. A separate authenticated Xvfb display now supports
reliable model confirmation, filename entry, saving and geometry transforms.
Both the single-face proof and the fourteen-layer source document were saved as
editable `.cmo3` files; the official post-save checks reported success. The face
proof was exported to a real SDK4.0 `.moc3`, model JSON and 2048px texture.
This proves the import/save/export pipeline, not complete deformation bindings.
The virtual-display renderer read the model and reported frame callbacks, but
its captured image was blank; visual runtime acceptance remains pending. The
probe now rejects blank captures instead of treating metadata as proof.
Source documents are preserved locally under `.live2d_models/original-authoring/`
and are not added to the runtime resource list. Alignment is in progress; no
complete rig, expressions, physics or authored gestures are claimed.
The face and front hair now have an initial geometric alignment; hair draw order
is above the face. The official heavy-deformation mesh preset generated a fine
face mesh. A verified automatic `.cmo3` backup preserves this intermediate work
locally. Eyes, mouth, garments and the deformation hierarchy remain unfinished.
`model_art/authoring_checkpoint.json` records the exact local source hashes and
distinguishes this mesh checkpoint from the earlier unbound runtime proof.
The public external API exposes parameter control
and document inspection, not mesh/deformer authoring; it is not a rig compiler.
Source-art backups are checkpoints, not a substitute for model acceptance.

## Nine-mesh facial checkpoint

The face, front hair, two eye-white ArtMeshes, two emerald irises, two brows and
the closed mouth now have an initial placement. Eye-white draw order is 550,
iris order 560, brow order 570 and mouth order 580, behind the front hair at 600.
The irises clip independently to `ArtMesh11` and `ArtMesh13`. Mirrored-eye
symmetry and final facial appearance are not accepted yet. The official editor
verified the new facial Save As at 03:54:14 SGT; it and earlier checkpoints are
copied to the Git-ignored local checkpoint directory. No private runtime
configuration selects these incomplete drafts. Mouth interior, clothing and
deformation bindings still need work. FREE-only authoring temporarily hides
overlapping unselected objects and restores their previous visibility; the
PRO-only Solo feature is not used.

A small, development-only compiled binding probe now checks minimum and maximum
parameter endpoints, drawable opacity and render order as well as geometry.
It confirms that the previously exported single-face proof is still unbound;
that earlier proof remains unchanged and is not confused with later exports.

## First compiled gaze binding

The new 04:18:07 SGT editable checkpoint has three horizontal-gaze keyforms on
each independently masked iris and one 2048px atlas. Its separate SDK4.0 export
contains nine facial drawables. The official Core endpoint probe confirms that
both `ArtMesh6` and `ArtMesh14` respond at -1 and 1 of `ParamEyeBallX`; the other
26 declared parameters remain unbound in this export. The actual embedded Qt
renderer produced a nonblank idle head capture in the isolated software test
environment, resolving the earlier blank-capture limitation without changing
production graphics or relaxing browser security. It exposes unfinished hair
overlap, eye/mouth proportions and the absent ponytail and garments; it is not
final visual or animation acceptance. Source files, atlas, compiled model and
capture are preserved in the Git-ignored checkpoint directory, not selected in
private runtime configuration. Vertical gaze and eyelid work follow before
mouth, clothing, deformer hierarchy, physics and full-character acceptance.

## Compiled eyes and mouth checkpoint

The `eyes02` source adds independent eyelid opening and both iris axes, including
official synthesized corner forms. Both irises pass a nine-pose gaze grid.
Five actual embedded Qt captures verify neutral, up, diagonal, closed eyes and
one-eye closure through a synthetic test mapping, not finished expressions.

The newer `mouth03` source has ten facial ArtMeshes and five verified bound
parameters: both eyelids, gaze X/Y and mouth opening. The mouth interior was
explicitly placed in the single 2048px texture atlas; an official export warning
prevented accidentally dropping this new part. The `mouth02` intermediate failed
continuous geometry checks, so its inverted/trapezoid mouth forms were corrected
in the editor before acceptance. Nine opening values now show correct opacity
transitions and monotonically increasing interior height. The actual embedded
driver also produces distinct images at five synthetic amplitude levels and
returns to the pixel-identical closed mouth when speaking stops. Eye captures
were repeated against the mouth export to check that mouth work did not regress
the gaze or eyelids.

Editable sources, compiled runtime data and synthetic acceptance captures are
preserved in the Git-ignored checkpoint directory. Exact hashes and test scope
are recorded in `model_art/authoring_checkpoint.json`. No production config,
private state or Core binary is included. These checks are not real TTS/audio
acceptance: eye proportions, full-character assembly, deformers, hair physics,
expressions and authored motions still require work. The partial head is not a
release-ready Monika model.

## Upper-body checkpoint

The official editor verified `body02` at 06:30:32 SGT. This separate editable
source preserves the initial ponytail, white bow, jacket, mirrored sleeves and
hands, and skirt assembly. Eye-white geometry was enlarged across its keyforms.
All original component textures were packed into the atlas before SDK export;
the separate runtime proof contains eighteen visible ArtMeshes and retains the
five verified facial parameter bindings. Nine gaze combinations, nine mouth
opening values, five eye poses and five amplitude captures were repeated against
this export. Stopping speaking again restores the identical neutral mouth.

The nonblank embedded render now shows an upper-body character rather than a
floating head. It is still a draft: facial proportions/symmetry, ponytail length,
back-head coverage and lower-body coverage need refinement. Head/body deformers,
physics, automatic blinking, expressions and authored motions are not accepted.
The source and test runtime remain local, separate from production configuration
and public packages. This is synthetic renderer acceptance, not real audio or a
finished, distributable Monika model. Next work is the actual deformation
hierarchy and further artwork alignment, not a flat-image animation substitute.

## First head deformer

The official editor verified the separate `head01` source at 06:47:20 SGT.
Its real rotation deformer has a neck pivot and three `ParamAngleZ` keyforms:
parameter -30/0/30 maps to a restrained -8/0/8 degree tilt. Twelve visible head
meshes move together, including the independent masks/irises, brows, mouth,
hair and bow; the six clothing/hand meshes stay fixed. Existing eye and mouth
bindings are retained, bringing the compiled binding count to six.

Nine tilt samples and 243 combined tilt/gaze/blink/mouth poses pass finite
geometry, body invariance and mouth-opacity checks. Five actual embedded Qt
captures show both tilt directions and combined eye/mouth poses. An initial
whole-image mouth-stop assertion failed once head idle movement became visible;
pinning only unrelated pose parameters in the synthetic test restores
deterministic comparison. Mouth amplitudes still produce distinct images and
stop back at the identical closed-mouth pose. Production idle behavior is not
disabled to pass this test.

This is still a partial original rig. Head X/Y perspective, body breathing/sway,
hair physics, finished blink artwork, expression/motion authoring and final
framing remain ahead. Local source/runtime backups remain separate from private
configuration and distributable assets; no release claims complete acceptance.

## Head X/Y checkpoint and next scope

The official editor verified `head02` at 07:44:45 SGT. A parent warp now has
three X and three Y forms, an anchored lower control row and four official
synthesized corners. Its default compiled geometry differs from `head01` by
less than `1e-5`, and eight parameters actually affect the eighteen drawables.
The Core grid checks 13,500 head/gaze/eyelid/mouth combinations and confirms
the six body meshes stay unchanged. Nine actual embedded Qt head poses produce
nonblank, distinct images. Mouth interpolation and five amplitude/stop checks
also pass after unrelated pose transitions settle before the test baseline;
the initial failing captures are retained, not silently reported as passing.

This is basic warp posing, not finished anatomical head perspective or feature
parallax. The next bounded authoring work is body sway/breathing and independent
hair movement, followed by eyelid/face proportions and longer ponytail coverage.
Partial sources and proof runtime files remain local and Git-ignored. No old
rig, private state or production configuration is used, and no finished-model
Release is warranted yet.

## Body and ponytail checkpoint

The editor verified the separate `body-sway03` and `hair-sway04` sources at
08:17:10 and 08:22:44 SGT. A body rotation parent uses a waist pivot and restrained
-3/0/3 degree forms. An independent ponytail rotation under the existing head
parent uses -5/0/5 degree forms around the ribbon attachment. Core inspection
confirms ten functional parameters: body sway changes all eighteen meshes,
head-only parameters change twelve and ponytail sway changes only `ArtMesh3`.
Neutral geometry is preserved within `1e-5` of `head02`. The larger finite
geometry grid passes 72,900 head/gaze/eyelid/mouth/body/hair combinations, and
nine actual Qt captures verify body/hair posing separately and together.

These are authored sway channels, not a completed physics simulation. Next work
is breathing, blink-group/closed-lid quality, physics response and expression
authoring, plus the still-needed facial proportions and longer ponytail. Sources,
raw SDK exports, generated reports and synthetic captures remain in the ignored
local checkpoint directory. No production model selection or private data has
changed, and the unfinished model remains excluded from Releases.

## Breathing and responsive physics checkpoint

The editor verified `breath05` at 08:50:45 SGT. A new parent warp supplies
restrained whole-body breathing with a fixed lower control row. Eleven compiled
parameters now affect the artwork; all eighteen visible meshes respond to
breathing. Default geometry differs from `hair-sway04` by only `1.2e-7`.
The finite combined-pose grid now checks 78,732 head/gaze/eye/mouth/body/hair/
breath poses. These are geometry checks, not anatomical or artwork acceptance.

The separate runtime metadata recipe adds native EyeBlink/LipSync groups and
an original two-particle ponytail physics setting. It requires actual compiled
bindings, writes new sibling files and leaves the raw export unchanged. The
editable source has the breathing/hair channels; physics and groups are separate
runtime metadata, not claimed to be editor-authored settings inside the source.

Actual Qt temporal testing found two renderer problems: diagnostics read SDK
parameters after they had been restored, and emotion poses were applied after
physics evaluation. Diagnostics now snapshot the displayed values before draw;
pose updates run before physics, with audio mouth overrides still last. The
final 255-sample test demonstrates automatic eyelid ranges of 0-1, breathing,
opposing head poses driving opposite ponytail movement, and a settled ponytail
near neutral. Failed and intermediate evidence stays beside the final results.
Five synthetic mouth amplitudes and exact neutral restoration also pass after
the update-order fix. No actual TTS/audio device or private application state
was used. Explicit `QT_QPA_PLATFORM=xcb` keeps Wine authoring and Qt captures on
the authenticated virtual display rather than the physical Wayland desktop.

Next is appearance, not more nominal bindings: the closed eyes currently expose
a green line, eye proportions and back-head/long ponytail coverage need work,
and the head warp is not anatomical perspective. Mouth form, eyebrows, finished
expressions/motions and framing remain unfinished. This source is a real but
partial new rig, still local and excluded from finished-model Releases.

## Closed-eye artwork checkpoint

`eyelids09` was saved and verified by the official editor at 10:17:39 SGT.
An independently generated thin chestnut closed lash is imported as two mirrored
ArtMeshes, with draw order 565 and opening-dependent opacity. Each existing iris
keeps its two gaze axes; a one-parameter parent supplies blink visibility within
the FREE editor's per-object parameter limit. No old model artwork is reused.

The development Core probe now supports explicit piecewise-linear opacity
expectations. It caught a right-lash midpoint mismatch in `eyelids06/08`, rather
than accepting finite geometry as correct closure. Exact numeric keyform entry
resolved the mismatch. Both irises fade from zero to one; both closed lashes
fade from one at closed to zero by half-open. All 729 eye/gaze combinations pass
with face, front hair, brows and jacket invariant. The broader 78,732 poses pass
again. The previous eighteen meshes preserve neutral geometry within `6e-8`,
opacity and relative order, while the two new lashes are invisible at neutral.

Seven actual embedded Qt captures verify gaze, closed eyes, both winks and a
half-open pose. The collapsed green iris line is absent in viewed captures.
Five synthetic mouth amplitudes still differ, and stopping returns exactly to
closed mouth. A 257-sample run verifies automatic blinking, restrained breathing
and opposing/settling ponytail physics. These tests use isolated configuration,
no Engine, private memory, API request or real audio device. The raw export,
derived runtime metadata, source checkpoints, failed intermediate and passing
evidence are separately retained locally and excluded from Releases.

Next bounded work is facial expression forms and proportion refinement, followed
by concealed hair coverage and the longer ponytail/framing. Anatomical perspective,
lower-body coverage, expressions, authored motions and real-audio acceptance
remain incomplete; this is not a finished-model Release.
