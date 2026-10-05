# v0.16.2 - Small pages, clear beginnings (preview)

- Incomplete model settings show a small connection-guidance card leading to the
  existing settings page. It does not probe the network or display credentials.
- Voice settings can explicitly refresh microphone names, preserve saved choices
  and accept manually typed names. Discovery does not start capture. Apply affects
  the next session; chat remains usable without the optional capture dependency.
- Pressed Page turns user-selected conversation words into an editable literary
  card. Export PNG or UTF-8 text only after choosing a destination. No API call,
  new memory, invented quote, automatic library or background export is involved.
- CJK/newlines remain intact, long pages grow vertically and oversize excerpts are
  rejected rather than silently trimmed. The date denotes local page creation.
- Entry points stay in the conversation context menu and compact main menu, not
  extra always-visible controls. Streaming partial text cannot become a keepsake
  before final validation.

## Verification and limits

Seven deterministic product tests cover credential-free guidance, no-capture
device discovery, editable device names/Apply, bilingual word preservation,
layout growth, explicit export and cancellation. The synthetic card preview was
visually inspected. Existing source/Qt/smoke tests, UTF-8 and diff checks, pinned
resource validation and public-source credential audits are run before publication;
the committed source snapshot is tested again before creating this release.

The workstation already has PortAudio. Its missing, already-declared sounddevice
dependency was installed into the existing MAICA virtual environment; a host import
check passed without recording. A sandboxed audio initialization cannot verify
native hardware. Real recording, real cloud latency, Windows behavior and full
desktop visual acceptance remain unverified. This is a preview, not that acceptance.

No real database/configuration, memory, model or sandbox permission was changed.
The unfinished original Live2D checkpoint remains independent and is not integrated.
Roll back code with `v0.16.1`; this increment requires no database migration.
