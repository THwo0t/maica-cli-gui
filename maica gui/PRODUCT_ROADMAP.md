# MAICA product roadmap

## Current delivery

v0.21.0 turns the v0.20.11 code into an understandable source checkout and
audited light desktop package. The engine, dialogue mechanisms and user data
schema remain the existing baseline.

Completed baseline: v0.20.11 at 842cd28, including Claude's v0.20.10 activity
ownership and negation fix. Its committed-source checks passed 537 cases, with
two Windows-only skips, plus smoke. The development branch is backed up remotely.

The [v0.21.0 plan](docs/plans/v0.21.0_PLAN.md) covers current documentation,
synthetic screenshots, native package checks and downloadable Windows CI output.
Results belong in the [release notes](docs/releases/RELEASE_NOTES_v0.21.0.md);
native voice/model acceptance is reported separately.

## Next: character dialogue quality

Prepare fixed English and Chinese scenes for everyday chat, affection,
comfort, ordinary philosophy, serious discussion and memory references.
Compare response quality and request count before changing persona, example
retrieval or metadata prompting. Keep curated core examples under user control.
Real API evaluation needs an explicitly authorized session.

## Later: companion experiences

Review how people use reading, shared writing, listening, saved threads and the
second-cup scene. Choose a compact useful addition from observed experience;
reuse the one Engine and existing ownership rules.

## Collaborative Live2D

Agree on one complete original drawing and proportions before layer work or
rigging. Keep the existing independent authoring checkpoint preserved until that
review. The runtime can continue to accept supported user models.

## Working agreements

Plan each numbered increment before implementation. Commit and push the working
branch as a backup; tagging, Releases and a master merge are publication decisions.
Use UTF-8, temporary test data and the existing engine. Native audio and cloud
acceptance require direct interaction. Keep real memories and credentials intact.

The full preceding roadmap is preserved in
[development history](docs/history/PRODUCT_ROADMAP_v0.20.11.md).
See the [changelog](docs/CHANGELOG.md) for versioned links.
