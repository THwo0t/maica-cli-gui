# v0.20.11 - Complete words, explicit dismissals

- English MTrigger cues match complete Latin words and phrases. "Love your
  opinion", acute, execute and beautifully no longer add unrelated affection.
- The Chinese dismissal cue 滚 requires an imperative context. 摇滚, 滚动,
  滚烫, 翻滚 and 滚雪球 stay neutral; direct dismissals such as 滚开 and 给我滚
  retain the existing negative points.
- Existing negation checks, explicit remember commands, daily caps and the
  separation between activity sources and the user's own words are preserved.
- Receives Claude's v0.20.10 commit intact on the development branch.

Validation uses synthetic text, temporary databases and a fake model client.
Final regression results are recorded in the development checkpoint.
Native microphone, cloud recognition and audio output are not part of this check.
