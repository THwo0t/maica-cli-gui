# v0.15.0 - Responsive Live2D

## Changes

- Cache only real Cubism parameters; missing IDs no longer become fictitious
  controls. Honor declared lip-sync groups and converted legacy mouth IDs.
- Smooth expression parameters and preserve parameter-only expression mappings.
  Release controls to the model's own animation rather than freezing idle mouths.
- Coalesce audio bursts at up to approximately 60 updates per second; suppress
  duplicate emotion/mouth commands. No delay is added to chat or audio playback.
- Fit the avatar to its actual viewport, use pixel coordinates for mouse focus,
  pause rendering when hidden/minimized and resume with a bounded animation step.
- Add deterministic JavaScript/Qt regressions and an isolated real-model probe.
- Record the v0.15 product roadmap and refresh the current-version documentation.

## References and validation

Architecture reference: [AIRI](https://github.com/moeru-ai/airi) at revision
`87230a0d4f33eefd2b976c41c4a989b0bf1046ce`. Its model lifecycle and independent
performance clocks informed the design; implementation here is original.

Real model: Monika talk, published by
[ZeloAn](https://www.zeloan.net/modeldl.html), using the creator's VTube Studio
download and official Cubism Core. These files stay outside Git and the release.
This does not establish redistribution or commercial rights for either asset.

Native Arch/Wayland acceptance checks actual rig loading, viewport scale, a real
mouth parameter opening, hidden pause and visible resume. An offscreen software
WebGL run lost its graphics context; it is not counted as native visual acceptance.
No private chat configuration, memory, diary or cloud API was used by the probe.

The downloaded converted rig has legacy parameter names and no authored motion
or expression files. Model-specific compatibility and a usable setup preview are
the next increment, not features claimed complete here. Real TTS playback and
Windows/native packaging remain separately unverified for this increment.

## Compatibility

No database migration, prompt change, private configuration rewrite or new
Python dependency. PNG/VTS fallback and existing sandbox boundaries remain.
Rollback code with the previous Git tag; user data is unchanged. This is a preview
increment while full model/setup and product acceptance are still in progress.
