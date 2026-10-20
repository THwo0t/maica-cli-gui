# MAICA

A local desktop companion inspired by Monika After Story and MAICA.
Chat with Monika, read a passage together, share a song, write a little page,
or leave a second cup on the table.

**v0.21.0 delivery preview** · Python 3.13 / 3.14 · PySide6

![Rose Atelier stage with a fictional conversation](maica%20gui/docs/images/stage-day.png)

This screenshot uses a temporary profile and fictional dialogue.

## What you can do

- Chat through an OpenAI-compatible API, with streaming text and image attachments.
- Keep a local profile, memories, facts and relationship state; review or export them.
- Choose English or Chinese replies with separate context and example banks.
- Use optional CosyVoice speech, Paraformer dictation, or window-local hold-to-talk.
- Read and write together, share local music, save an open thread, or make a Pressed Page.
- Choose the Rose Atelier room or Classic scene and expand the full conversation history.
- Use layered PNG avatars; connect VTube Studio or import a supported Cubism 4 model.

Chat and cloud voice need your configured provider account. The light binary
does not include the optional embedding model or vector runtime; ordinary
retrieval remains available.

## Start with a binary

Download and extract the entire platform package, then run:

| Platform | Executable |
| --- | --- |
| Windows | maica-gui.exe |
| Linux | maica-gui |

Keep the executable beside its accompanying files. The Linux build targets the
build workstation; compatibility with other distributions is not established.
Windows packages are built on Windows.

Manual runs of [the build workflow](https://github.com/THwo0t/maica-cli-gui/actions/workflows/ci.yml)
produce a light Windows artifact after all package checks pass. Choose the
delivery branch when starting a run. Artifacts expire after 14 days and require
a GitHub login to download. Published Releases remain a separate step.

## Start from source

### Linux and macOS

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r "maica gui/requirements.txt"
bash run_gui.sh
~~~

Use Python 3.13 or 3.14. The launcher accepts MAICA_PYTHON, the project virtual
environment, then the existing user environment. Linux microphone capture needs
PortAudio; playback needs a working PipeWire/PulseAudio setup. Install these
through your distribution when needed.

### Windows

~~~powershell
py -3.13 -m venv .venv
./.venv/Scripts/python.exe -m pip install -r "maica gui/requirements.txt"
./.venv/Scripts/python.exe "maica gui/gui_app.py"
~~~

### Configure your first conversation

Open **Menu > Settings > Model**, enter your API base, key and model, select
**Reply language**, then click **Apply**. An empty key field preserves an existing
key. New requests use the applied settings.

Optional TTS/STT credentials are configured locally using the fields in
[config.example.json](maica%20cli/config.example.json).
On Linux, STT provider auto is off; choose Paraformer explicitly to use cloud
dictation. Listen/F8 starts microphone input. Review the draft before Send;
Voice conversation is a separate opt-in mode.

## Your data

Source runs store private state in maica cli/config.json and maica cli/maica_cli.db.
Packaged runs use the following application directory:

| Platform | User state |
| --- | --- |
| Linux | $XDG_DATA_HOME/maica-cli-gui, or ~/.local/share/maica-cli-gui |
| Windows | %LOCALAPPDATA%/maica-cli-gui |
| macOS source | maica cli/ |

Use **Menu > Data** to review and export/import user data. An import shows a
preview first. Code updates do not grant permission to migrate an existing
database. Private configuration, memories, logs, models and caches stay outside
source and binary packages.

## Development

The [GUI guide](maica%20gui/README.md) maps the main modules and checks.
The [CLI guide](maica%20cli/README.md) documents the debugger and maintenance
commands. Read the [current roadmap](maica%20gui/PRODUCT_ROADMAP.md) and
[changelog](maica%20gui/docs/CHANGELOG.md) for development status.

~~~bash
python -B "maica gui/run_isolated_tests.py" --committed
python -B "maica gui/build_package.py" --check --without-vectors
python -B "maica gui/build_package.py" --without-vectors
~~~

The build uses the reviewed resource manifest and audits its output, then boots
with temporary state. Linux output is under dist/maica-gui/. Adding the optional
vector runtime requires the separate CLI dependencies and a local embedding
model; omit --without-vectors when building that variant.

![Split layout with synthetic history](maica%20gui/docs/images/split-night.png)

Offline tests, screenshots and package self-checks use temporary data and fake
providers. They do not establish real recognition, audible playback, native IME
behavior or Live2D model quality. See the [voice acceptance guide](maica%20gui/VOICE_ACCEPTANCE.md).

## Resources and project status

This is an unofficial fan project. Existing asset origins are recorded in the
[runtime resource guide](maica%20gui%20assets/runtime/README.md), generated room
[provenance](maica%20gui%20assets/runtime/rose_atelier/PROVENANCE.md), and renderer
[third-party notices](maica%20gui/live2d_web/THIRD_PARTY_NOTICES.md).
A project-wide source license has not yet been selected.

Original Live2D authoring is preserved separately for a later collaborative
design review. User models and Cubism Core are supplied separately.
