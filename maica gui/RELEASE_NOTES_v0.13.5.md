# v0.13.5 - Speech and avatar lifecycle hardening

- Stateful metadata filtering precedes sentence splitting; chunk-spanning brackets,
  parentheses and starred actions stay out of speech. JSON/code wait for final
  parsing. Decimal points, common English abbreviations and punctuation runs no
  longer split blindly at chunk boundaries.
- Speech owns active, ready and late synthesis artifacts. Replacement invalidates
  the old session before stopping playback. Old finished/error/amplitude signals
  cannot advance a new queue. Synthesis is capped at two workers, playback ordered.
- Each Qt playback backend has a generation guard; callbacks from destroyed audio
  backends are ignored. Speech keeps its language/provider snapshot across Apply.
- Provider cancellation cleans files produced just before cancellation. Controller
  shutdown also handles audio returned after the window closes.
- VTS status/token callbacks cross a queued Qt signal with controller generation
  checks. No worker callback directly updates widgets or persists credentials.
- Final result handling no longer repeats runtime action events. VTS uses real
  amplitude rather than generating mouth movement during silence.
- Live2D neutral resets the prior expression and parameters; asynchronous expression
  loads cannot overwrite a newer face. Auto-interaction is disabled and optional
  gaze/hit handling is explicit. Apply still rebuilds the renderer with new settings.
- An off-the-record WebEngine profile and exact request allowlist restrict reads to
  registered renderer/model/Core resources, reject external network and navigation,
  and disable downloads. Model/Core assets are not part of this release.

## Validation and limitations
- Ten new deterministic speech/resource/thread regressions plus existing 65 tests
  and clean-copy Qt/smoke suite; web assets rebuilt using the pinned dependencies.
- No personal data, API credentials or real account calls used in tests.
- Real sound-device playback, Windows file locking, VTS and a licensed Cubism model
  are **not validated on hardware** here. This release is marked as a preview until
  live audio/model acceptance is completed. PNG/chat remain available.
- Previously audible draft audio cannot be retracted by a later language rewrite.
- Common abbreviation handling is deliberately heuristic, not linguistic parsing.
