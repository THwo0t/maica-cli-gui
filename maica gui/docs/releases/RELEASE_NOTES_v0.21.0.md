# v0.21.0 - A usable starting point (delivery preview)

- Replaces the obsolete product README with current setup, data, activity and
  binary instructions, accompanied by fictional-dialogue screenshots.
- Keeps the roadmap at its established path while moving historical release
  notes and plans into docs. Full previous guides remain archived.
- Provides a short English GUI map and current generated CLI command reference.
- Preserves the Claude handoff and documents the resumed Codex delivery workflow.
- Reuses the existing light PyInstaller package. Manual Windows workflow runs
  produce a downloadable audited package; regular CI retains the full build.

## Local delivery checks

- 411 maintained public files passed UTF-8, Python/spec syntax and credential
  pattern checks. All 211 runtime manifest entries validate.
- 97 relative Markdown links resolve. The Stage/day and Split/night screenshots
  use the actual offscreen application, fictional dialogue and temporary state.
- Packaging regression: 20 passed, two Windows/PowerShell checks skipped locally.
- The Linux light directory package builds, passes the output audit and boots
  with temporary state; its owned embedding-service handshake also passes.
- The first integration smoke check caught a package-only README requirement
  leaking into source checks. A dedicated regression now separates the two;
  the clean-copy smoke suite passes after the correction.
- Synthetic activity windows retain Qt slot/thread affinity and clean up even
  after initialization fails; this covers a hosted Qt 6.12 integration failure.
- Complete committed-source regression and hosted Windows results are bound to
  their tested commit in the development checkpoint and Actions run.

Offline source and package checks do not establish actual provider, microphone,
audible output or model acceptance. A tag, GitHub Release and master merge have
not been requested for this increment.
