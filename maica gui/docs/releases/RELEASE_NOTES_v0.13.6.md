# v0.13.6 - Bilingual context and effective settings

- Memory, SFE facts, summaries and event context use one budgeted translation
  call after cache lookup. Failures skip cross-language sources with safe debug
  reasons; cancellation still propagates. Translation usage joins the turn commit.
- New defaults: context_translation_max_items=24, context_translation_max_chars=6000,
  mfocus_enabled=true. Translation/rewrite prompts now have native Chinese variants.
- English/Chinese example banks remain separate, unknown examples are skipped and
  mismatched notes do not leak into the other language. Core bank content untouched.
- Zero sample count/reference weight prevents retrieval and example injection.
  Weight affects prompt reference strength only; rankings/thresholds are independent.
  Candidates are capped at three and the model may adopt zero to three.
- GUI preserves legitimate zero values. Active speech/turns retain config snapshots.
  MFocus's off switch is effective. Old response_planner_examples_* keys remain
  readable but generate a deprecation warning instead of masquerading as controls.
- Style tools accept messages and conversations, populate the published schema's
  required columns, infer language, mark heuristic/unreviewed provenance, deduplicate
  imports, and restore stats/max-length sample commands. No bundled DB was rewritten.
- Standalone pet no longer imports or starts an Engine. Manual, session-only linking
  uses a bounded same-user local socket to the running GUI. It exposes only a spire
  request and a reply, not file tools or independent permissions.
- Pet Quit no longer exits its hosting GUI. KWin is explicit opt-in; disable removes
  only its own rule. Alpha scanning uses direct pixel bytes, expressions are warmed
  in small queued steps, and Chinese text wraps without requiring spaces.

## Validation and compatibility
- Eleven new deterministic language/config/style/pet tests plus the preceding 75
  regressions and clean-copy Qt/smoke suite. No private DB/config/key accessed.
- Old memory format and original core examples preserved. Style schema changes are
  additive when an explicitly chosen style DB is opened, not applied by these tests.
- Pet linking is session-only and never launches the GUI or calls an API by itself.
- Preview status inherited from v0.13.5: real TTS/VTS/Cubism/Windows acceptance is
  pending. Automated loopback IPC tests are not real-account dialogue tests.
