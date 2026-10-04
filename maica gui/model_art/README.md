# Original model authoring sources

This directory is a production workspace for an entirely new Monika model.
It is not a runtime model directory, and its PNG files are not a finished
Live2D model. The old creator rig was only a renderer acceptance fixture;
none of its textures or meshes are used here.

## Current checkpoint

- One original concept illustration and fourteen independently generated component
  drafts are available under `monika_original/`.
- All fifteen selected files have an alpha channel. Their dimensions, content hashes
  and generation identifiers are recorded in `monika_original/provenance.json`.
- Components are not yet aligned. Their sizes differ; a shared canvas in the
  prompt does not guarantee pixel alignment in a generated image.
- The face draft was losslessly wrapped in PSD and successfully decoded by the
  official Cubism Editor 5.3.04 FREE under an isolated Wine 11.17 installation.
  After manual model-creation confirmation, the face became an editable ArtMesh
  visible in the official editor. Saving to the selected temporary `Z:` path was
  rejected by the editor's folder-access check. This does **not** prove a saved
  `.cmo3`, compiled `.moc3`, deformers, physics or export success.
- Modal confirmation/input automation remains unreliable on this Arch/Wayland
  host. Public accessibility and window-scoped input were tested; no editor
  binary was modified, decompiled or license-restricted feature bypassed.

Missing work includes concealed back-head coverage, lower-body coverage where
needed for the final frame, aligned assembly, real mesh/deformer authoring, corner forms,
physics, expressions, authored motions and actual runtime acceptance.

## Lossless PSD container

`psd_container.py` only converts file format. It preserves every decoded RGBA
pixel, dimensions and transparency in one editable, named PSD layer. It does
not resample, crop, composite, remove backgrounds, generate meshes or rig art.
The output must not already exist.

```sh
~/.venvs/maica-cli-gui/bin/python -B "maica gui/model_art/psd_container.py" \
  "maica gui/model_art/monika_original/layers/face-skin-v1.png" \
  /tmp/monika-face-import.psd
```

The serializer implements a small documented RGB/8-bit PSD subset using the
[Adobe Photoshop File Formats Specification](https://www.adobe.com/devnet-apps/photoshop/fileformatashtml/).
Cubism needs an explicit resolution resource in this tested import path;
an empty image-resource section was rejected. No Photoshop installation or
additional Python package is needed beyond the GUI's existing PySide6.

`test_model_art.py` verifies channel bytes against synthetic RGBA pixels,
invalid inputs, exclusive output creation, and the public source inventory's
dimensions, alpha and SHA-256 hashes. It does not read user configuration or
state, and passing it is not evidence of a complete model.

## Publication boundary

These original generated source images may be backed up with project source.
They are intentionally absent from the runtime package resource allowlist
until a new rig has passed visual and functional acceptance. Do not bundle the
temporary editor installation, paid SDK/Core binaries, the old acceptance
fixture, private profile, database, logs or conversation data here.

All asset generation used the built-in image generation tool, with the new
concept as the style reference. The production briefs are in
`monika_original/production_briefs.md`; no private conversation was used as
an image input. Generated drafts are not represented as human-painted layers.
