# v0.16.11 - One speech annotation boundary (preview)

- Reuse the existing streaming annotation parser for final TTS cleanup instead
  of one-pass, 160-character regular expressions. Long, nested and unclosed
  directions obey the same boundary in final-only and streamed speech.
- Keep bracketed/starred annotation content opaque, including interior backticks;
  suppress inline structured fields rather than reading their values.
- Omit complete inline/fenced code from final speech, retaining surrounding
  dialogue. Streaming code remains deferred to the authoritative final reply;
  unclosed code and raw structured JSON are not read as dialogue.
- Withhold internal debug/MTrigger tails across chunks and lines. Markers inside
  an opaque action or code span do not truncate following dialogue.
- Preserve chat body/metadata, sentence segmentation, bilingual decisions, ordered
  PCM/file playback and the existing controls. No new module, dependency, option,
  database migration or original Live2D authoring/activation.

## Validation and boundaries

Eight new negative tests reproduce the old cleaner/parser mismatch, with 25
failing assertions/subcases including final-only and blocked-stream playback.
Four further regressions cover unchanged bilingual dialogue, idempotent cleanup,
annotation separators, complete code-delimiter runs and debug-tail boundaries.
All 23 speech-integrity tests pass. Synthetic transports, fake players and
temporary files are used; no real audio or provider is involved.

The full clean-copy and committed-snapshot regression/smoke suites, isolated
startup, UTF-8/compilation/JSON/diff checks, public resource/credential audits and
exact-revision Linux/Windows CI are publication gates. Final outcomes and the
source asset digest are recorded in the Release body/publication receipt.
Offscreen tests and synthetic playback do not establish microphone, physical
output, real-provider timing or native input-method acceptance.

This is a source preview, not a Windows installer. Private configurations,
databases/WAL/SHM, backups, logs, voice caches, models and Cubism Core are excluded.
Roll back code to `v0.16.10`; no database migration is required.
