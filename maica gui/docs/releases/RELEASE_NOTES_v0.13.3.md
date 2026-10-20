# v0.13.3 - Authoritative retrieval and private embedding instances

## Changes
- Vector candidates contain IDs, hashes and scores only. Current SQLite records
  supply the injected text; missing or edited records cannot revive stale text.
- Added/changed memory text is embedded incrementally. Tags and importance do not
  trigger re-embedding. Deletion and an empty library produce valid new generations.
- Manifest, metadata and FAISS are validated before publication. Database revision
  checks prevent a concurrent edit from publishing a falsely current generation.
- Old generations remain available after failed builds. The two most recent
  completed generations are retained; missing/corrupt indexes fall back to SQLite.
- Background maintenance coalesces changes and retries failures with backoff.
  Queries do not wait behind whole-index construction or model loading.
- Each embedding subprocess binds its own ephemeral loopback port and requires a
  fresh per-instance token. Bootstrap uses stdin, not arguments or persisted config.
- Health checks return cached identity only, without loading weights or opening a DB.
- Requests verify database/model/language/protocol identity, constrain sizes,
  concurrency and timeouts, and forbid redirects or environment proxy routing.
- Apply restarts an owned instance with a filtered runtime config; it never reuses
  an arbitrary process returning `ok` on a configured port. GUI in-process vector
  loading is disabled even if the old unsafe override was set.
- Example index manifests bind the model and bank language. Legacy indexes without
  manifests require an explicit rebuild; no personal data was rebuilt in development.

## Compatibility and limits
- No new database migration after v0.13.2/schema 5.
- `embedding_service_host` and `embedding_service_port` remain readable legacy
  values, but are ignored for owned process launch. No unauthenticated manual
  service attachment is supported. Autostart off leaves non-vector fallback active.
- Incremental embedding saves model work; assembling and writing the resulting
  FAISS generation is still linear in library size. This is not an unbounded-scale
  index implementation. The configured model remains an external local resource.
- Import/reset/delete invalidate derived data. SQLite checks remain mandatory even
  before maintenance finishes. Private index generations are excluded from releases.

## Validation
- Arch Python 3.14.7: 13 security tests, 19 data tests and 11 vector/service tests,
  including real authenticated subprocess startup and two successive languages.
- Full clean-copy smoke suite, Qt offscreen GUI, UTF-8 compilation, diff and secret audit.
- Vector tests use small synthetic embeddings with real FAISS; no downloaded model,
  private memory, account API call or personal database participates in testing.
- Real model latency, paid speech, microphone, Live2D/VTS, Windows packaging and
  Python 3.13 are not validated by this patch's local tests.
