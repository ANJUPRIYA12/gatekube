#!/usr/bin/env bash
# Demo 1: Groq rate limit -> wait for retry-after -> daily budget used up -> sections-only answer.
# AI replies: RECORDED (local stub docs/demos/fake_groq.py). No Groq call, no real key.
# Needs: Postgres with the index; the API with /ask (phase 2+).
set -euo pipefail
cd "$(dirname "$0")/../.."
PORT=18901
python3 docs/demos/fake_groq.py --port 18900 --fail-first 2 --retry-after 3 > /tmp/fake_groq.log 2>&1 &
STUB=$!
trap 'kill $STUB 2>/dev/null; kill ${API:-0} 2>/dev/null' EXIT
# A dummy key makes the app use its Groq client; the base URL points it at the stub.
# The key value is a placeholder, not a secret.
GROQ_API_KEY=demo-placeholder-not-a-key GROQ_BASE_URL=http://127.0.0.1:18900/openai/v1 \
LLM_DAILY_BUDGET_DEMO=3 LLM_CACHE_DIR="$(mktemp -d)" \
  uv run uvicorn gatekube.api:app --port "$PORT" > /tmp/demo_api.log 2>&1 &
API=$!
for _ in $(seq 60); do curl -sf "localhost:$PORT/healthz" >/dev/null && break; sleep 2; done

ask() { curl -s -X POST "localhost:$PORT/ask" -H 'content-type: application/json' \
          -d "{\"question\": \"$1\", \"version\": \"v1.38\"}" | jq '{status, llm, attempts, n_closest: (.closest_sections|length)}'; }
echo "== ask 1 (stub answers 429, 429, then 200: the client must wait retry-after each time)"
time ask "how do I scale a statefulset"
echo "== asks 2-4 (budget LLM_DAILY_BUDGET_DEMO=3 runs out)"
ask "what is a pod disruption budget"; ask "how do init containers work"; ask "what is a configmap"
echo "== stub log (timestamps show the waits)"; cat /tmp/fake_groq.log
