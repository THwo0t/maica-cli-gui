# v0.14.2 - System-local diary time

## Fixed
- Diary headers now reflect the host system timezone, not the isolated worker's
  UTC fallback. Headers include an offset, such as `2026-09-19T21:50+08:00`.
- The host passes a fresh trusted timestamp for each file operation. Worker
  isolation, argument restrictions and write/audit protections are unchanged.
- Audit/runtime events, new JSONL records, export manifests and new style imports
  consistently use local ISO timestamps with offsets.
- Imported offset-aware session dates are localized before display, absence/day
  calculations and activity comparisons. DST overlap rendering keeps the correct
  offset. MFocus explicitly receives the current local offset.
- Daily affection uses a single date snapshot. Response timing and STT timeouts
  use monotonic clocks rather than wall-clock intervals.

## Compatibility
No new dependency, private configuration edit, schema migration or data rewrite.
Old diary entries and existing databases/style data are not altered. Legacy naive
database timestamps keep their local format for compatibility. Calendar-based
GUI, birthday and pet behavior was already local and is retained. No timezone is
hard-coded. Restart the application after updating to load the new code.

See `TIME_POLICY.md` for the full audit scope and ambiguous legacy-time limits.

## Validation
The isolated regression suite and existing smoke checks passed. Eleven timezone
regressions cover positive/negative/fractional offsets, midnight, DST overlaps,
bilingual MFocus, local audit/export/log/style records, legacy data compatibility
and real bubblewrap diary writes. A separate response-duration regression confirms
the monotonic clock. Tests use temporary state, never the personal diary or DB.

Native Wayland isolated GUI startup/shutdown passed. Packaging validates 189
hash-pinned public resources; UTF-8/syntax, whitespace and changed-file sensitive
data checks passed. No live model API call is needed or performed for this fix.
The existing Rose Atelier preview status is retained; real audio, Live2D models
and Windows native execution were not revalidated locally by this time fix.
