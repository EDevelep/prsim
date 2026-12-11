# Prism demo guide

## Start the gateway

From the project root:

```sh
python3 app.py
```

Open [http://localhost:8000](http://localhost:8000). The operations console shows usage and recent requests. The app uses SQLite at `prism.db` and seeds the three demo virtual keys at startup.

## Show the request path

1. In the console/API, use the pro key `prism_demo_pro_01`.
2. Send a normal request to the fast alias:

   ```sh
   curl -i http://localhost:8000/v1/chat/completions \
     -H 'Authorization: Bearer prism_demo_pro_01' \
     -H 'Content-Type: application/json' \
     -d '{"model":"fast","messages":[{"role":"user","content":"What is a prism?"}]}'
   ```

3. Send a paraphrase with the same key to show the semantic cache hit:

   ```sh
   curl -i http://localhost:8000/v1/chat/completions \
     -H 'Authorization: Bearer prism_demo_pro_01' \
     -H 'Content-Type: application/json' \
     -d '{"model":"fast","messages":[{"role":"user","content":"Please tell me what a prism is"}]}'
   ```

   Check `x-prismcache: HIT`. A different key has a separate cache namespace.

4. Show smart routing and token streaming:

   ```sh
   curl -N http://localhost:8000/v1/chat/completions \
     -H 'Authorization: Bearer prism_demo_pro_01' -H 'Content-Type: application/json' \
     -d '{"model":"auto","stream":true,"messages":[{"role":"user","content":"Prove the Pythagorean theorem"}]}'
   ```

   The stream ends with `data: [DONE]`; inspect the Prism headers and the console usage table.

5. Demonstrate live fallback by stopping the server and restarting it with `PRISM_FAIL_PROVIDER=mock-fast python3 app.py`. Submit a `fast` request; it should return `x-prism-provider: mock-smart` and `x-prism-fallback: true`.

6. Show rate limiting using `prism_demo_limited_01` and send three quick requests. Its configured limit is 2 requests per minute. Its very small budget can also reject requests, so show the error type in the response.

7. Open [http://localhost:8000/v1/usage](http://localhost:8000/v1/usage) to see per-key totals, cache hits, costs, recent requests, fallback, and latency.

## Reproduce verification

In separate terminal sessions, run:

```sh
python3 scripts/smoke_test.py
python3 scripts/load_test.py
python3 scripts/routing_eval.py
```

The smoke and load scripts start their own isolated gateway processes and use temporary databases. The routing evaluation reports accuracy for each labeled case. `verification_report.md` contains the latest recorded output summary.

## Video outline

Capture the local console and terminal while demonstrating a normal completion, an SSE completion, an `auto` hard prompt, a paraphrased cache hit, budget/rate rejection, and a fallback restart. Narrate that the providers and routing judge are deterministic demo mocks; the classifier and semantic similarity are intentionally small local substitutes. Include the three verification commands and their output at the end.
