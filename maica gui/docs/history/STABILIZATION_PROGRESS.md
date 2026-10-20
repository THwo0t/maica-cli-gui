# v0.13.x stabilization tracking

Personal databases/configuration are excluded from development and testing.
Every milestone is tested, committed, pushed and released before the next starts.

| Milestone | Scope | State |
| --- | --- | --- |
| 0.13.1 | OS file isolation, safe output, SQLite snapshots, capture privacy | Released |
| 0.13.2 | Transactions, ordered migrations, import preview and portable data | Released |
| 0.13.3 | Authoritative memory hydration, incremental indexes, authenticated service | Released |
| 0.13.4 | Turn commit/cancel boundaries, stream completeness, summaries and affection | Released |
| 0.13.5 | Streaming speech filter, session ownership, Qt callbacks and Live2D | Released as preview; live hardware acceptance pending |
| 0.13.6 | Bilingual context batching, effective settings, style tools, offline pet | Released as preview; live acceptance pending |
| 0.13.7 | Controller cleanup, canonical packaging, CI and full regression | Preview validated locally; Windows CI and live device/model acceptance pending |
| 0.13.7.1 | Cross-platform manifest hashes and committed-snapshot tests | Corrects the clean-checkout CI failure in 0.13.7; live acceptance still pending |

## Required invariants
- OS isolation is mandatory for file operations; never add an unisolated fallback.
- No real-data migration, reset, import replacement or index rebuild without consent.
- SQLite is authoritative; an index is a disposable derived resource.
- A committed dialogue is immutable; incomplete streaming text is only a draft.
- Tools already executed and audio already heard cannot be undone by cancellation.
- API keys, private logs, databases, backups, models and caches never enter releases.
- All text uses UTF-8; UI and diagnostics are English; reply language is isolated.
- Desktop pet will default offline with explicit main-engine integration.
- No Rust, Electron migration, factory copy, or new paid provider in this work.
