# Headbase17 partial-rig review

These are unchanged image captures from the actual embedded Qt Live2D renderer,
not generated preview portraits. Source: the official SDK4 export from
`monika-original-headbase17.cmo3`, with the separate runtime physics/expression
recipes. The local source and compiled binaries are recorded by SHA-256 in
`../../authoring_checkpoint.json`; Core and model binaries are not distributed.

- `neutral.png`: neutral expression, with local idle movement still enabled.
- `playful.png`: authored wink expression; the other eye retains automatic blink.
- `speech-100.png`: synthetic mouth amplitude 1.0 while holding that expression.

The model is **not accepted as finished**. Whole-head scale and the long ponytail
improve the silhouette, but the neck/collar join, small hands and face polish
remain visible problems. The head base combines skin, bangs, side locks and bow;
these hair/ribbon pieces do not yet have independent physics. No authored wave
or final head-turn anatomy is claimed. The next neck texture is not a verified
repair until remeshing and a fresh exported render pass.

Technical checks passed: 729 eye/gaze combinations, 78,732 combined head/brow/
eye/mouth poses, ten actual SDK expressions, 78 wink/blink samples, five synthetic
mouth-amplitude values, stop and rapid neutral reset. Finite vertices and correct
parameter values are not evidence of aesthetic quality or real TTS acceptance.

Use a normal alpha-compositing viewer. RGB values under zero/near-zero alpha may
appear as colored fringes in tools that do not composite transparency correctly;
the opaque Qt checkerboard review showed no such visible fringe. Do not confuse
that display artifact with the genuinely visible neck/collar seam.
