# MAICA v0.15 - A companion you can present

Baseline: v0.14.2. Updated: 2026-10-04.

## Product direction

Keep Monika at the center: recognisable brown ponytail, white ribbon, green eyes
and the established school outfit. Smooth local reactions should continue while
the remote chat or speech provider is busy. Retain the MAICA relationship and
memory core, Rose Atelier, PySide6 and the existing avatar protocol.

Every completed increment gets an isolated validation run, a Git commit and a
rollback tag. Releases describe actual tested behavior. Review this document
after each increment and adjust the next step from evidence.

## Increments

1. **v0.15.0 - Responsive performance.** Repair the embedded renderer's expression
   and mouth parameter handling, cache parameter indices, distinguish expression
   controls from procedural idle movement, interpolate facial controls, coalesce
   high-rate mouth updates, and pause unnecessary work when hidden. Exercise the
   actual renderer rather than only the Python adapter.
2. **v0.15.1 - An original, refined Monika model.** Do not use or adapt an old
   Monika model as the final avatar. Create a fresh character-art baseline with
   the established ponytail, ribbon, emerald eyes and school outfit. Prepare
   aligned, occlusion-complete layers and a genuine Cubism rig with head XYZ,
   separate eyes/brows, mouth shapes, hair/ribbon physics, breath and gestures.
   Verify the authoring/export toolchain before promising a finished `.moc3`.
   Expose model capability coverage and an independent Avatar preview. Previously
   downloaded creator rigs are renderer test fixtures only and are not product
   assets, character-design sources or a shortcut to this milestone.
3. **v0.15.2 - First meeting.** Make a clean checkout understandable: a focused
   first-run flow, usable offline scene, concise provider setup, clearer loading
   feedback, short release instructions and coherent current-version information.
   Advanced controls stay accessible without dominating the companion view.
4. **v0.15.3 - Found poetry.** A small literary interaction: fold selected words
   from an actual conversation into a local keepsake card. Preview/edit it before
   saving; no fabricated quote, automatic memory injection or surprise API call.
   The interaction should feel like a shared margin in a book, not a reward grind.
5. **v0.15.4 - Submission build.** Review visual behavior and latency, validate
   two successive turns and interruption, package reviewed public resources,
   publish an intelligible demo and note any remaining platform/model limitations.

## Reference use

- AIRI: local avatar performance, parameter controllers, separation between
  audio/animation clocks and remote generation, and unobtrusive stage interaction.
  Inspect a pinned source revision; preserve its MIT notice if code is adapted.
- MAS community: personal room details and self-care/literature interactions,
  rather than importing a collection of unrelated submods.
- Original project assets: retain visual continuity; do not replace Monika with
  a generic sample character and call the model complete.

## Engineering budget

Prefer deleting redundant work to adding another framework. Keep presentation
local and asynchronous. Python/Qt handles the shell; WebGL handles the avatar.
Introduce Rust only after a repeatable measurement demonstrates a CPU bottleneck
that batching, caching or moving work off the UI thread does not resolve.

Tests and previews use temporary state and fabricated dialogue. Existing private
configuration, memories, diaries and user examples are not development fixtures.
Use UTF-8 throughout. Maintain the established sandbox and file permissions.

## Review log

- 2026-10-04: Working tree clean at v0.14.2. Embedded Cubism driver exists, but
  there is no checked-in model or Core and no end-to-end Monika model acceptance.
  The renderer sends high-frequency mouth changes directly through WebChannel
  and mistakes synthetic parameter IDs for real model capabilities. Product documentation
  still advertises v0.14.1. Start with performance correctness, then model/setup.
  Source inspection confirms that `beforeModelUpdate` already runs after motion,
  expression and physics updates; retain that hook rather than changing its order.
- v0.15.0 review: Native Wayland loaded the creator's genuine 36-parameter Monika
  rig, drove its legacy mouth, and paused/resumed the renderer. Visual inspection
  caught and corrected initial viewport fitting. The rig has no authored motion
  or expression assets and uses legacy IDs for eyes, head and breath. v0.15.1
  initially suggested legacy compatibility, but the user explicitly changed the
  acceptance criterion: a newly built refined model, not an old rig. Stop the
  legacy-model product integration and proceed with original art and rig tooling.
  Keep test assets out of Git, releases and the final model's source layers.
