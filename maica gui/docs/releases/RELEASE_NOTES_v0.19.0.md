# v0.19.0 - Give you this song (preview)

**Menu > Listen together** opens a quiet, reusable listening desk. Deliberately
choose a local WAV, MP3, FLAC or Ogg/Opus recording, then Play. Selection never
autoplays. Position, seeking, pause/stop and a modest session-only volume use the
existing Qt multimedia dependency, not a music account or download service.

- Optional **Share this thought** sends only the title and personal association
  you fill in, using the existing Engine, reply-language, cancel and TTS chain.
  File paths, audio, tags and cover art are not sent or analyzed. No invented
  listening experience is requested. Sharing without playback is supported.
- Music yields to owned TTS/microphone activity. Old speech completions cannot
  release a newer focus owner. Manual pause/stop and closing prevent automatic
  resumption; reopening preserves the session draft, not playback intent.
- Busy/IME checks retain the main draft, images and local thought. Only the
  owned final reply appears in the desk and ordinary chat. Opening/playing/editing
  does not start an Engine request, microphone capture or factual memory write.
  An explicitly shared thought follows normal chat memory behavior.
- URLs, network-share paths, playlists and unsupported/oversized inputs are
  refused. Files are bounded to 256 MiB and checked for a supported audio header;
  actual codec/device support is provided by Qt. Error text does not expose paths.
- The v0.18.2-v0.18.3 writing checkpoints are included: targeted attributed
  rewrites and explicit updates of the same saved shared page, with separate
  Save as new and stale/late-result guards. Earlier tags/archives are retained.

## Compatibility and scope

No schema migration, new dependency, provider service, model, playlist database,
track history, Rust or permanent toolbar. Existing schema 6, bilingual chains,
voice controls and sandbox boundaries remain. Original Live2D authoring is paused
and independently preserved; no model/Core or music file is bundled. Local music
selection is an explicit GUI user action, not additional file-tool permission.

## Validation scope

Temporary-state/fake-provider and offscreen tests cover local-only selection,
lazy player creation/no autoplay, playback controls, end/error, focus overlap,
old terminals, manual stop, replacement/cleanup, current input ownership, IME,
owned failure/cancel results and two bilingual worker/Engine exchanges without
consuming main drafts or images. Native Qt decodes a generated WAV into buffers
with no audio output connected: this does not establish speaker playback.

Full clean/exact-commit regression, resource/UTF-8/credential audits and exact-SHA
CI are publication gates; measured results and source archive hashes are recorded
in the checkpoint receipt. Native desktop/IME, physical music output, actual
provider timing, acoustic interaction and real chat/TTS/STT remain unverified.
No microphone recording or real cloud AI/provider call was used for development.
This is a source preview, not a claim of complete native voice acceptance.
