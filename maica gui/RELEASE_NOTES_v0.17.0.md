# v0.17.0 - Read together (preview)

This is a new companion activity, not another repair-only increment.

- Add **Menu > Read together**: paste text or explicitly open a UTF-8 text file,
  highlight a passage and ask Monika about it. Source and interpretation remain
  separate; only the selected excerpt, optional title and question are sent.
- Reuse one existing Engine, bilingual reply enforcement, normal chat history,
  streaming chat and ordinary cancellation. Keep main chat drafts and pending
  image attachments unchanged. Final results must belong to the desk's turn.
- Read a passage using the existing enabled voice, with normal speech annotation
  filtering. Read/Stop controls belong to that narration. Opening and selecting
  a document never starts recording, translation or a provider request.
- Make an editable Pressed Page from selected original words. Returning to chat
  and reopening the desk retain local source/question text for the app session;
  no automatic document library or parallel memory database is created.
  Idle proactive topics wait while the reading desk is open.
- Bound file reads to 1 MiB and chosen excerpts to 2400 characters; reject invalid
  UTF-8 and oversize excerpts instead of trimming or falling back to GBK.
- Reorient the product roadmap toward shared activities and useful voice
  interaction. Keep historical repair evidence, but do not make more repairs the
  default backlog. Original Live2D authoring remains independently paused.

## Acceptance scenario

1. Open Read together and paste a long text. Highlight a short passage.
2. Ask a question; only that selection is sent, while your main draft stays intact.
3. Compare the final interpretation with the still-visible original.
4. Enable voice and choose Read passage, or make and edit a Pressed Page.
5. Return to chat; reopen the desk to continue reading another passage.

## Validation and boundaries

Targeted tests use synthetic UTF-8 files, a fake backend and mocked speech:
selection boundaries, bilingual prompt framing, unchanged source, cancelled/late
results, composition, ordinary request ownership, draft/attachment preservation
and narration handoff. Full clean-copy/committed-snapshot suites, public resource
and credential audits, exact-revision CI and package validation remain gates.
Publication results belong in the Release body/receipt, not a claim of native
audio acceptance. No real microphone, provider or private database is used by
these unattended tests. Source narration still follows current voice-language
and annotation rules; this is not an audiobook/document ingestion system.

No database migration is needed. Roll back code to `v0.16.12`. This source preview
does not include private configuration, databases, logs, caches, models or Core.
