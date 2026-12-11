# Prism verification report

Environment: Python 3.9, SQLite, deterministic mock adapters. Test databases are isolated under `/tmp`.

## Results

- Routing eval: **12/12 (100%)** on the included labeled cases, including short-hard and long-trivial traps.
- Smoke test (latest run): **PASS** completion/provider headers, paraphrased cache hit, stream `[DONE]`, invalid-key and model-allowlist rejection, persisted usage, and fast-provider failure with successful retry/fallback.
- Concurrent load (latest run): 40 simultaneous requests using a key limited to 2 RPM; **2 accepted**, 16 rejected with 429, and 22 rejected with 402 after the deliberately tiny budget was exhausted. **Over-admission: 0** relative to the 2 RPM limit.
- Accounting: smoke test confirmed usage persisted. Costs are calculated from provider usage and `model_pricing.json`; cache hits are logged at $0.
- Latency: responses used local mock adapters; this script reports no percentile timings, so no latency summary is claimed.

The load key's tiny budget intentionally causes budget rejections to appear alongside RPM rejections. Re-run scripts to reproduce; the scripts create fresh temporary databases.

## Scope

The checks exercise the mock adapter implementation. No real provider outage, production throughput, broad semantic recall, or trained routing model was benchmarked.
