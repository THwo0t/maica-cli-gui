# v0.14.0 - Rose Atelier (visual integration preview)

## Interface
- Character-first Stage view, responsive History drawer and persistent Split
  view. The same input, message widgets, engine and avatar remain alive while
  changing layouts. Below 1100 logical pixels, history uses an independent panel.
- Approved rose-gold/ivory theme, generated day/night/rain room art, existing
  Monika/table layers, and Classic classroom fallback. No new Live2D model.
- Long replies scroll inside the recent-reply card; full selectable history is
  always available. New stream chunks respect history scroll position.
- Menu contains Data, Settings, Details, Diagnostics, Evaluation, Pet, Debug and
  Clear displayed chat. Voice combines enable/disable and stop controls.
- Technical messages use a bounded local notification center. Error indicators
  remain visible; full details can be read and copied. Affection, timing and
  backend information are details/debug items instead of primary chat decoration.

## Presentation and settings
- Read-only PresentationController consumes validated runtime/speech events.
  Thinking breath, real-audio amplitude halo, gentle warmth, one short shy accent
  per turn and at least 60 seconds between accents. No new API requests, emotion
  classifier, prompts, sandbox permissions or affection writes.
- New-message reveal 180 ms, room crossfade 600 ms, wide history transition
  220 ms. Reduced motion removes travel, breath and particles; Off also disables
  new fades. Neither option disables functional avatar lip sync.
- Local date rollover and profile updates refresh a minimal scene snapshot from
  the existing event resolver. Player birthday takes priority over Monika's
  birthday, then registered holidays; missing data produces an ordinary room.
- Background scaling is bounded by an LRU keyed by image, size and pixel ratio.
  Hidden/minimized windows stop nonessential timers and active transitions.
- Added `gui_layout_mode=stage`, `gui_visual_theme=rose_gold`,
  `gui_motion_level=subtle`, `gui_romantic_effects_enabled=true`,
  `gui_seasonal_decor_enabled=true`. Existing `gui_background_mode` remains.
  Presence & GUI > Apply updates appearance without restarting Engine, speech,
  retrieval or avatar. Appearance-only saves work during a conversation.

## Compatibility and privacy
- No database schema or dialogue/prompt change. No migration or rebuilding of
  real user data. Existing CLI, VTS, embedded Live2D and pet interfaces remain.
- Qt draws the shared environment. PNG does not start WebEngine; no graphics
  effect is placed on a WebEngine widget and no data/tools are exposed to it.
- Settings are English, replies keep their existing independent language paths.
- Public artwork and its provenance are pinned in the packaging allowlist.
  Private config, credentials, memories, logs, vectors, models and Core are absent.
- Recovery: select `classic`, `split` and `off` in Presence & GUI. This changes
  presentation only. Prior code remains available through its Git tag.

## Validation boundary
Automated acceptance uses temporary data, synthetic clients/events and Qt
offscreen widgets. Screenshots cover day/night/rain/birthday, Stage/History,
980x640, 1280x800, 1920x1080 and high DPI. Programmatic CJK IME commit is not a
physical fcitx input-session test. Native audio, VTS/Cubism model compositing and
live API/device acceptance must be recorded separately. This release remains a
preview until those real-device checks are completed. See ROSE_ATELIER_VALIDATION.md
for the exact executed checks and measurements.
