# Synthetic performance baseline

Reproduce with `python -B "maica gui/performance_baseline.py"`.
Measured on Arch Linux, Python 3.14.7, September 16, 2026. One run, not a service
level guarantee. Temporary SQLite only; no personal data, API call or model loaded.

| Measurement | Milliseconds |
| --- | ---: |
| Fresh Python process importing Engine | 345.474 |
| Engine open after imports (temporary empty DB) | 6.845 |
| Build 1,000 synthetic 1,024-dimensional memory vectors | 146.652 |
| First retrieval and SQLite hydration | 8.938 |
| Subsequent retrieval median, ten queries | 0.807 |
| Index maintenance after editing one memory | 22.926 |
| Unchanged index check | 7.230 |
| Local cancellation-token check median | 0.002 |
| Maximum idle offscreen Qt timer delay over 50 samples | 0.351 |

Initial build encoded 1,000 records; the single edit encoded **one**. FAISS assembly
and metadata are still linear in total records, so this does not establish
hundred-thousand-record performance. Synthetic vectors do not measure Qwen loading
or inference. Local token latency is not HTTP cancellation latency. Idle timer
jitter is not loaded GUI responsiveness. Real API, TTS device, model cold/warm
loading, Live2D rendering and Windows baseline remain unmeasured.

## Native package auditing

The real 1.6 GiB development bundle passed a credential-pattern scan in 7.7 seconds
with a warm filesystem cache. A literal-prefix prefilter avoids expensive regular
expression scans on irrelevant binary blocks; symlink aliases are content-scanned
once while every path is still checked. This is an audit-throughput observation,
not a chat inference benchmark or a guarantee that all possible secrets are detected.
