# v0.20.4 local preview - Leave a bookmark in the voice

## Experience

- Read passage / Read page becomes Pause / Continue during manual narration.
  Independent Stop appears only while reading; the main toolbar does not grow.
- Continue uses the same submitted text, ready segments and file/PCM playback
  position. Editing the page does not silently replace what is being read.
- A paused reading keeps music focus without restarting microphone capture.
  Already started synthesis may continue; Pause is not provider cancellation.
- Stop, hide/Escape, new speech/recording, TTS-off and shutdown retire the reading.
  Stale callbacks cannot revive it. Paused device failures retire owned audio.

## Implementation and validation boundaries

Reuses SpeechController, QMediaPlayer and the bounded PCM sink; no new Engine,
provider, dependency, persistent data, schema or permanent panel. Only manual
`reading-*` ownership can pause. Already admitted synthesis may finish while
paused, but cannot advance playback or report successful completion until
Continue. Unsent queued synthesis waits for Continue; Stop wakes those workers
without sending their requests. Workers recheck current permission after each
wake, so Continue followed immediately by Pause cannot leak a stale notification
into a later request. Admission and pause use one condition, not a latched event.

Nineteen new synthetic cases exercise file position, two PCM pause cycles,
ready-segment reuse/order, pending synthesis, boundary callbacks, repeated
controls, unsent synthesis admission/cancellation, late events, reentrant observers, backpressure, device
failure, music focus and Read/Write controls. New voice takes over paused manual
reading even with queue enabled, including the real Send/request/runtime route;
ordinary chat-to-chat queueing stays intact.
Existing voice test fixtures now
declare the new idle ownership/paused fields; old assertions remain intact.
The combined-window test's fake music controller is explicitly disconnected and
destroyed before the speech fixture; deferred child destruction no longer spills
into the next window. This is a test-lifecycle fix, not proof of native playback.

Day/night normal and 2x offscreen layouts were inspected at 980x640, 1280x800 and
1920x1080 window sizes. The reusable sheet remains at its own bounded size. These
checks are not native display/IME, real speaker/device pause, microphone, cloud
TTS/STT or API acceptance. Tests use fake providers/devices and temporary state.

Before release, require clean-source and exact-commit regression/smoke, unchanged
Web tests, UTF-8/secrets/runtime-resource audit, Git diff check and an independently
restored local public-development bundle/source ZIP. The exact SHA, counts and
hashes belong in `build/checkpoints/v0.20.4-local/ACCEPTANCE.json`, generated only
after those gates pass. This increment is not remotely published. Prior v0.20.3
checkpoint evidence stays separate and immutable. Private data/configuration and
original Live2D authoring are untouched.
