# v0.16.5 - Reliable startup handoff (preview)

- Start the GUI worker on the next Qt event-loop cycle, after constructor and
  observer wiring. A window closed before that cycle never initializes the Engine
  or opens its database.
- Retain the frontend's initialization result for delayed observers. Existing
  worker signals remain compatible; readiness/configuration arriving after close
  cannot reactivate settings or request history.
- Isolated startup verification waits for readiness, loaded history and orderly
  thread shutdown, not an arbitrary two-second lifetime. Window/image regressions
  read durable state and report initialization errors before awaiting history.
- Add deterministic checks for listener-before-start ordering, delayed observation,
  immediate close and rejection of late startup/configuration callbacks.

## Validation and boundaries

The repair follows GitHub run `37329674977`, where v0.16.4's Python 3.14 window
readiness wait failed although Python 3.13, Windows packaging and local isolated
tests passed. The one-shot observation race is addressed, not hidden by increasing
timeouts or removing the two-turn test. All 17 presentation checks, the full
clean-copy suite, isolated Qt startup/history, UTF-8/diff checks, 197 pinned
resources and the 320-file source audit passed locally. Committed-snapshot tests,
both Linux CI versions and Windows packaging remain separate publication gates;
their verified outcome is recorded in the GitHub release notes.

No added controls, dependencies, microphone recording, speaker playback, provider
request, private-state migration, model edit or Live2D activation. Native voice
and cloud latency remain unverified. This is an audited source preview, not a
Windows binary or hardware acceptance. Roll back code with `v0.16.4`.
