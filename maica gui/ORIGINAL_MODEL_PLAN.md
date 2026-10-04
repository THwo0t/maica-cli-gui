# Original Monika - model production brief

Updated: 2026-10-05. This is a new asset production effort, not a conversion of
the creator rig previously used to test the renderer.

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

Original concept plus fourteen independent component drafts are recorded under
`model_art/monika_original/`. They have alpha channels but are not aligned yet.
The lossless PSD container has been decoded by the official 5.3.04 FREE editor
in an isolated Wine prefix. Manual confirmation created an editable face ArtMesh
in the actual editor. A subsequent save was refused by its folder-access check;
modal input automation remains unreliable. No saved `.cmo3`, compiled `.moc3`
or complete rig is claimed. The public external API exposes parameter control
and document inspection, not mesh/deformer authoring; it is not a rig compiler.
Source-art backups are checkpoints, not a substitute for model acceptance.
