# v0.13.7.1 - Cross-platform packaging validation preview

## Fix
- The first clean-checkout CI run for v0.13.7 found four public README/JSON
  resources whose working-copy CRLF differed from Git's normalized LF blobs.
  Local-copy tests alone had not detected this. No private data was involved.
- Manifest format 2 normalizes only CRLF to LF for explicitly listed UTF-8 text
  file types. Whitespace, contents and binary resources remain hash-pinned.
  Existing format 1 manifests still use raw-byte checks.
- Added regressions for CRLF/LF equivalence, changed text rejection, invalid
  UTF-8 rejection and byte-exact binary validation.
- The isolated test runner now offers `--committed`; CI uses it to test HEAD
  content rather than a potentially different local working copy.
- The Windows native check also exposed eager home-directory resolution inside
  the credential-stripped embedding child. Owned services now receive an explicit
  state directory without inheriting HOME or provider credentials. Configured state
  locations no longer evaluate an unused home-directory fallback. Startup errors
  report only a fixed stage name, never a raw child exception or bootstrap payload.

## Validation and compatibility
- 101 deterministic regressions and the existing offscreen smoke suite run with
  synthetic temporary state. No personal configuration/database is used.
- No schema, conversation, voice, sandbox or user-data format changes.
- This supplements v0.13.7 rather than replacing its tag or commit history.
- It remains a preview: real Aliyun audio, microphone, VTS/Cubism models and
  real-model/API conversations still require separate device/account acceptance.
- GitHub source archives do not include models, Cubism Core or private data.
  Native CI packages are tested but are not automatically uploaded.
