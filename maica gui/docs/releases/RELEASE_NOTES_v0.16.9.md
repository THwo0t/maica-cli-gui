# v0.16.9 - Pressed Pages that fit (preview)

- The existing keepsake preview adapts to its actual viewport, accounting for
  device pixel ratio. Long pages scroll vertically without horizontal cropping.
  Window resizing scales the cached image, not the text layout or draft.
- Before allocating a PNG, reject layouts taller than 4096 logical pixels.
  A valid tall passage remains editable and exportable in full as UTF-8 text.
  The prior preview is cleared rather than showing an obsolete image. No words
  or blank lines are silently removed; the existing character limit is unchanged.
- PNG and UTF-8 export use QSaveFile with direct-write fallback disabled. Failed
  PNG encoding, short text writes and failed commits do not truncate a previous
  export. Nothing is saved before explicit destination selection.
- No new permanent control, runtime module, dependency, model request, database
  write, schema change or original Live2D work.

## Validation and boundaries

An isolated synthetic reproduction found narrow-window horizontal scrolling,
an 815,834,880-byte raster request from a 2205-character blank-line-heavy passage
(intercepted before allocation), and a failed PNG write replacing an existing
synthetic file. Seven new regressions cover these behaviors and failure recovery.
All 15 product tests pass at default and doubled Qt scale factors, using temporary
files and synthetic passages rather than private conversation content.

The full clean-copy regression/smoke suite, isolated launcher, UTF-8/compilation
and diff checks, 197-resource manifest and 324-file working source audit pass.
A synthetic 760 x 560 offscreen screenshot also confirms readable preview fit.
Publication additionally requires committed-snapshot tests and all exact-revision
CI gates; the working-preview archive is not a Release asset. Final outcomes and
source-asset digest are recorded in the Release body/publication receipt.
Offscreen layout and fault-injection tests are not native desktop,
microphone, real-provider, acoustic or Windows hardware acceptance.

This is a source preview, not a native Windows installer. Private configurations,
databases/WAL/SHM, backups, logs, models, Cubism Core and voice caches are excluded.
Roll back code to `v0.16.8`; no database migration is required.
