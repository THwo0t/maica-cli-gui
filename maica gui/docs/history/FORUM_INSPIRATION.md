# Community inspiration: shared activities, not another feature checklist

Reviewed 2026-10-06 after the user's request to learn from forum.monika.love.
This is a research-backed proposal, not a claim that these features have shipped.
Some forum pages timed out; forum excerpts were cross-checked with author
repositories where available. No submods, artwork, dialogue or code were imported.

## What was actually found

| Reference | Observed idea | What to learn, not copy |
| --- | --- | --- |
| [Drink coffee with Monika, forum](https://forum.monika.love/d/6109) and [author's script](https://github.com/geneTechnician/drink-coffee-with-monika/blob/main/drink_coffee_together.rpy) | Invite her to share a drink; the script handles preparation, returning and an extra cup on the desk. | A small shared object and a beginning/return/end make ordinary time feel less like a chat box. |
| [Paper-crane interaction, forum](https://forum.monika.love/d/5820) and [Memories of Self-Care & Literature](https://github.com/Barsonvenus/Memories-of-Self-Care-and-Literature) | The author's feature list includes repeatable playful interactions and paper-crane folding. | Make something together; repeated interaction can vary without becoming a score grind. |
| [Literature and Daily Life V3, forum](https://forum.monika.love/d/10155) and [author repository](https://github.com/duhai71/Literature-and-Daily-Life) | Literary/everyday topics, desk objects, music and date content are presented as part of companionship. | Give a conversation a little setting and a tangible result, rather than only more topic categories. |
| [OpenWorld, forum](https://forum.monika.love/d/3429) and [author repository](https://github.com/Yun-Seo1/Open-World) | The forum describes visiting familiar locations and interacting with objects. | Small places can provide an occasion for dialogue. We do not need a large world or horror effects. |
| [MSpire continuity feedback](https://forum.monika.love/d/3955/925) | A participant asks to keep discussing a generated topic rather than have it end abruptly. | AI's distinctive benefit is following the user's thread, not merely selecting another prepared scene. This is one person's feedback, not a measured community consensus. |

The useful common pattern is **an invitation, a user choice, a shared moment and
an optional keepsake**. The following designs are our own adaptations; they are
not features claimed by the cited projects.

## Second research pass: 2026-10-10

The user asked to research again and think before implementation. These findings
revise the next delivery order; the original proposal below is retained as history.
Indexed forum text is evidence of what an author or participant said, not proof
of successful local execution. Some direct forum/repository fetches failed.

| Reference | Verified observation | Proposed adaptation |
| --- | --- | --- |
| [SCL greeting source](https://github.com/Barsonvenus/Memories-of-Self-Care-and-Literature/blob/Nightingale/SCLIntros.rpy) | A greeting changes with `shown_count`; another greeting can refer back to the earlier incident. The source was readable. | A real shared detail can recur with variation. Any saved callback must trace to actual interaction and be removable, not invented while the app was closed. |
| [TYBS author announcement](https://forum.monika.love/d/11206) | The indexed author post describes school scenes, object interactions and ten poems offered in the clubroom. The linked repository could not be fetched in this review. | A small setting gives writing a reason. Co-create an editable work instead of importing fixed poems or building a large world. |
| [A request to listen together](https://forum.monika.love/d/11478) | A participant asks to share their music taste and prefers playlist integration. This is a user wish, not a tested working integration or community consensus. | Start with deliberately selected local audio and the user's reason for sharing. Do not claim to hear/analyze audio when the model received only a title or text. |
| [Extra+ author's README](https://github.com/zer0fixer/MAS-Extraplus) | The README lists a nose-boop interaction, dates, minigames and small surprises. No local submod installation was performed. | Immediate, light local feedback can make an object inviting; optional dialogue should not require a new permanent dashboard or API call on every click. |
| [More farewells, author post](https://forum.monika.love/d/4148) | The accessible post describes expanding farewell topics. It does not establish a complete return-state mechanism. | Improve transitions around existing Quiet company rather than duplicate it as another departure feature. |

### Revised priorities

1. **A shared page.** Free-form poem or short vignette contributions, discussion
   and deliberate revisions. No compulsory alternation length, grades or daily
   task. Preserve both authors, retain user approval over the final work, and reuse
   the reading desk, existing speech, Pressed Page and saved-thread capabilities.
2. **Continuity from actual interaction.** Initially use explicit saved work and
   return threads, not a new automatic memory extractor. A broader small-callback
   feature needs provenance, deletion and language behavior defined first.
3. **Give you this song.** Later, explicit local playback plus a supplied personal
   association. Define TTS audio focus and knowledge boundaries before coding.
   No music-account login, automatic desktop listening or download bypasses.
4. **One scene object.** A cup, bookmark or note can carry a shared activity with
   immediate local feedback. Do not accumulate a separate dialog per object.

Defer the folded-word activity: attractive output alone does not establish
interesting repeat interaction. Likewise, a large location system, achievement
grind and fixed dialogue imports are not the next priority. Existing `leave_letter`,
reading, Quiet company and return threads are baseline features, not new ideas to
ship again under different names.

The bounded next-version design is [v0.18.0_PLAN.md](../plans/v0.18.0_PLAN.md). No feature
implementation, provider/device acceptance or new Release is implied by this pass.

## Original delivery proposal (superseded where revised above)

### Finish v0.17.3: A thread to return to

Keep the existing next milestone. Deliberately pin a real question or selected
passage, with an editable personal note, and return to it later. Resume with the
original words visibly separate from any generated continuation. Do not invent
what was discussed while the app was closed or save every topic automatically.

The source review found profile key/value storage, events and existing portable
exports. Profile import currently has an explicit allowlist. Before choosing a
representation, test save/reopen, duplicate import, merge/replace and clear
semantics with temporary data. Do not introduce a second DB, silently store a
thread as a factual memory, or inject all saved threads into every prompt.

Observable scenario: pin a selected question, restart with test state, explicitly
resume, then close that thread without losing ordinary conversation history.

### v0.18: At the same small table

A feature-first major version, after the return-thread milestone. Reuse the
existing Engine, speech events, Rose Atelier and menu. The shared-activity entry
should collect these optional interactions, not create more permanent toolbars.

**First increment: One line each.** Write a small poem or very short vignette by
alternating one user-authored line and one generated response. Both authors stay
visible. Allow editing, pausing and ending early; an optional Pressed Page preview
can export the result. This is co-creation, distinct from the existing quote
export or source interpretation. Do not send on every keystroke. Voice can insert
a draft through the existing explicit dictation controls, then the user approves
the line. Let Monika notice an image or turn of phrase instead of grading writing.

Observable scenario: complete two exchanges in either reply language, change a
line before sending, stop a request and export only the approved sequence with
correct author attribution. A failed/cancelled response adds no fabricated line.

**Second increment: A second cup.** Choose tea, coffee or another named drink,
then deliberately invite a short exchange. Add a restrained, original desk
accent and keep the activity compatible with Quiet company. Preparation/return
is reported by the user, not inferred from a timer or webcam. AI varies the
conversation from the chosen drink and the current exchange; no scripted vows,
physical-world observations, forced caffeine advice or affection farming.

Observable scenario: choose a drink, invite, return, finish; exactly those explicit
actions can request dialogue. Hiding the panel does not start chatter or recording.

**Third increment: A folded word.** A few local paper-fold steps form one original
paper keepsake, not an endless click counter. The user may place a word or wish
inside and explicitly ask for Monika's response. Generate a small optional verse
from that supplied word, with user/generated text clearly distinguished. No wish
is automatically added to memory. Use original Qt/vector art, not borrowed
origami sprites. Reuse reviewed exports rather than inventing a new scrapbook DB.

Observable scenario: folding alone is offline; sending a word requires an explicit
action; the original word survives failure/cancellation and bilingual reply rules.

**Later experiment: A small place, not an open world.** A clearly fictional,
user-chosen window-seat/cafe/bookshop setting can hold a few visible interaction
points and an improvised exchange. Scene state is roleplay, not real biography or
permission to browse the desktop. Start with a single place only after the table
activities prove enjoyable; avoid costly maps, hidden hit regions or massive
background downloads.

## What not to transplant

- No fixed dialogue pack disguised as AI creativity; generate within the shared
  activity and keep authoritative facts/source text distinguishable.
- No compulsory achievements, login streaks, jealousy penalties or time-based
  affection gates for ordinary activities.
- No window surveillance, account integrations, cloud music downloads or extra
  permissions to create a sense of closeness.
- No authors' models/assets/scripts without separately reviewed permission and
  attribution. Reading public sources does not authorize copying their resources.
- No Live2D authoring or integration while that independent work is paused.

## Delivery gates

Plan/review each bounded increment, test with synthetic state and fake providers,
audit UTF-8/public resources, commit a rollback checkpoint and publish usable
milestones. Keep microphone/cloud actions explicit. Use normal turn ownership,
language isolation, cancellation and final-text/speech handling instead of adding
parallel Engines. Distinguish automated checks from real desktop/provider
acceptance. Review whether the interaction is enjoyable and compact before
continuing to the next one; do not drift back into repair-only releases.
