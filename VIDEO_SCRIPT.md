# Prism explainer video script (about 2 minutes)

## Opening · 0:00–0:15

**Show:** Prism Ops dashboard, then the project title.

**Say:** “Prism is a small AI gateway between an application and model providers. It routes requests, streams responses, handles provider fallback, caches repeated questions, and records usage by virtual key.”

## Unified API and streaming · 0:15–0:45

**Show:** Run one `fast` curl request and point out the provider and cost headers. Then run the `auto` streaming request with `curl -N`.

**Say:** “Clients use one OpenAI-style endpoint and a virtual key. The gateway chooses the provider and returns Prism headers. The `auto` alias classifies the prompt. Streaming returns chunks as server-sent events and closes with `[DONE]`.”

## Semantic cache · 0:45–1:05

**Show:** Send ‘What is a prism?’ and then ‘Please tell me what a prism is’ with the same key. Point out `x-prismcache: HIT` on the second response and the console hit counter.

**Say:** “The cache compares normalized terms for similarity and is scoped to a virtual key. Repeated or paraphrased prompts can avoid another mock-provider request.”

## Failure, budgets, and logs · 1:05–1:35

**Show:** Restart with `PRISM_FAIL_PROVIDER=mock-fast`, send a `fast` request, and show `mock-smart` plus `x-prism-fallback: true`. Then show rate or budget rejection and the usage log.

**Say:** “When the primary provider fails, Prism retries and uses the configured fallback. Virtual keys have model, request-rate, and monthly budget limits. The usage API records tokens, cost, cache result, provider, fallback, and latency.”

## Verification and limitations · 1:35–2:00

**Show:** Run the smoke test, load test, and routing evaluation. Finish on `verification_report.md`.

**Say:** “The included smoke test covers streaming, semantic caching, fallback, and authorization. The concurrent load run had zero over-admission against the two-request-per-minute key limit. The fixed routing set scored 12 out of 12. This is a mock-provider demo: its classifier is heuristic and its cache uses lexical similarity rather than production embeddings.”

## Recording notes

Capture the browser console and a terminal with the commands legible. Keep virtual keys visible only as demo keys. Do not imply that mock providers or the small fixed evaluation establish production performance. Save the final recording as MP4 before uploading it to the destination selected for submission.
