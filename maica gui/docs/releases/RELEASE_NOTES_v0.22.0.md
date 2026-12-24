# v0.22.0 - Built-in Monika Live2D via MIT p2l-runtime

Branch: `codex/v0.22-live2d-p2lrt` (from `codex/v0.21-delivery`, `c4549be`).

## Highlights

- **Built-in original Monika Live2D (`.p2lrt`)**: Bundled `monika_master_a.p2lrt`
  under `maica gui assets/runtime/live2d_monika/` with a rig-matched
  `maica_avatar_map.json` (10 standard emotions, 4 standard actions) and
  `PROVENANCE.md`. Exported losslessly from PSD2Live v4.0.0 with tuned
  side-profile/upward deformation and calibrated 3D nose parallax across 24
  non-neutral keyforms.
- **MIT `p2l-runtime` web renderer**: Added `src/p2l.js`,
  `public/p2l_runtime.wasm`, and `src/p2l_adapter.js` to `maica gui/live2d_web/`
  with full MIT third-party attribution in `THIRD_PARTY_NOTICES.md`. Rebuilt
  `dist/` with Vite.
- **Dual-format Live2D support**: Added `.p2lrt` validation, ZIP import,
  allowlist support (no Cubism Core required), diagnostics, and `live2d_probe.py`
  defaults while keeping existing Cubism 4 `.model3.json` user-model support and
  proprietary-file audit rules intact.
- **Preferred Live2D with PNG fallback**: Default `avatar_backend` is now
  `embedded_live2d` (blank `live2d_model_path` resolves to the built-in Monika
  model). Classic MAS PNG sprites remain available both as automatic fallback
  (including offscreen displays or renderer errors) and as a manual choice in
  Settings -> Avatar, alongside a new **Use Built-in** button.

## Verification status

- **Executed locally**:
  - `maica gui/live2d_web`: `node test/performance.test.js` (12/12),
    `node test/p2l_adapter.test.js` (5/5 including real WASM loading of
    `monika_master_a.p2lrt`), `npm test` (29/29), and `npm run build`.
  - Pure Python 3.14 checks: syntax compilation of maintained `.py` files,
    `test_live2d_p2lrt.py` (non-Qt suite), `validate_manifest`,
    `audit_runtime_files`, offline CLI eval sanity check, and `git diff --check`.
- **Pending in PySide6 / CI environment**:
  - This workstation does not have PySide6 installed, so Qt tests in
    `test_live2d_p2lrt.py`, `run_isolated_tests.py --committed`, native
    `QWebEngineView` visual rendering checks (`live2d_probe.py`), and Windows
    packaging builds were not executed locally.
