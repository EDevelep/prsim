# Prism

Prism is a dependency free, SQLite backed OpenAI compatible gateway. The repository includes deterministic mock providers so the routing, streaming, cache, metering, and failover demo runs without provider credentials.

## Run

Requires Python 3.9 or newer; no packages to install.

```sh
python3 app.py
```

The server listens on `http://localhost:8000`. Data is persisted in `prism.db` (SQLite WAL mode). Set `PORT` and `PRISM_DB` to change the listener and database. Seed keys are inserted on startup and never overwritten, so existing key values and aliases stay stable.

Demo keys:

| Key | Models | RPM | Monthly budget |
|---|---|---:|---:|
| `prism_demo_fast_01` | fast, auto | 60 | $5 |
| `prism_demo_pro_01` | fast, smart, auto | 120 | $20 |
| `prism_demo_limited_01` | fast, auto | 2 | $0.000001 |

## API

`POST /v1/chat/completions` accepts standard `model`, `messages`, and `stream` fields. Available aliases are `fast`, `smart`, and `auto`; provider names and credentials are never returned to callers. Every successful response includes `x-prism-provider`, `x-prismcache` (`HIT` or `MISS`), `x-prism-fallback`, and `x-prism-cost-usd`. Streaming uses SSE chunks and ends with `data: [DONE]`.

```sh
curl http://localhost:8000/v1/chat/completions \
  -H 'Authorization: Bearer prism_demo_pro_01' -H 'Content-Type: application/json' \
  -d '{"model":"auto","messages":[{"role":"user","content":"Prove the Pythagorean theorem"}]}'
```

`GET /v1/models` lists aliases. `GET /v1/usage` returns usage aggregated by key, recent request logs, and cache hit rate. `/` (also `/admin`) serves a simple live operations console. `/health` is a health check.

Error response types are `invalid_api_key` (401), `model_not_allowed` (403), `budget_exhausted` (402), and `rate_limited` (429). Other malformed requests use `invalid_request_error`.

## Design

The HTTP handler uses a provider adapter boundary (`MockProvider`). Alias configuration and retry settings live in `gateway_config.sample.json`; token prices are in `model_pricing.json`; seed tenant keys live in `seed_keys.json`. `PRISM_FAIL_PROVIDER=mock-fast` makes the fast mock fail so its configured smart fallback is exercised. Provider failures are retried with exponential backoff. A production HTTP provider adapter should apply `provider_timeout_seconds` to its network call; the shipped mock adapters are local and cannot hang on an upstream network.

`auto` applies a prompt classifier before selecting the fast or smart alias. The labeled eval contains short difficult and long trivial examples. This is a transparent heuristic classifier, not a trained model; replace `classify()` with a model-backed judge when deploying against real traffic.

Cache entries are scoped by the complete virtual key, so different keys cannot see one another's cached responses. The dependency free cache normalizes content words and compares Jaccard similarity. This semantic approximation is useful for the demo but should be replaced by embedding-based similarity for broader paraphrase coverage.

SQLite serializes RPM admission with `BEGIN IMMEDIATE` and WAL, including across worker threads. Usage and request details are persisted in the same database. Cost is derived from provider-reported input/output tokens and the configured price table; cache hits cost zero. Request logs include key, tenant, requested and selected model, provider, status, tokens, cost, cache outcome, fallback, and latency.

## Verification

Run the requested scripts:

```sh
python3 scripts/smoke_test.py
python3 scripts/load_test.py
python3 scripts/routing_eval.py
```

`verification_report.md` records the results from this workspace. Test scripts use isolated databases under `/tmp`.

## Limitations

This starter ships mock providers only; it does not include real provider credentials or adapters. The sample seed keys are demo secrets and must be replaced before deployment. Budget admission checks persisted spend before the provider request; exact concurrent reservation of unknown final token costs would require a reservation policy (for example, a per-request maximum cost) and is not claimed by this demo. The eval accuracy is measured on its small fixed labeled set and does not establish general routing quality.

### Demo failover

Run the gateway with the primary mock provider disabled, then send a `fast` request to observe the `mock-smart` fallback:

```sh
PRISM_FAIL_PROVIDER=mock-fast python3 app.py
```

For script output and load measurements, see [`verification_report.md`](verification_report.md). The app defaults to port 8000 and listens on all interfaces; use `PORT=8001` if that port is already occupied.
