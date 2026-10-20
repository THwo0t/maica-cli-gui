# v0.16.1 - Incoming-audio playback (preview)

- CosyVoice streams 16-bit mono PCM directly into a lazy Qt audio sink. The first
  audio can play before the remote task finishes; no full-sentence file wait.
- Per-stream buffering is bounded to 512 KiB. Producer backpressure and cancellation
  prevent a slow output/second sentence from creating an unbounded audio list.
- Two tasks may synthesize concurrently, but their speech stays in original order.
  Output processing tracks amplitude and drain; provider completion is not playback
  completion. Old callbacks cannot finish or advance a new speech session.
- EOF/task errors remain failures even after partial audio. Pending audio is
  discarded; already played sound cannot be undone. Transport cancellation does
  not wait for the peer's closing handshake on the GUI thread.
- `speech_pcm_streaming_enabled=true` is a real Voice setting. Disable it for
  full MP3/WAV compatibility when the output format is unsupported. Other providers
  continue using files. Changes affect the next speech session.
- Explicit target-language hints accompany CosyVoice requests. Existing text,
  metadata, ordering, language rewrite and private-data boundaries are retained.

## References and verification

Protocol follows [CosyVoice client events](https://help.aliyun.com/zh/model-studio/cosyvoice-client-events)
and the [WebSocket lifecycle](https://help.aliyun.com/zh/model-studio/cosyvoice-websocket-api).
Playback uses the [Qt audio sink](https://doc.qt.io/qt-6/qaudiosink.html), not a new
renderer or a Python audio callback running UI code on a real-time thread.

Eight deterministic tests use controlled PCM, fake sinks/transports and gated
synthesis. They demonstrate early audio readiness, drain, bounded cancellation,
parallel ordering, stale-result rejection and disconnect handling. Existing speech
tests pass. Clean-copy regressions and smoke tests, UTF-8/diff checks and 194
hash-pinned package inputs pass. Committed-snapshot verification and public-source
credential auditing are repeated before publication.

Native microphone, real cloud synthesis, hardware latency and Windows playback
remain unverified for this preview. It is half-duplex voice turn-taking, not acoustic
echo cancellation. No dependency, DB migration, real-memory edit, new model
integration or sandbox privilege is included. Roll back code with `v0.16.0`.
