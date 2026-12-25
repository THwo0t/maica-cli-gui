# MAICA GUI

The PySide6 desktop frontend for the shared MAICA engine.
Start with the [product overview](../README.md), then use this map when working
on a particular subsystem.

| Area | Entry points |
| --- | --- |
| Window and input | gui_app.py, chat_widgets.py, companion_shell.py |
| Dialogue ownership | engine_worker.py, dialogue_controller.py |
| Speech and dictation | speech.py, voice_input.py, draft_dictation.py |
| Audio transport | pcm_audio.py, speech.py, streaming_stt.py |
| Avatars and scene | avatar_controller.py, presentation.py, stage_widget.py |
| Settings and user data | settings_dialog.py, runtime_settings.py, data_manager_dialog.py |
| Shared engine | [maica cli](../maica%20cli/README.md) |
| Distribution | build_package.py, maica_gui.spec, package_manifest.json |

These are subsystem entry points; source filenames are checked against the
current tree during the delivery review.

## Run and check

~~~bash
bash run_gui.sh
QT_QPA_PLATFORM=offscreen bash run_gui.sh --self-test
python -B "maica gui/run_isolated_tests.py" --committed
python -B "maica gui/build_package.py" --check --without-vectors
~~~

Run these from the repository root with the project virtual environment.
The self-test and regression suite use temporary state. Ordinary startup uses
your real configuration and database. --safe-test-db isolates only the database;
it still uses the configured providers.

## Current development

- [Roadmap](PRODUCT_ROADMAP.md)
- [Changelog](docs/CHANGELOG.md)
- [Release notes](docs/releases/RELEASE_NOTES_v0.23.2.md)
- [Delivery plan](docs/plans/v0.23.2_PLAN.md)
- [Voice acceptance](VOICE_ACCEPTANCE.md)
- [Time policy](TIME_POLICY.md)
- [Development history](docs/history/GUI_README_v0.20.11.md)

All new source, public templates and documentation use UTF-8. Runtime resources
are explicitly hash-pinned. Review and refresh affected manifest entries when
editing shipped code or assets.
