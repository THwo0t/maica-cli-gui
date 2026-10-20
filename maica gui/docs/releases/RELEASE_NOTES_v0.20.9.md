# v0.20.9 - Finish the capture, then retry (local preview)

- Replaced blocking microphone reads with a bounded callback queue. Workers can
  observe Cancel/Finish even when input produces no PCM; maximum recording time
  still applies. A receiver failure also retires capture.
- Serialized microphone ownership across retries. A new worker waits until old
  input closes instead of opening a second input. Device callbacks never call
  Qt/network or wait on a full queue. Overrun fails explicitly.
- Added production-path tests using generated PCM, fake RawInputStream and fake
  WebSocket, including the real main draft and saved-thread question controls.
  No automatic send/save, memory changes or replacement of existing typed drafts.
- Activity dictation keeps the draft-preservation message and now includes a
  short redacted failure reason, so disabled STT and microphone overrun are not
  indistinguishable from an empty phrase. Retry remains explicit.

No schema/config/provider changes, dependency additions or new panels. Existing
voice interaction, local listening, writing, PNG and sandbox boundaries remain.
Original Live2D authoring is paused and unchanged. Public-source rollback backups
remain local; this is not a GitHub Release.

Validation: targeted and clean-copy regression results are recorded in the local
checkpoint receipt. Synthetic/offscreen results are not native microphone close
latency, real cloud transcription, audible TTS or physical IME acceptance. No
actual input/output audio or cloud service was used for this increment.

Same-version local follow-up adds an unexpected-device-end check before Finish
can accept interim text. Cancel remains discard. Recognition errors now use
STT-specific safe summaries throughout transport, controller and draft display;
credential advice follows the independent STT key or its configured shared-key
fallback, and missing WebSocket support names Paraformer rather than CosyVoice.
The first commit's test counts and sealed backups remain its own evidence. The
follow-up receipt records affected clean-copy and exact-restored checks separately.

Callback interface reference: [python-sounddevice RawInputStream documentation](https://python-sounddevice.readthedocs.io/en/0.5.3/api/raw-streams.html).
