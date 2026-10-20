> Archived from maica gui/README.md at commit 842cd28.

# MAICA GUI v0.20.11 Preview

## Words in context

English rule-MTrigger cues now match complete Latin words and phrases: asking for
"your opinion" is not an "I love you", and acute/execute do not contain a cute
compliment. Mixed Chinese/English messages still recognize an explicit cute.
The Chinese dismissal cue 滚 requires an imperative context; 摇滚, 滚动, 滚烫,
翻滚 and 滚雪球 no longer reduce affection. Clear dismissals such as 滚开 and
给我滚 retain their points and negation handling.

The v0.20.10 separation of quoted activity sources from the user's own words is
preserved. See v0.20.11_PLAN.md for scope and validation.

## Only your own words count

Affection and explicit memories from chat (rule MTrigger) now follow what you
actually wrote. A negated cue earns nothing: 我不爱你了, 你不可爱 and "I don't
love you anymore" no longer add affection, while 忍不住想你 or "Don't worry, I
love you" still count. In Read, Listen together, Quiet company and saved-thread
Continue, the request and history are unchanged, but only your question, thought
or note is checked. A quoted passage, song title, activity label or saved
original cannot change affection or save a memory. Ordinary chat, 记住：..., the
per-turn ±3 clamp and daily caps are unchanged. See `v0.20.10_PLAN.md`; this was
checked with synthetic text and a fake client, no microphone or cloud service.

## Finish the capture, then retry

Voice input now uses a bounded callback queue rather than waiting inside a
blocking microphone read. Cancel/Finish can retire a silent input; retry waits
for the previous capture to close before opening another. An input/queue overrun
is a failed recognition, not a silently truncated successful phrase. The existing
Listen and activity Dictate controls still leave reviewable drafts and never
send/save merely because recording completed.

Tests now exercise production capture, Paraformer and voice ownership through
the main draft and saved-thread question with generated PCM and fake transport.
This does not establish native close latency, actual STT, acoustic quality or
speaker behavior. No microphone/cloud operation or remote publication was made.
See `v0.20.9_PLAN.md`.

Same-version follow-up: unexpected device end cannot become successful partial
recognition merely because Finish followed it. Cancellation still discards the
phrase. Recognition errors name Paraformer STT and the independent STT key (or
the explicitly configured shared TTS-key fallback), rather than CosyVoice setup.
The first local receipt/backups are retained unchanged; follow-up evidence is
sealed separately, without a new feature version or remote publication.

## A spoken question when we return

In **Menu > Threads to return to**, select a saved open thread and choose
**Dictate question**, **Finish dictation**, review/edit, then **Continue with
Monika**. The global Finish control also names the saved-thread question.
Configured STT may use cloud processing; only explicitly captured microphone
audio goes to STT, never the saved original, note or attributed work.

Changed/composing questions wait for **Insert dictation** or the arrow menu's
**Discard waiting dictation**. Recognition keeps complete Unicode and source
line endings; more than 1200 characters stay editable but cannot be sent until
shortened. Dictation does not save or continue automatically. Changing the saved
context or hiding retires old delivery. The existing main draft, images and local
music intent stay separate. See `v0.20.8_PLAN.md`; synthetic/offscreen validation
is not native microphone, provider, speaker or physical IME acceptance.

## Know where the voice goes

During activity dictation, the existing voice status, global **Finish** tooltip
and accessible name identify the destination: Read question, Write fragment,
saved-thread question, song thought or cup thought. Finishing leaves a draft to review, not an automatic
Ask/Invite/Share. Ordinary Listen returns to the main chat draft after that input
ends or is cancelled.

Manual narration labels its frozen source: **Pause Read / Continue Read** or
**Pause Write / Continue Write**. Switching tabs or editing the visible draft
does not replace the submitted text, voice session or playback position. The
tooltip names the full source; Stop still retires narration independently.
Listen together's **Stop music and return** explicitly names its existing
behavior. Reopening retains the chosen song, title and thought without autoplay.

This follows one complete daily journey through existing controls, rather than
adding another activity or panel. See `v0.20.7_PLAN.md`. Temporary-state fake
provider/offscreen checks are separate from native microphone, cloud, speaker
and physical IME acceptance. No remote publication is implied.

## A spoken question in the margin

In **Menu > Together > Read and write together**, choose a passage in **Read**,
then **Dictate question**, **Finish dictation**, review/edit and explicitly
**Ask Monika**. Configured STT may use cloud processing; only microphone audio
goes to STT, never the selected document. Dictation alone does not ask Monika,
save a memory or change affection. Ordinary chat rules apply only on Ask.

Changed/composing questions wait for **Insert dictation** or the arrow menu's
**Discard waiting dictation**. Full Unicode source/line endings and undo/redo are
preserved in the question. Oversized recognition stays editable; both Ask and
the discussion entry reject more than 1200 question characters without trimming.
Changing the source/file, selected range, title or Read/Write tab retires old
capture/pending text while preserving typed questions. Closing/Escape/hide and
settings cancellation retire recording; late results cannot enter other drafts.
Explicit dictation stops old narration, including paused reading; it never
continues automatically. Music respects manual Stop. No extra recorder, panel,
provider or memory format. See `v0.20.6_PLAN.md`; synthetic/offscreen tests are not
real microphone, cloud provider, speaker or native IME acceptance. Local only.

## Say what this song brings back

In **Menu > Together > Listen together**, **Dictate thought** uses the existing
configured STT (possibly cloud) after your explicit click. Local music pauses for
capture. Press **Finish dictation**, review/edit the words, then separately
choose **Share this thought**. Recognition is not a chat invitation, memory or
song analysis. Song files, paths and tags remain local.

Unchanged drafts receive an undoable appended phrase; changed/composing drafts
wait for **Insert dictation** or the arrow menu's **Discard waiting dictation**.
Oversized words stay complete and editable. A new song/title invalidates capture
and pending insertion. The existing canonical editor retains NBSP, CRLF and
Unicode line/paragraph separators through insertion, undo and sharing; length
checks count the actual submitted source, not Qt's normalized display.
Hide/Escape/close or settings cancellation retire capture;
old results cannot reach another activity. Manual Stop music prevents resumption.
No new recorder, provider, panel, dependency or storage format.

See `v0.20.5_PLAN.md`. Synthetic/offscreen tests do not establish native microphone,
cloud STT, actual music/voice timing or physical speaker acceptance. This is local
development only, not a new GitHub Release.

## Leave a bookmark in the voice

Manual **Read passage / Read page** now becomes **Pause / Continue** in the same
Read/Write sheet, with an independent **Stop**. Continue keeps the submitted text,
ready audio and current playback position; editing the draft does not rewrite the
reading. Pausing holds music focus and does not reopen the microphone. Already
started TTS synthesis may continue remotely; Pause is not cancellation of that
request. Queued segments not yet admitted to synthesis wait for Continue.

Stop, hiding/closing the sheet, TTS-off, a new reply/recording or shutdown retires
the reading. Continue cannot revive retired audio. File and bounded PCM playback
reuse their existing players. No new panel, Engine, provider, persistent state or
automatic invitation. See `v0.20.4_PLAN.md`; synthetic/offscreen checks do not
establish real cloud, microphone, speaker or native-device pause acceptance.

## Keep this moment

Inside **A second cup**, **Keep this moment** opens an editable Pressed Page
from the last completed invitation: your submitted thought and her validated
reply are labelled separately, with the drink in the margin. Today's unsent
edits, temporary streams, failures and main chat are not quotation sources.
Only an explicit PNG or UTF-8 text export saves a file. Previewing never makes
a memory, requests a model, records audio or interrupts speech/music.

The last completed exchange remains available after putting away the cups or
hiding the sheet, until a new pair starts a new moment. Open previews freeze
their own words. Oversized replies remain complete and editable under existing
page limits; nothing is silently shortened. The table thought uses its existing
plain-text request representation; final reply source characters are preserved
by the page editor. Personal exports are not public release resources.

See `v0.20.3_PLAN.md`. Native voice/provider/IME acceptance remains separate from
temporary-state, synthetic-provider and offscreen checks.

## Speak a fragment, keep your authorship

Open **Menu > Together > Read together > Write**, then **Dictate fragment**.
This explicit capture uses your configured STT, which may send audio to its cloud
provider. Press **Finish dictation**; complete recognition enters only the
unapplied fragment. Review/edit it, then separately choose **Add your fragment**
or **Apply revision**. Nothing is automatically adopted, saved or sent to Monika.

Changed/composing drafts hold recognition for **Insert dictation**. The arrow
menu can **Discard waiting dictation** without changing typed words. Canonical
literary characters and undo remain intact; oversized recognition is preserved
for editing, not silently trimmed. Changing page/target, switching away from Write,
closing/Escape, settings cancellation and shutdown retire capture. Main/table
drafts, images and default Listen/F8 remain separate. This reuses the one input
controller and creates no extra recorder, provider, model or toolbar.

See `v0.20.2_PLAN.md` for the bounded scope. Local/fake-provider validation does
not establish physical microphone, cloud recognition or native IME acceptance.

## Speak a thought, then choose

Inside **A second cup**, **Dictate thought** explicitly starts the existing
configured STT. Press **Finish dictation** when ready. The recognized phrase
appends to this sheet for review; it never auto-invites Monika or changes the
main chat draft/images. If the draft changed or IME is composing, insertion waits
for **Insert dictation**. Complete oversized recognition is preserved for editing,
not trimmed. Closing/Escape, ending the moment, cancelling or changing STT settings
retires capture. Old results cannot enter a new capture or another scene.

No new recognizer, service, model or permanent toolbar. Main Listen/F8 and voice
conversation keep their original behavior; this sheet never auto-resumes recording.
Opening the sheet is offline. Starting dictation may use your configured cloud STT
only after that explicit click. See `v0.20.1_PLAN.md` for the bounded scope.

## A second cup

Open **Menu > Together > A second cup**, choose or name a drink, **Place our
cups**, then deliberately **I'm back**. A small original pair of cups appears
beside the character, away from the latest reply. You can stay silent or add a
thought and **Invite Monika**. **Put them away** ends the moment locally;
closing only hides the sheet. Opening, choices and coming back do not send a
message, record audio, infer physical actions or change memory/affection.

An invitation uses the one existing Engine and optional voice playback. Only
the last two owned exchanges from this moment are eligible as context; replies
in another language or oversized exchanges are omitted whole. Main chat drafts,
images and listening intent remain intact. The scene uses creative provenance,
not factual biography, ordinary summaries or affection rewards. No new schema,
model, dependency, permanent toolbar or activity history is added. Restarting
starts with no cups. Reduced/off motion and hiding stop the bounded cup effect.

**Read together**, **Listen together** and **Quiet company** now live under the
same **Together** submenu. Their behavior is unchanged. See `v0.20.0_PLAN.md`
and `RELEASE_NOTES_v0.20.0.md` for scope and validation limits. This is a local
development checkpoint, not a newly published GitHub Release.

## Give you this song

Open **Menu > Together > Listen together**, choose a local WAV/MP3/FLAC/Ogg/Opus file,
then press **Play**. Selection does not autoplay. Seek, pause, stop and adjust
the session-only volume; playback yields to existing TTS or microphone capture.
It resumes only while you still intend playback. Closing the desk stops music;
reopening keeps your title/thought but does not restart it. No playlist, account
login, download or new audio dependency is required. Codec/device support depends
on the installed Qt multimedia backend; playback errors stay local and concise.

You may optionally fill in a title and a personal association, then **Share this
thought**. Only those fields go through the existing chat/voice chain. Audio,
file paths, embedded tags and cover art are not sent. Monika is responding to
your words, not hearing/analyzing the file. Sharing works without playback;
normal chat memory behavior applies only after an explicit share. Opening,
playing and editing do not request a model, record the microphone or save a
track history. Main drafts and image attachments stay intact. The title and
thought are session-local until explicitly shared; they are not a saved playlist.

See `v0.19.0_PLAN.md` and `RELEASE_NOTES_v0.19.0.md` for scope and acceptance
limits. Native synthetic WAV decoding, fake-player focus tests and CI are not
physical audio, actual music/TTS timing or real-provider acceptance.

## Return to our shared page

Open a saved creative work using **Threads > Open shared page**, continue in
**Read together > Write**, then choose **Update saved page** to keep its identity
and personal note. The same compact button's arrow offers **Save as new**, which
requires the usual shelf review and Save locally confirmation. First-time saves
bind only after a successful receipt. Changed storage refuses an old update
without discarding your writing. No auto-save, new Engine, schema or dependency.
See `v0.18.3_PLAN.md` for the bounded checkpoint and acceptance limits.

## Revise this fragment together

In **Read together > Write**, select an approved fragment and choose **Revise
selected fragment**. Give a direction, then **Invite Monika**. Her complete
replacement waits on the right; the original stays on the left. Edit or discard
the proposal, or explicitly **Replace selected fragment**. Only that captured
fragment changes. The adopted replacement is credited to Monika; `edited` means
you changed this particular proposal, not that the old author is retained. This
format does not preserve a separate revision history or joint authorship.

A changed page/target/selection blocks replacement without losing the proposal.
Unapplied drafts and IME composition must be resolved first. Unadopted rewrites
participate in exit warnings and block another invitation until adopted/discarded.
Contribution still appends, and discussion cannot be adopted. Existing local
save, portable import, Pressed Page and explicit continuation paths are reused.

The candidate's interaction follow-up rejects blocked selection before Qt applies
it and checks the actual unique highlighted fragment as well as current row and
editing identity before replacing/removing. Canonical paste notifications occur
after original line endings are restored, so identical CRLF paste and length
validation update immediately without switching modes. The initial 0bef39f code
checkpoint remains a rollback point, not evidence that these later blockers were
already resolved.

v0.18.2-v0.18.3 were source checkpoint candidates without new tags or Releases.
Their completed writing features are included in the subsequent v0.19.0 preview.
Native interactive desktop/provider/audio acceptance is separate from fake and
offscreen checks. Personal state and paused Live2D authoring are untouched.

The shared-page maintenance preview preserves NBSP, CRLF and Unicode line/
paragraph separators through adoption, saving, reopening, portable import and UTF-8 export.
Unchanged proposals are not marked edited; local edits and undo retain untouched
source spans. Approved database upgrades now keep a verified, non-rotating
pre-upgrade recovery copy under `backups/migrations/<old>-to-<new>/`. Schema
remains 6. See `RELEASE_NOTES_v0.18.1.md` for limits and validation scope.

## A shared page

Open **Menu > Together > Read together > Write** to make a short poem or vignette together.
Add your fragment locally, then deliberately **Invite Monika** to contribute or
discuss the writing. Her validated final proposal appears separately: edit it,
**Adopt proposal**, or discard it. There is no compulsory one-line alternation,
grading, daily task or affection reward. Both authors remain visible; revisions
of a Monika fragment are marked **edited**. Literary blank lines, indentation,
brackets and ordinary words such as "player" remain intact.

Opening, switching tabs, revising and adopting make no provider request. Only an
explicit invitation sends the approved work and your direction through the one
Engine. Unapplied fragments are not silently sent. Main drafts/images and IME
composition are preserved. Creative turns have explicit provenance: no file
tools, factual MTrigger, affection increment, ordinary-history injection or
automatic factual summary. The fictional conversation is retained separately
in messages with `purpose=creative`, not treated as player biography.

**Keep for later** prefills an unsaved attributed return thread; choose **Save
locally** there to persist it. **Open shared page** restores the work, and its
continuation retains creative purpose. After that save succeeds, or after opening
a saved work, the button becomes **Update saved page**. It explicitly updates the
same thread, keeping its UUID, creation date, personal note and open/closed state.
Your temporary writing direction does not replace that note. Use the button's
arrow > **Save as new** to review and save an independent copy instead. Updates
work on a full shelf; new copies still require a free slot. If storage changed
since opening, updating is refused without discarding your page, draft or proposal;
reopen the saved original to review it, or deliberately save a new copy. Nothing
auto-saves, and unadopted proposals remain outside the approved work.

**Make Pressed Page** opens the existing
editable export preview; only an actual successful export marks matching work
preserved. **Read page** deliberately narrates the approved page using the existing
enabled voice and annotation filtering. Generating a proposal does not narrate
the entire work. No microphone starts on opening or switching tabs.

Hiding the desk retains work in this app session. Reset/app exit asks before
discarding unsaved work; export or save for cross-restart retention. The initial
short-page limit is 40 fragments / 2400 characters including attribution, aligned
with existing export/shelf limits. Overflow is rejected without trimming.
Reply-language changes affect new proposals, not your existing original words.

Existing databases require an explicitly approved upgrade to schema 6, with a
verified pre-upgrade SQLite backup. This adds a default `chat` message purpose;
old dialogue is not rewritten. Do not open an upgraded database with v0.17.3:
code rollback also requires restoring its verified old-schema backup. This
release has not migrated any real user database as part of development.

Import Preview now evaluates merge and replace separately. A full 50-thread
shelf disables an overflowing merge without blocking a valid replacement preview.
Replacement still requires password, confirmation, current file/database checks
and a verified backup. Reload after replacement preserves an unsaved shelf note
as a new draft when its old identity no longer exists.
See `RELEASE_NOTES_v0.18.0.md` for validation and acceptance boundaries.

## Threads to return to

Open **Menu > Threads to return to**, choose **New**, and save an exact question
or passage plus an optional title and personal note. **Save locally** makes no
model/voice request and creates no factual memory. In **Read together**, **Keep
passage** prefills an unsaved thread from just the selected text and question.
Nothing is saved until you choose Save locally; the entire document stays local.

The shelf persists across restarts in the existing SQLite profile under
`return_threads`. It is not part of automatic MFocus/SFE prompt injection.
**Continue with Monika** explicitly sends only that saved original, your note and
your current question through ordinary chat, in the configured reply language.
Her new thoughts appear separately in the panel and main chat. The main draft,
attachments and IME are preserved. Stop cancels only that owned discussion;
failure keeps the original and current question. A reply never automatically
closes, edits or appends to the saved thread.

**Close thread** moves it to the closed shelf; **Reopen thread** brings it back.
**Delete** asks for confirmation and does not delete ordinary chat/memories.
Unsaved changes require confirmation before switching threads and survive hiding
the panel within this session, but not app exit. The shelf allows 50 items, each
with a 100-character title, 2400-character original and 1200-character note.
Oversized input is rejected, never silently trimmed. **Reload** refreshes storage
without discarding an unsaved draft; concurrent changes require review and save.

Existing **Data** exports include the shelf even when events are excluded.
Import Preview includes per-thread new/duplicate/conflict counts. Default merge
adds new identities and preserves local edits; profile overwrite replaces matching
identities but keeps unrelated threads. Replace restores only the incoming shelf.
Profile/database reset also clears it; clearing memories alone does not.
Older versions may skip this newly allowlisted profile field on import, so retain
your ZIP when rolling back. The shelf itself needs no extra schema/dependency/config
migration; v0.18.0's message-purpose upgrade described above still applies.
See `RELEASE_NOTES_v0.17.3.md` for validation and acceptance boundaries.

## Quiet company

Open **Menu > Quiet company** and optionally name a little activity: a chapter,
a cup of tea, rest, or simply being here. **Start quiet time** stops old speech
and automatic voice conversation. There is no countdown, deadline, score or
desktop observation. Starting and finishing work locally, even before a provider
is configured. Deliberate chat and dictation remain available.

While the interval is active, unsolicited idle topics and a delayed startup
greeting wait. **Back to chat** hides the panel without ending the interval;
the existing header shows **Menu (quiet)** so you can reopen it. **Finish quietly**
ends it without a request or achievement report. The normal idle-topic delay
starts afresh, rather than firing immediately after a long quiet moment.

Your optional note stays in this app session. **Talk about it** deliberately
sends your chosen activity, approximate shared minutes and your own account
through ordinary chat. Only this action sends the note to the reply provider
and normal chat history/memory rules. No progress is inferred from your desktop
or fabricated as an observation. The validated final reply appears in both the
panel and main chat, in the configured reply language. **Stop reply** cancels
only that discussion; failures and cancellation keep the note available.

Main drafts, images and IME composition are preserved. **Another quiet moment**
clears this panel's local note and reply before you explicitly start again.
Closing the application ends the local interval without automatic discussion,
summary, recording or database write for the interval. Notes are not persisted
across restarts. This feature adds no dependency, migration, permanent dashboard
or change to paused Live2D authoring. See `RELEASE_NOTES_v0.17.2.md`.

## Hold to talk

Hold **F8** while the main window is focused to dictate; release it to finish the
phrase. Alternatively enable **Voice > Hold-to-talk button** and press/release
the existing Listen button. This choice is local to the app session and does not
start recording by itself. Normal click-to-listen/Finish remains the default.
No global hotkey is installed; F8 in other windows or dialogs is not intercepted.

Starting a held phrase interrupts old playback and leaves voice conversation.
Complete recognition is appended to your draft for review, never automatically
sent. IME composition and waiting dictation are preserved. Silence finishing is
disabled for that held phrase only; the configured recording timeout still
bounds it. Releasing during connection does not subsequently open the microphone.
Changing windows, hiding the app, Esc and closing cancel an owned held capture.

The small rose input meter uses existing live recognition levels. It is visible
only during capture and clears on finishing/cancellation; it is not stored in
chat or sent to the reply model. Bailian remains the realtime provider. Windows
Speech compatibility still cannot recover an incomplete phrase on release.
Reading controls now retire when another speech session replaces narration.
See `RELEASE_NOTES_v0.17.1.md` for synthetic checks and native-device limitations.

## Read together

Open **Menu > Read together** for a small shared reading desk. Paste a poem or
paragraph, or open a UTF-8 `.txt`/`.md` file up to 1 MiB. For a long document,
highlight a passage of at most 2400 characters. The original stays visible and
editable; it is never silently shortened or interpreted as rich HTML.

Write a question or leave it blank to ask what caught Monika's attention. **Ask
Monika** sends only the chosen passage, optional title and question through the
same Engine and ordinary conversation history. Her validated final reply appears
in both the reading desk and main chat, separate from the original source. The
configured reply language still applies. This does not create another Engine,
automatically import a document into memory, or use the attached images/main chat
draft. Closing and reopening the desk retains its text for this app session.
While the desk is open, idle proactive topics wait rather than interrupt reading.

**Read passage** uses the existing voice when enabled, with its usual annotation
filtering and current reply-language voice. Choose a matching reply language for
cross-language source narration. **Stop** stops that owned reading audio only;
**Stop reply** uses normal chat cancellation. Opening, editing and selecting text
never starts a microphone or provider request. **Make Pressed Page** opens the
existing editable export preview using the selected original words.

No dependency, schema change or paused Live2D authoring is added. The v0.17
roadmap restores feature-first iteration: shared reading, hold-to-talk, quiet
company and a deliberately resumed discussion. See `RELEASE_NOTES_v0.17.0.md`.

## Retire speech before handoff

Speech completion observers now see a retired session, not a still-playing old
turn. Starting the next voice from a completion callback preserves its output and
does not mark the previous successful playback as cancelled. Timing is finalized
once; no empty duplicate Qt timing signal is emitted.

Cancellation first cancels synthesis, stops old output and releases owned audio,
then notifies observers. A callback that starts a newer session cannot be stopped
or overwritten when the old handler resumes. Closing during final-reply correction
does not revive voice or submit synthesis to a shut-down executor. Failure delivery
stops when its old session loses ownership, and normal queued turns retain order.

This is an existing-controller repair, with no new UI, setting, dependency,
provider request or database change. See `RELEASE_NOTES_v0.16.12.md` for regression
evidence and native acceptance boundaries.

## One speech annotation boundary

Final replies and streaming voice share the same nested-annotation rules. Long
or nested parenthesized/bracketed/starred actions no longer leak into final-only
or file-provider speech. An unclosed annotation or code fragment withholds its
tail while retaining the preceding safe dialogue. There is no 160-character
cutoff that makes longer directions suddenly readable.

Complete inline/fenced code spans are omitted from final speech while surrounding
dialogue remains available. Streaming code still waits for the authoritative final
reply; raw JSON fields are not read as dialogue. Backticks inside an already
suppressed annotation do not block the following spoken words. Chat text,
emotion/action attributes, language settings and voice controls are unchanged.
Standalone debug/MTrigger markers also withhold their internal tail across chunks
and lines; the same words inside an opaque action or code span do not truncate
the following dialogue.
See `RELEASE_NOTES_v0.16.11.md` for synthetic validation and native boundaries.

## Owned PCM interruption

Streaming PCM playback now rechecks cancellation and synthesis failure before
announcing successful completion. A producer failure arriving during the current
audio tick is reported as failure; cancellation stops output without a false
finished signal. Neither can accidentally resume opt-in voice conversation.

If a synchronous playback-start or amplitude callback stops or replaces output,
the old tick returns without accessing cleaned objects or updating the new audio
timeline. A replacement requested during the old output's zero-amplitude signal
also retains ownership. Normal completion can still start the next ordered audio
segment. No new option, dependency, recording or provider request is introduced.
See `RELEASE_NOTES_v0.16.10.md` for synthetic regression and native acceptance
boundaries.

## Pressed Pages that fit

The selected-text keepsake preview fits its available width, including high DPI;
long pages scroll vertically. Resizing uses the cached page image rather than
repeating text layout, and does not change your passage or margin edits.

PNG layouts are limited to 4096 logical pixels in height before raster allocation.
If a valid passage is too tall, its full text remains editable and exportable as
UTF-8; no words or blank lines are silently removed. An invalid preview no longer
shows the previous page. The existing 2400-character passage limit still applies.

PNG and text export now write to a same-directory temporary file and replace the
destination only after successful completion. Direct-write fallback is disabled;
encoding, short-write and commit failures preserve an existing export. Nothing is
saved until you explicitly choose a destination. No model request, memory write,
new button, dependency or original Live2D work is involved. See
`RELEASE_NOTES_v0.16.9.md` for validation and rollback.

## Dictation without lost composition

If recognition finishes while you are composing with an input method, your
draft, cursor and preedit remain unchanged. The recognized text is held locally
and voice conversation pauses. Finish typing, then choose **Voice > Insert
recognized text** to append it to the draft, or **Discard recognized text**.
These two actions appear only while text is waiting; no permanent button is
added. Committing a candidate does not automatically insert or send dictation.

Insertion waits for an enabled editor with no preedit. It is an ordinary undoable
draft edit, never a request. Ordinary dictation also preserves typed whitespace
and undo history. New recording waits until held text is resolved; insertion or
discard never resumes capture on its own. Esc can stop active interaction without
discarding the completed text. Held text is not persisted and is discarded on
window close. Idle topics and voice resumption respect pending input; topic hints
cannot send unfinished composition. See `RELEASE_NOTES_v0.16.8.md` for evidence
and native-input-method/voice acceptance boundaries.

## Intentional keyboard interruption

Press unmodified **Esc** in the companion window to stop recording, opt-in voice
resumption, playback and the current reply. Drafts, attachments and committed
history are not cleared. This action never starts voice work. An idle Esc does
nothing new; menus and separate dialogs retain their native Escape behavior.
**Voice > Stop voice and reply (Esc)** provides the same operation with no new
main-window button or global desktop shortcut.

**Ctrl+Enter** sends only when the editor has no pending IME composition. Direct
Send also waits for composition to finish. An automatic dictation send pauses if
you start composing, preserving the draft and preedit for your review. Input-method
Escape is left to the editor rather than interrupting voice. Synthetic Qt preedit
tests are not native fcitx/IBus acceptance; see `RELEASE_NOTES_v0.16.7.md`.

## Clear voice handoffs

The existing line above the composer shows Connecting, Listening, Finishing,
Thinking, Preparing voice, actual Speaking and opt-in listening resumption. Interim
recognition stays beside its phase rather than replacing it. Finish is idempotent;
late provider updates cannot turn Finishing back into Listening. The button stays
disabled until recognition completes, and cancellation remains available in Voice.

**Voice > Cancel recording** also exits voice conversation and stops pending
automatic resumption. It preserves your typed draft. Stopping/replacing playback,
changing the output device, failure and shutdown clear obsolete speech status.
If Apply cancels active playback, voice conversation pauses rather than waiting
for a completion event that will never arrive; explicitly enable it to resume.
There are no new controls, dependencies or automatic microphone sessions. These
changes are covered by synthetic phase replays, not new cloud/device acceptance.
See `RELEASE_NOTES_v0.16.6.md` for validation and rollback.

## Startup handoff

The backend starts on the next Qt event-loop cycle, after the window has finished
wiring its observers. The frontend retains the initialization result; observing
it late does not require catching a one-shot worker signal. Closing before startup
does not open a database, and late initialization/configuration is ignored after
shutdown. The isolated `--self-test` waits for readiness, history and safe shutdown
rather than closing the window after an arbitrary two seconds.

See `RELEASE_NOTES_v0.16.5.md` for the repair prompted by a Python 3.14 CI startup
timeout. Offscreen/synthetic validation is not microphone or native acceptance.

## Voice readiness review

**Menu > Details** shows the most recent recognition and speech session timings.
**Diagnostics** explicitly exports up to 24 completed timing summaries from this
window. These contain only stage durations/status, never transcripts, paths,
session IDs, credentials or audio. They are not persisted automatically and reset
when the window closes. No session is shown as measured before one actually runs.

Recognition time starts at Listen and includes connection/capture preparation;
first transcript is the first accepted nonempty hypothesis on the Qt thread.
Speech time starts with the speech session, which may include waiting for chat
text. Text-ready-to-playback separates that wait from synthesis/output. First
playback is the Qt playback-start event, not a microphone loopback measurement of
sound reaching your ears. Cancelled/failed sessions do not fabricate missing stages.

Use `bash run_gui.sh` for a quoted-path Linux/macOS launcher. The existing Arch
environment remains supported; `MAICA_PYTHON` selects an explicit interpreter.
See `VOICE_ACCEPTANCE.md` for isolated checks and optional real-device acceptance.

## Small pages, clear beginnings

An incomplete model connection shows one compact setup card. **Set up connection**
opens the existing Model settings; configured connections do not show the card.
This is local configuration guidance, not a network health check. Keys remain
password fields and are excluded from user-data exports.

**Settings > Voice > Microphone > Refresh** lists input device names without
recording or contacting a provider. Choose System default, a listed name, or type
a device name. Apply affects the next recording. Install the already-declared
`sounddevice` dependency and the host PortAudio library to use microphone capture;
missing devices or libraries produce a concise diagnostic instead of blocking chat.

Select words in the latest reply or History and choose **Keep this passage...**,
or use **Menu > Pressed Page** for the latest reply. Edit the title, passage and
optional margin note, then explicitly export a PNG or UTF-8 text file. The preview
preserves your words and newlines; it does not generate quotations, call a model,
save a memory, or create an automatic library. The date is the local creation date,
not an invented conversation timestamp. Partial streaming replies must finish
validation before export. Passages over 2400 characters are rejected, never trimmed.

No Live2D authoring or integration is part of this increment. Synthetic offscreen
layout/export tests are not a substitute for real desktop, microphone or provider
acceptance. See `RELEASE_NOTES_v0.16.2.md` for verification and rollback.

## Incoming-audio playback

CosyVoice sentences can now play while their WebSocket task is still receiving
audio. **Settings > Voice > Streaming audio** controls this path. It uses 16-bit
mono PCM at the configured sample rate; the output device must support that format.
Disable the setting for complete MP3/WAV file playback. Other providers keep
their existing file path. The setting applies to the next speech session.

The application holds at most 512 KiB per stream before applying backpressure.
Two sentence tasks may synthesize concurrently, but play in order. Qt output
processing, not network arrival or text length, drives amplitude and completion.
Stopping/replacing a reply releases queued audio. Metadata/JSON/language filtering
still happens before synthesis; a final language rewrite cancels the old stream.
Already played sound cannot be recalled. No new dependency or user-data migration.

## Live voice input

**Listen** opens one microphone session and shows interim recognition above the
composer. Press **Finish** to complete the utterance early. Bailian Paraformer
captures and transmits 16 kHz mono audio while receiving text, instead of recording
the whole clip before connecting. Completed recognition is appended to your draft,
never replacing text edited while listening. The live preview is not chat history.
Sending a typed message, image or topic cancels any active dictation first, so the
microphone does not keep recording the reply. Late recognition is discarded.

**Voice > Voice conversation** opts into spoken turn-taking for this session. It
enables playback, sends complete recognized phrases, and resumes listening only
after both the reply and actual speech playback finish. Clicking **Listen** during
a reply interrupts generation/playback and starts a new utterance. Disable Voice
conversation to stop recording. It never records at startup. Empty recognition,
provider failures, or a typed draft pause automatic turn-taking, without retries.
If an utterance is waiting for an interrupted reply to finish, automatic sending
also pauses when the draft or attachments change. It never sends those edits for you.

Use **Settings > Voice** for the microphone name, automatic phrase finishing,
silence duration and detection threshold. A blank microphone uses the system
default. These controls affect new recordings immediately after Apply. STT can
reuse the Bailian TTS key; a separate STT key remains supported. Microphone audio
is sent to the configured recognition provider, not saved as user memory.

Windows Speech remains a compatibility adapter, not an interim streaming provider.
Cancel stops its owned PowerShell process. Finish stops waiting; an unfinished
phrase cannot be recovered by this adapter and is not invented or auto-sent.
Native microphone/provider acceptance is separate from the deterministic no-API
tests in `test_voice_input.py`. Original model authoring is paused; see the separate
`live2d-checkpoint-2026-10-05` release, which is explicitly unfinished.

## Responsive Live2D

The renderer now caches real Cubism parameter IDs, supports declared lip-sync
parameters and legacy mouth IDs, blends facial changes, and releases the mouth
back to authored idle behavior after speech. Audio bursts are coalesced on a
17 ms display clock. Hidden or minimized avatars stop unnecessary rendering.
Initial fitting uses the actual stage size and mouse focus uses stage pixels.

`live2d_probe.py --model <model3.json> --core <Core.js> --output <directory>`
validates a real local rig without opening chat configuration or a database.
It checks stage fitting, live mouth changes and hide/show recovery. Development
parameter tests run with `npm test` in `live2d_web`; users only need the prebuilt
renderer, not Node. See `RELEASE_NOTES_v0.15.0.md` for verified scope.

## System-local timestamps

Diary headings now use the host system's local time, including its UTC offset.
The isolated file worker receives a trusted timestamp per request; it does not
need host timezone files, extra mounts or additional environment access. Existing
diaries are not rewritten. Restart the running app to load this code update.

Audit/runtime events, new JSONL logs, export manifests and style imports also use
local timestamps. Calendar features already follow the system date. Legacy user
database timestamps keep their existing local format, with no schema migration.
See `TIME_POLICY.md` for the audit scope and compatibility details.

## Image messages

Choose **Image**, review/remove the local thumbnails, then press **Send**. You may
send pictures with a question or send pictures alone. Selection does not upload
anything; Send transmits the prepared images to the configured **chat** provider.
The current DeepSeek vision model is `deepseek-flash` (V4.1 Flash). Existing
OpenAI-compatible vision providers can use the same `image_url` content format.
No separate vision provider, screen-capture permission, or Files API upload is
required. On image turns, tool calls also use the chat provider rather than the
auxiliary agent provider. Normal text-only turns are unchanged.

- Up to four JPEG/PNG/GIF/WebP images per message; actual contents are checked.
- Each source is limited to 10 MiB, 8192 pixels per side and 24 megapixels.
- Local preparation runs in a background thread. Images are oriented, reduced to
  at most 2048 pixels per side, and encoded as JPEG with EXIF/text metadata removed.
  Transparency becomes white; animated images use only their first frame.
- Only the current turn receives image bytes. Small history thumbnails last for
  this window only. Database/history exports keep text and an attachment-count
  marker, not originals, paths, filenames or Base64. Model replies and any normal
  conversation memories derived from them still follow existing storage settings.
- For a later follow-up that needs to inspect the original picture, attach it
  again. Failed/cancelled requests require reattaching; they do not silently retry
  as text-only or claim the image was seen.
- Image requests retain streaming, cancellation, reply-language rules and the
  existing tool sandbox. Selecting a file does not add it to the tool allowlist.
- Images leave the computer when sent. Only send pictures you are comfortable
  sharing with your configured API provider; its retention policy still applies.

Protocol reference: [DeepSeek Vision](https://api-docs.deepseek.com/guides/vision/).
The implementation uses inline Base64 with `POST /chat/completions` (also works
with a `/v1` base URL), rather than creating persistent remote Files API objects.

## Rose Atelier

The default **Stage** layout centers Monika with a scrollable recent-reply card.
**History** reveals the same conversation on the right; narrow windows give it an
independent panel. **Menu > Toggle Stage / Split** keeps the full history open.
Drafts, chat state, voice and avatar are not recreated by a layout switch.

**Menu > Settings > Presence & GUI > Apply** controls the layout, theme, background,
motion and romantic/seasonal decoration. Appearance-only changes apply even during
a turn without restarting services. Other settings retain their existing turn
boundaries. **Classic + Split + Off** is the quiet classroom fallback.

**Voice** combines its session toggle and Stop playback. **Let's talk** is `/spire`.
Data, settings, evaluation, pet, diagnostics, debug and clear-display controls live
in **Menu**. Clearing the display does not clear persistent data. **Notifications**
contains technical messages and errors; **Details** includes timing, relationship
state and today's event cards. It is still possible to select/copy long replies.

Motion levels: Subtle uses short fades, panel movement and bounded light accents;
Reduced keeps only short fades; Off disables new decorative animation. None disables
real avatar mouth movement. Only actual playback amplitude lights the voice halo.
Rain is manually selected; the UI does not introduce a weather API.

Room art and provenance are in `maica gui assets/runtime/rose_atelier/`. Existing
MAS character layers, Classic assets, VTS, embedded Live2D and the pet are retained.
PNG does not launch WebEngine. No private data, new permissions or schema migration
is part of this update. See `ROSE_ATELIER_VALIDATION.md` for tests and device limits.

## Language, settings and pet (v0.13.6)
Retrieved memory, facts, summaries and event text share one translation batch.
`context_translation_max_items=24` and `context_translation_max_chars=6000`
bound uncached translation work; failures skip untranslated context, not chat.
`example_bank_weight` means weak/normal/stronger prompt reference strength only,
not vector similarity. Zero weight or zero example limit disables examples.
Model/language/retrieval settings affect the next turn; an active turn retains its
snapshot. Avatar/audio device settings rebuild their controller immediately.
`mfocus_enabled=false` or `mfocus_mode=off` really disables MFocus context.

The standalone pet is offline by default, with no Engine or main DB access.
Use its context menu's **Link to running MAICA GUI** to opt in for this session;
the GUI must already be running. This uses a same-user local socket, not HTTP or
a second engine. Closing a GUI-hosted pet does not close the main window.
KDE keep-above rules are written only after the explicit menu action; disabling
Always on top removes only the project's own rule.

## Speech and avatar ownership (v0.13.5)
Speech filters metadata before segmentation, tracks chunk-spanning delimiters,
and waits for final parsing for JSON/code. Old playback signals cannot advance a
new session. Temporary artifacts are owned and removed on completion/cancellation.
VTS callbacks are queued to the GUI thread and invalidated on controller rebuild.
Live2D permits only registered renderer/model/Core resources, not arbitrary local
files or network access. Disabling eye tracking disables library auto-interaction.
See RELEASE_NOTES_v0.13.5.md for automated coverage and unverified hardware paths.

## Dialogue lifecycle (v0.13.4)

Each request uses a fixed configuration snapshot and a registered GUI turn ID.
Only a complete parsed reply is committed, together with its user message,
MTrigger changes, usage and turn count, in one SQLite transaction. Cancel before
commit rolls back those changes. Stop after commit stops playback but does not
delete the completed conversation. Completed file-tool effects remain in the
host audit and cannot be undone by cancelling their parent dialogue.

Streaming providers must provide a successful `finish_reason` and `[DONE]`.
Unexpected EOF, truncation or malformed stream data leaves an explicitly marked
unsaved draft. There is no automatic retry that might repeat a tool action.

Automatic summaries run after the configured number of completed turns, outside
the reply path. Batches start at the first unsummarized message, not a trailing
window. Failed or invalidated batches do not advance progress. Exit cancels a
running summary and never starts one. Engine owns session start, minute-level
activity heartbeats and session end for both frontends.

Positive and negative daily affection allowances are counted separately across
MTrigger sources. Absence settlement is once per date, backward clock changes do
not create additional absence, and holiday rewards are keyed by date/event ID.
Affection logs report the actual clamped change rather than the requested change.

## Retrieval safety (v0.13.3)

GUI vector retrieval uses an owned, authenticated subprocess. Enable "Use isolated
embedding process" and autostart in Memory settings. Each instance binds a free
127.0.0.1 port; legacy configured hosts/ports are no longer used to discover or
trust an existing service. Credentials travel over a private startup pipe and are
never persisted. Apply restarts the instance when model, language or retrieval
settings change. Failure falls back to database retrieval without loading weights
inside the GUI process.

Memory indexes are namespaced by database identity and language, and published as
validated generations. Only added or changed text is embedded; metadata edits and
deletions reuse existing vectors. SQLite revalidates IDs and text hashes before
injection, including while an index is stale. Empty indexes are valid. Background
maintenance does not block chat on a whole-library rebuild. Assembly/writing of a
new FAISS generation remains linear in index size, even with incremental embedding.

Legacy vector files without identity manifests are not trusted. Explicitly rebuild
public examples with `/vector build` using the CLI debugger. Memory maintenance
creates the new derived format when enabled, without rewriting memory text. No
personal index was rebuilt during development. Indexes and manifests are excluded
from Git and portable user-data exports.

## Database safety (v0.13.2)

Existing databases need explicit approval to upgrade to schema 5. The GUI asks
before upgrading; the CLI asks interactively or accepts `--migrate-db`. A verified
SQLite backup is required before upgrading. Declining leaves the database unchanged.
Do not run old application versions against an upgraded database; restore the
verified pre-upgrade backup to a separate path when rolling back.

Data import now opens a read-only preview first. Merge preserves existing profile
values unless explicitly enabled. Replacement additionally requires the database
reset password and a second confirmation, and clears chat history and summary
progress. A changed package or database requires a fresh preview.

Exports use a versioned manifest and table-specific UTF-8 JSONL files (512 MiB
expanded total, 1 MiB per record). Legacy v1 JSON packages remain readable up to
32 MiB; larger legacy packages require conversion before importing. Translation
cache IDs are remapped and their source hashes checked. Unknown/orphaned cache
entries are skipped, never attached to unrelated records. Internal maintenance
flags and credentials are not exported. Models, audio and vector caches are not
part of a user-data package.

Independent PySide6 GUI frontend for MAICA.

The GUI does not start or drive the CLI. It imports `maica cli/engine.py`
directly, while `maica_cli.py` remains available as a debugger console.

## Run

From the repository root:

```powershell
.\run_gui.ps1
```

If `python` is not your Python 3.13 environment:

```powershell
py -3.13 "maica gui\gui_app.py"
```

For the CLI debugger:

```powershell
.\run_cli.ps1
```

For isolated GUI testing without touching the real memory/profile database:

```powershell
.\run_gui_safe.ps1
```

This starts the same GUI with `--safe-test-db`, using
`maica gui/.safe_test/maica_cli_test.db`.

## Assets

The GUI reads:

```text
maica gui assets/runtime/manifest.json
```

The full copied MAS asset snapshot is stored at:

```text
maica gui assets/mas_raw
```

The runtime subset is intentionally small. It contains a spaceroom background,
several Monika PNG layers, common expression layers, and GUI textbox/namebox
assets.

## Current Scope

- Chat with Monika through `MaicaEngine.chat()`.
- `/spire` button through `MaicaEngine.spire()`.
- Default dialogue output is English when `language` is set to `en`.
- Background scene from MAS spaceroom assets.
- Layered PNG avatar preview.
- Avatar backends for PNG, VTube Studio, and an embedded Cubism 4 WebView.
- Emotion metadata changes the visible expression preset.
- MTrigger notices are shown in the chat log.
- Windows SAPI TTS and Aliyun Bailian CosyVoice TTS.
- Ordered Speech Sessions with sentence-level synthesis and real Qt playback lifecycle events.
- Selectable Qt audio output device with immediate Apply behavior.
- Live RMS audio amplitude drives avatar mouth state; no text-length playback estimate is used.
- Persistent background engine worker, so GUI no longer rebuilds the engine every turn.
- Structured per-turn runtime events for text, metadata, tools, completion, failure, and cancellation.
- Dedicated dialogue and runtime-settings controllers reject stale generations and route hot updates.
- The Send button becomes Stop while a turn is running; cancelled or stale turns cannot update the GUI.
- Data Manager dialog for profile, nicknames, affection, memories, facts, and safe debug snapshots.
- Settings dialog for common non-secret runtime options.
- Diagnostics export button for safe troubleshooting reports.
- Toggleable Debug panel with compact MFocus/Response Planner summaries.
- Runtime context strip showing date/time, affection, relationship stage, and today's special events.
- Auto/day/night/rain background selection from the runtime asset manifest.
- STT MVP through Windows Speech Recognition with a `Listen` button.
- Optional out-of-process embedding service for GUI vector/RAG retrieval.
- Lite/example-only response planner modes with dual response parsing.
- Rule-only MTrigger for predictable local state updates.
- Manual user-data export/import for portable backups.
- Optional idle `/spire` proactive greeting.
- Automatic lightweight memory summaries.
- UTF-8 source/config validation in smoke tests.

## Avatar / VTube Studio

The default avatar backend is `png`, so the GUI behaves exactly like the
layered sprite preview unless you opt in. To test VTube Studio:

1. Install and open VTube Studio.
2. Enable the VTube Studio Plugin API in VTube Studio settings.
3. In MAICA Settings -> Avatar, set `Avatar backend` to `vtube_studio` or `auto`.
4. Click `Connect / Test VTube Studio` and approve the plugin request in VTube Studio.

The VTS MVP sends emotion, mouth-open, breathing, and simple angle parameters.
Use the `Maica` custom parameter prefix, or change `vts_parameter_prefix` if
your Live2D model uses a different binding. If VTS is closed or authorization
fails, MAICA keeps using the PNG avatar and chat remains available.

## Embedded Live2D

The embedded backend uses the same Chromium/WebGL class of renderer as an
Electron application while keeping the existing PySide6 desktop architecture.
Set `Avatar backend` to `embedded_live2d` or `auto` in Settings -> Avatar.

You must provide both:

- A licensed Cubism 4 model with a `.model3.json` entry point.
- The Cubism 4 `live2dcubismcore.min.js` file obtained under Live2D's terms.

Use `Browse` for an existing model folder, or `Import ZIP` to copy a model into
the platform user-data directory. ZIP imports reject path traversal, symbolic
links, more than 4096 entries, and more than 512 MB of expanded data. Every
`.moc3`, texture, motion, expression, physics, pose, display-info, and user-data
reference is checked before the model can be activated.

The packaged renderer contains only PixiJS and the MIT-licensed
`pixi-live2d-display` adapter. It has no access to MAICA's database, API keys,
memory, or file tools. Top-level external navigation is blocked. Models and
Cubism Core are never included in Git commits, Releases, or user-data exports.

`auto` tries a valid embedded model first, then VTube Studio, and always retains
the PNG avatar as the final fallback.

If Chromium's renderer process exits, explicit `embedded_live2d` mode reloads
the page once. `auto` mode immediately falls back to VTube Studio and then PNG.
The chat engine, database, and history remain in their separate Python runtime.

### Expressions, motions, and lip sync

The renderer maps MAICA's standard emotions to model-specific expression names
through UTF-8 JSON. Open Settings -> Avatar -> Expression map -> Advanced to
inspect, validate, or save a per-model override. A model can also provide
`maica_avatar_map.json` beside its `.model3.json` file. Model output never
becomes a raw Cubism parameter or motion name; only standard emotions and the
`wave`, `nod`, `surprise`, and `pout` action whitelist are accepted.

During playback, real RMS audio amplitude drives `ParamMouthOpenY` on every
model update. Attack defaults to 60 ms and release to 120 ms, avoiding both
jitter and the old text-duration estimate. Cubism's own idle motion, breathing,
physics, and blink behavior remain active. Mouse eye tracking is optional, and
model hit areas produce local avatar reactions without receiving file-tool or
agent permissions.

Changing a model, Core path, expression map, audio output, or lip-sync setting
and clicking Save applies it immediately. The main GUI does not need a restart.

## TTS

The GUI supports provider-style TTS adapters.

### Windows SAPI

```json
{
  "tts_enabled": false,
  "tts_provider": "windows_sapi",
  "tts_voice": "",
  "tts_auto_play": true,
  "tts_rate": 0,
  "tts_volume": 90
}
```

Windows SAPI only works on Windows. On Linux and macOS, use a network or
external TTS provider such as Bailian CosyVoice.

### Aliyun Bailian CosyVoice

`tts_bailian_api_key` belongs only in your ignored local
`maica cli/config.json`. Do not put it in `config.example.json`.

```json
{
  "tts_enabled": true,
  "tts_provider": "bailian_cosyvoice",
  "tts_bailian_api_key": "",
  "tts_bailian_endpoint": "wss://dashscope.aliyuncs.com/api-ws/v1/inference",
  "tts_bailian_model": "cosyvoice-v3.5-plus",
  "tts_bailian_voice": "",
  "tts_bailian_format": "mp3",
  "tts_playback_backend": "auto",
  "tts_playback_command": "",
  "tts_bailian_sample_rate": 22050,
  "tts_bailian_volume": 50,
  "tts_bailian_rate": 1.0,
  "tts_bailian_pitch": 1.0,
  "tts_bailian_timeout": 30,
  "tts_bailian_instruction": "Speak naturally and warmly, like a close daily conversation with a little playful softness."
}
```

The current adapter requests MP3 or WAV audio, then the GUI plays it with
`QMediaPlayer` and `QAudioOutput`. This gives MAICA authoritative start/end
events and real audio amplitude for later Live2D lip sync. Legacy direct TTS
calls can still use a child-process playback backend:

- Windows: `powershell`, `pwsh`, `ffplay`, or `mpv`.
- Linux: `ffplay` or `mpv`; WAV can also fall back to `paplay` or `aplay`.
- macOS: `afplay`, `ffplay`, or `mpv`.

On Arch Linux, install one of these if TTS synthesis works but playback fails:

```bash
sudo pacman -S ffmpeg
```

or:

```bash
sudo pacman -S mpv
```

Network synthesis stays outside the Qt main thread. Safe complete sentences may
be synthesized while text is streaming, with at most two synthesis jobs by
default, but playback always follows the original sentence order. A new reply
cancels the old speech session.

Before TTS synthesis, the GUI removes bracketed stage directions and metadata
from the spoken text. The visible chat text is unchanged; only the voice line is
cleaned.

## Vector Retrieval In GUI

The CLI debugger can still use embedding/FAISS retrieval normally. The GUI
disables thread-local embedding retrieval by default:

```json
{
  "gui_disable_thread_embeddings": true
}
```

This avoids a PySide6 worker-thread crash observed when sentence-transformers
loads or encodes embeddings inside the GUI worker.

v0.9.1 adds an optional localhost embedding service:

```json
{
  "embedding_enabled": true,
  "memory_embedding_enabled": true,
  "embedding_service_enabled": true,
  "embedding_service_autostart": true,
  "embedding_service_host": "127.0.0.1",
  "embedding_service_port": 8766,
  "embedding_service_timeout": 8
}
```

When service mode is enabled, Example Bank and memory vector retrieval call
`maica cli/embedding_service.py` over HTTP. The service owns FAISS and
sentence-transformers work; the GUI process only sends localhost requests. If
the service is unavailable, Example Bank falls back to lexical retrieval and
chat stays usable. The first real vector request may be slow while the local
embedding model loads; increase `embedding_service_timeout` if you prefer to
wait instead of falling back on that first turn.

## Data Manager

Use the `Data` button in the GUI to open the data manager.

Current scope:

- View and edit profile fields: `player_name`, `birthday`, `location`, `nicknames`, `affection`.
- Add and delete memories.
- Add and delete facts.
- Summarize recent chat into long-term memory notes.
- Export and import user data packages.
- View a compact status/debug summary.
- Export a local debug JSON snapshot with secret-like config values hidden.

Database writes are performed inside the GUI engine worker thread, not directly
from the Qt main thread.

## Settings

Use the `Settings` button to edit common non-secret options:

- API base and model name.
- Output language.
- Temperature, top-p, and max tokens.
- Frequency and presence penalties.
- Streaming toggle for compatible API providers.
- MFocus/MTrigger mode. MTrigger is rule-only in this branch.
- Response output mode and metadata extraction.
- Lite/example-only response planner mode.
- Example Bank retrieval limits, score threshold, and prompt weight. The weight now directly scales candidate scores.
- TTS provider and Bailian voice/model/format/instruction.
- Example Bank vectors, memory vectors, and external embedding service.
- Background mode: auto, day, night, or rain.
- Idle proactive `/spire`, event-aware startup greeting, automatic summaries, and hidden token stats.
- GUI thread embedding safety toggle.

Settings are applied to the persistent backend immediately after saving. New
chat requests use the updated options without restarting the GUI. Secrets such
as API keys are intentionally not displayed in the GUI settings dialog. Keep
editing those only in the ignored local `maica cli/config.json`.

## Runtime Context

The GUI refreshes a small context strip after the backend engine becomes ready
and after data-manager operations. It currently shows:

- Local date and time.
- Affection value.
- Relationship stage.
- Detected special events for today.

The background switches between the default spaceroom and night spaceroom based
on local time when background mode is `auto`. Settings can force `day`, `night`,
or `rain`. The context strip shows the active mode and detected events for
today. Rich holiday/weather overlays are reserved for later resource expansion.

## STT

The `Listen` button uses the configured STT provider and writes recognized text
into the input box.

Current provider:

```json
{
  "stt_provider": "windows_speech",
  "stt_language": "en",
  "stt_timeout": 8
}
```

This MVP uses Windows `System.Speech.Recognition` through a child PowerShell
process. It depends on a working microphone, Windows speech recognition support,
and the selected recognition language being installed. If recognition is not
available, the GUI reports the error and text chat continues normally.

## Diagnostics And Tests

Run:

```powershell
.\run_smoke_tests.ps1
python "maica gui\diagnostics.py"
```

`diagnostics.py` prints a safe JSON report for local troubleshooting. It checks
Python, Git, package availability, runtime paths, and a masked config summary.
It does not print API keys, database rows, memories, or logs.

The GUI `Diagnostics` button exports the same safe report to a JSON file.

The GUI `Debug` button toggles a compact per-reply summary: source, emotion,
response time, planner category/intent/mode, style category, and example-bank
summary scores. It intentionally avoids dumping full prompts or private memory
text.

The smoke suite also runs a no-API fake-client `MaicaEngine.chat()` call against
a temporary database. This catches core prompt/parse/store regressions without
using real API quota or real memories.

## Packaging

Experimental PyInstaller packaging is available from the repository root:

```powershell
.\build_gui_exe.ps1
```

The spec file is `maica gui/maica_gui.spec`. It includes the GUI source, shared
CLI engine files, and the small runtime asset subset. It excludes private
`config.json`, databases, logs, FAISS indexes, TTS caches, and raw MAS assets.
Generated `build/` and `dist/` directories are ignored by Git.

The build creates `maica-gui.exe` plus `maica-embedding-service.exe`; the GUI
uses the service executable only when external embedding service mode is enabled.
First-time PyInstaller builds can take several minutes because PySide6 analysis
is heavy.

The build script packages a sanitized staging copy rather than your live
`maica cli` directory. It then runs `maica gui/package_audit.py` against
`dist/maica-gui` to reject private config, databases, logs, FAISS indexes, model
blobs, TTS caches, raw MAS assets, and secret-like strings.

## Not Yet Included

- Native Live2D model loading.
- Full MAS outfit/accessory parser.
- Event decoration switching.
- Packaged `.exe`.


## v0.11.1 notes

- GUI chat can display streaming chunks while the Engine still performs final parsing, logging, memory writes, and MTrigger updates once the reply finishes.
- `example_bank_weight` now scales Example Bank candidate scores instead of being only a UI/config value.
- Memory changes mark vector indexes dirty; with `memory_vector_auto_rebuild` and the embedding service enabled, the service can rebuild memory vectors without loading torch in the GUI thread.
- Import now previews table counts before applying data and still creates a DB backup first.
- Startup greeting shows a lightweight Monika message and can mention today's configured events.
