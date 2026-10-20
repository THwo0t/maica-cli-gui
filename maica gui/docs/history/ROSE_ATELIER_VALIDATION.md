# Rose Atelier validation

Environment: Arch Linux, Python 3.14.7, PySide6 6.11.1, September 18-19, 2026.
All dialogue was fictional. Tests used isolated temporary config/databases and
mock clients; real API credentials and user memories were not used.

## Executed checks

- Clean-copy regression: 116 deterministic tests, including 15 new presentation
  tests, plus the existing smoke suite. Syntax, UTF-8, JSON, resource allowlist,
  source audit, security/data/lifecycle/speech tests and isolated GUI startup.
- MainWindow integration: two complete mock-API turns, four saved messages,
  appearance Apply, no speech/avatar reconfiguration, safe asynchronous shutdown.
- Synthetic state: stale/cancelled turns, real-start-gated amplitude, audio failure,
  cooldown, birthday priority, absent events, day/night and midnight boundaries.
- Widget checks: Stage/History/Split, 980x640, 1280x800, 1920x1080; long CJK reply
  scrolling and programmatic IME commit; full draft retention and history count.
- Offscreen screenshots at DPR 1 and DPR 2, and native Wayland widget capture at
  the desktop's DPR 2. Reviewed day/night/rain and birthday/history composition.
- Native Wayland MainWindow self-test passed with a temporary database, including
  Engine initialization and asynchronous shutdown; 186 public resources validated.
- Public resources include the four new generated PNGs and provenance. No raw
  MAS directory, user models, Cubism Core or private data was added to the allowlist.

The first sandbox-restricted suite could not exchange a local pet socket message.
It passed with the same isolated data outside that tool network sandbox. This did
not relax Monika's application sandbox. Native accessibility automation could not
connect to the desktop's AT-SPI bus; no operating-system settings were changed.

## Repeatable synthetic performance

Run `python -B "maica gui/rose_atelier_benchmark.py"`. One local run, 1280x800,
offscreen/DPR 1, existing PNG avatar, 180 synthetic amplitude events:

| Measurement | Result |
| --- | ---: |
| Cold window/art setup, including explicit 80 ms settle | 249.733 ms |
| Old rescale-per-paint operation, same new image/size, median | 1.070 ms |
| New cache lookup, median | 0.001 ms |
| Whole stage capture, median / p95 | 4.888 / 6.109 ms |
| Maximum 16 ms timer lateness during replay/capture | 18.869 ms |
| Background cache rebuilds during 180 events | 0 |
| RSS before replay | 177596 KiB |
| RSS after each 60-event cycle | 177608 / 177612 / 177616 KiB |

The old/new comparison is only the background-scaling operation, not a claim that
the entire application is a thousand times faster. Capture/readback is not display
FPS; the decorative timer targets approximately 30 FPS. These short runs are not
a long-duration memory-leak test, GPU benchmark or chat/API latency measurement.

## Unverified acceptance

Physical fcitx composition, real Aliyun audio, microphone capture, user-provided
Live2D transparency/model compositing and VTS interaction were not exercised.
Qt's synthetic input event and native window capture do not replace those tests.
Windows native builds remain subject to the corresponding CI/platform result,
not inferred from Arch success. The GitHub release is therefore marked preview.

## Reproduce

```bash
~/.venvs/maica-cli-gui/bin/python -B "maica gui/run_isolated_tests.py"
~/.venvs/maica-cli-gui/bin/python -B "maica gui/test_presentation.py"
~/.venvs/maica-cli-gui/bin/python -B "maica gui/test_presentation.py" --screenshots /tmp/maica-rose-check
QT_SCALE_FACTOR=2 ~/.venvs/maica-cli-gui/bin/python -B "maica gui/test_presentation.py" --screenshots /tmp/maica-rose-hidpi
QT_QPA_PLATFORM=offscreen ~/.venvs/maica-cli-gui/bin/python -B "maica gui/gui_app.py" --self-test
```

All screenshot content is synthetic. The screenshot helper imports only the
presentation layer, not MainWindow/Engine, and writes solely to the chosen output
directory. The full integration test explicitly creates its own temporary state.
