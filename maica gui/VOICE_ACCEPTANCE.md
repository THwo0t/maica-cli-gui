# Voice acceptance and demo checklist

## Scope

v0.16 separates live recognition, validated dialogue, ordered synthesis and actual
Qt playback. It does not promise simultaneous listening/speaking or echo cancellation.
An audio buffer/network result is not proof of audible output. Newly authored
Live2D remains paused in the separate checkpoint; PNG needs no model resources.

## Safe automated checks

Use the project virtual environment, without opening personal data:

```bash
~/.venvs/maica-cli-gui/bin/python -B "maica gui/run_isolated_tests.py"
~/.venvs/maica-cli-gui/bin/python -B "maica gui/run_isolated_tests.py" --committed
~/.venvs/maica-cli-gui/bin/python -B "maica gui/build_package.py" --check
QT_QPA_PLATFORM=offscreen bash run_gui.sh --self-test
git diff --check
```

On other machines substitute the installed interpreter. Local IPC and bubblewrap
self-tests need the normal host environment, not a tool sandbox that forbids local
IPC. All application file-tool sandbox restrictions remain unchanged. Test cases
use temporary configuration/DBs and fake microphone, cloud and audio transport.

Voice replay covers two complete speech turns, cancelled old synthesis, late audio
and late recognition. Bounded PCM cancellation, output drain, generation ownership,
draft edits, metadata filtering and incomplete task completion have separate tests.
Timing fields are tested with a controlled clock, not turned into fake performance
claims. Seven product tests plus launcher coverage protect device selection and
explicit exports. Native Qt offscreen tests are separate from hardware acceptance.

## Optional real-device acceptance

This section is a manual acceptance procedure, not an automatic recording task.
Use a disposable test profile/database and locally configured authorized provider
credentials. Never attach private memories, audio recordings or keys to an issue.

1. In Settings select `avatar_backend=png`, your chat provider and reply language.
   Disable startup greetings/proactive API calls for a controlled test. Configure
   Bailian Paraformer and CosyVoice using your own region/workspace/voice settings.
2. Refresh the microphone list explicitly; verify no recording starts. Click Listen,
   speak a short phrase, and observe interim text. Finish it, edit the draft and send.
3. Enable Voice conversation explicitly. Complete two English and two Chinese turns.
   Listening must resume only after the final reply and owned speech finish. Typed
   drafts pause automatic sending. Check the microphone activity indicator each time.
4. Interrupt a spoken response by clicking Listen. The old playback must stop, late
   audio must not restart, and the next phrase must own the draft/reply. Then cancel
   recording, change reply language with Apply and repeat once.
   Also send a typed draft while single-shot dictation is active: capture must stop
   before generation. Edit or attach an image to a waiting recognized draft and
   verify that automatic sending pauses without losing the edits. On Windows,
   Cancel must stop the owned recognizer process; Finish cannot recover partial text.
5. Simulate unavailable recognition/output and disable Streaming audio for file
   compatibility. The GUI must stay usable; failures must not silently retry paid
   services or start another recording. Restore your settings deliberately.
6. Review Menu > Details and explicitly export Diagnostics if needed. Compare first
   transcript, segment-ready, first-playback and total durations. Record OS, provider,
   reply language, selected device and whether PCM or file playback was used. Do not
   include account identifiers, speech text or tokens. Close/reopen: timing history
   starts empty and the microphone remains off.

### Hold-to-talk acceptance (v0.17.1)

With the same disposable profile, focus the main window and hold F8. Capture
must be visible, old playback stopped and the local input meter responsive.
Pause within the phrase: held recognition should not finish because of silence,
but the configured maximum duration remains. Release and review the appended
draft before Send. Repeat using Voice > Hold-to-talk button; release outside it
once. Switch windows or press Esc during capture: it must cancel, never send.
Check F8 in another app/dialog and during IME composition: no recording should
start. Opening the menu to enable the mode does not grant always-listening.
These are real-device checks, not performed by unattended regression tests.

## Meaning of timings

- Recognition start: accepted Listen action; first transcript: accepted nonempty
  hypothesis delivered to Qt, including network setup and capture preparation.
- Speech start: speech intent starts (can precede reply generation).
- `input_ready`: first safe complete sentence submitted for synthesis.
- `segment_ready`: first file/PCM artifact reaches the Qt controller.
- `audio_started`: owned Qt playback-start callback; not acoustically measured latency.
- Text ready to playback: `audio_started - input_ready`, not total chat time.
- Cancel/failure: only phases actually reached are included. Up to 24 completed
  session summaries exist in memory; no transcripts or audio enter timing reports.

## Recorded validation status

| Area | Local evidence | What remains unverified |
| --- | --- | --- |
| Session ownership/cancellation | Deterministic fake transports and consecutive-turn replays | Native provider/hardware timing |
| Device dependency | Python 3.14.7, sounddevice 0.5.6, host PortAudio import | Actual microphone capture |
| Qt startup | Isolated offscreen startup/shutdown | Wayland desktop appearance/input/real audio |
| Product export | Bilingual PNG/text roundtrips; synthetic preview inspected | Subjective visual acceptance |
| Distribution | Hash-pinned runtime and clean source audits | Native Windows binary and CI outcome |

No Rust rewrite: the measured cases prove sequencing and ownership, not a CPU
bottleneck. Future optimization should use real stage timings before changing the
architecture. This guide does not override microphone consent or sandbox permissions.
