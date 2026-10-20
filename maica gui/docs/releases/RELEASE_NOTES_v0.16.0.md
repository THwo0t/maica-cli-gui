# v0.16.0 - Duplex voice input (preview)

- Paraformer now captures/sends microphone PCM while receiving interim/final
  transcripts. Finish ends capture and waits for the provider's completion.
- Owned microphone sessions discard cancelled/late results. Cancellation shuts
  down the transport without waiting for a close handshake on the Qt thread.
- Recognition has a small, transient preview; completed text appends to a draft.
  Edited drafts are not overwritten or automatically sent.
- Opt-in Voice conversation uses complete utterances and resumes after actual
  speech completion. Microphone interruption stops old playback/generation.
  Failure pauses the loop; no startup recording or automatic paid retry.
- New immediately applied input-device, phrase-finish, silence and threshold
  controls. Idle proactive chat does not interrupt microphone sessions.
- Original Live2D authoring is paused. Its editable progress and QA are uploaded
  independently under `live2d-checkpoint-2026-10-05`, not enabled in main.

## References

[AIRI voice input ownership](https://github.com/moeru-ai/airi/blob/edbbcf5384b5ed183979fa1ccadf1f1e15cb66b5/packages/stage-ui/src/composables/audio/voice-input-session.ts)
informed session/cancellation boundaries; the Python implementation is original.
Protocol: [Paraformer WebSocket](https://help.aliyun.com/zh/model-studio/websocket-for-paraformer-real-time-service).

## Validation and limitations

Ten deterministic duplex, cancellation, redaction, draft and turn-taking
regressions pass with fake audio/transport. Full clean-copy regressions, smoke
tests and 193 hash-pinned package-input checks passed. Tests use synthetic text and
temporary state, not personal configuration or memories.

This preview does not claim real microphone, cloud ASR, acoustic echo suppression
or Windows desktop acceptance. Use headphones for voice turn-taking. Listening
pauses during playback; this is not simultaneous always-on full-duplex conversation.
CosyVoice still buffers each synthesized sentence before file playback; reducing
that separate delay is the next milestone. No dependency, DB migration, private
config rewrite, prompt change or new file-tool privilege is part of this update.
