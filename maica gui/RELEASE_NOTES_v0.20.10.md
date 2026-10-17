# v0.20.10 - Only your own words, and "not" means not (local preview)

- Rule MTrigger now respects negation in Chinese and English. 我不爱你了,
  我一点也不喜欢你, "I don't love you anymore" and 你不可爱 no longer add affection;
  不/没/别/不再/再也不 and not/never/don't/do not/no longer deny a cue in the same
  clause. Common affectionate phrases that merely contain a negator, such as
  忍不住想你, 特别喜欢你, 要不要抱抱, 没有一天不想你 and "Don't worry, I love you",
  still count. The same check stops 我不讨厌你 / "I don't hate you" from costing
  affection.
- Reading, Listen together, Quiet company and saved-thread Continue still send the
  same request and history, but MTrigger now reads only what you wrote to Monika:
  your reading question, song thought, quiet note or new thread question. A
  quoted passage, song title, activity label, saved original or JSON wrapper can
  no longer change affection or save a memory, so 记住： inside a passage is not
  remembered and the JSON tail can no longer end up in a memory.
- Ordinary chat is unchanged: 爱你, I love you and 记住：... behave as before.
  Points per cue, the ±3 per-turn clamp and daily caps are unchanged.

No schema/config/provider changes, prompt rewording, dependency additions or new
panels. Shared writing and the table remain outside MTrigger. Original Live2D
authoring is paused and unchanged. This is a local commit, not a GitHub Release.

Validation: new rule, temporary-database engine and offscreen window/worker
journeys use synthetic text and a fake client only. The clean-copy regression
passes 41 groups / 536 registered cases (534 passed, two Windows skips) plus
smoke. No microphone, audio output, cloud service, private config or real
database was used for this increment.
