# System time policy (v0.14.2)

Use the operating system's local timezone, not a hard-coded UTC+8 or a GUI
timezone setting. Host ISO timestamps include their UTC offset. Interval clocks
are a different concept: monotonic time measures duration, not calendar time.

## Fixed

| Area | Previous behavior | Current behavior |
| --- | --- | --- |
| Diary headings | Worker `datetime.now()` ran without `/etc/localtime` in isolation, yielding UTC | Host stamps each request; worker validates an offset-aware ISO timestamp and writes local minutes with offset |
| File-tool audit | Explicit UTC | System-local ISO with offset, still written outside tool mounts |
| Runtime events | Explicit UTC | System-local ISO with offset and millisecond precision; ordering still uses sequence/generation |
| Export manifest | Explicit UTC | System-local export time; exported record contents remain unchanged |
| Style imports | SQLite `CURRENT_TIMESTAMP` (UTC) | Explicit local ISO timestamp, also when inserting into an existing schema |
| JSONL conversation logs | Local time without offset | Same local daily folders, now including an offset in new records |
| Imported session timestamps | Compared/displayed in their source zone, or mixed aware/naive values | Normalize explicit offsets to system local time before calendar calculations and display |
| MFocus and status context | Local clock but no offset; raw imported profile times | Explicit local offset and local rendering of valid profile timestamps |
| Daily affection window | Two separate reads of today's date | One local-date snapshot for both window boundaries |
| Reply durations / STT deadlines | Epoch wall clock | Monotonic clocks, unaffected by manual system-clock changes |

The diary clock is broker metadata, not a model tool argument. A caller-supplied
clock is overwritten by the host. Missing, invalid or timezone-naive worker
timestamps fail before writing. No host timezone file, HOME, API configuration,
network access or additional environment variable is exposed to the worker.

## Checked and retained

- `Store.now()`, migration/backup names, config backup names, evaluation names and
  dataset export creation dates already use system-local `datetime.now()`.
- Birthdays, special events, absence settlement and daily limits use local dates.
- GUI status, day/night backgrounds, scene snapshots, cross-day presentation
  refresh and standalone pet reminders/notes already use the system wall clock.
- GUI/pet local wall-clock idle/reminder behavior is retained; this patch does
  not redesign their timers or make a suspended process's clock monotonic.
- Voice/avatar animation, service health deadlines and Web animation use
  monotonic/performance clocks or Qt timers. These are not UTC records and must
  not be converted to local timestamps.

The audit covers maintained MAICA CLI, GUI, standalone pet and authored Live2D
Web code. Original upstream MAICA/MAS trees, vendored libraries, provider HTTP
date headers and the OS configuration are not modified.

## Existing data

No migration, private configuration edit, database rebuild or diary rewrite.
Legacy naive timestamps remain local, as required by current SQLite date-window
queries. Their original timezone cannot be reconstructed after travel or an OS
timezone change. In particular, old diary entries produced by the isolated UTC
worker have no offset: this patch does not guess which entries need correction.
Explicitly zoned imported values can be converted without changing the stored
source. DST-aware display preserves the offset of the recorded instant, including
the repeated autumn hour. New diary/log timestamps make future interpretation
unambiguous, but do not retroactively repair ambiguous old records.

## Verification

Synthetic tests switch only the test process's timezone and restore it afterward.
Cases cover +08:00, -05:00, +05:45, date boundaries and winter/summer DST. Real
bubblewrap tests append only to a temporary diary, verify fresh host stamps across
timezone changes, and reject forged tool arguments. Tests do not inspect or append
to the user's diary, use private memories, change the system timezone or call APIs.
