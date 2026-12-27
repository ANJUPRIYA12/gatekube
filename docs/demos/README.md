# Failure demos (phase 6)

Each demo is a script you can run, what you should see, and which parts use **recorded AI
replies**. No demo calls Groq. Nothing here is a quality result.

| # | demo | script | AI replies | needs |
|---|---|---|---|---|
| 1 | Groq rate limit → wait for `retry-after` → daily budget used up → sections-only answer | `01-groq-rate-limit.sh` + `fake_groq.py` | recorded (local stub that imitates Groq's 429 + headers) | `/ask` (phase 2) |
| 2 | Database down → API answers 503, healthz reports it, recovers when the DB is back | `02-db-down.sh` | none for /search; recorded for /ask | API image, Docker |
| 3 | Kafka poison message → 3 attempts → failed-messages topic; duplicates change nothing | `03-kafka-poison-dlq.sh` | none | phase-4 compose stack |
| 4 | Bad canary → analysis fails at 20 % → automatic rollback | `04-bad-canary.sh`, `.github/workflows/aws-session.yml` | recorded | cluster with Argo Rollouts + Prometheus |
| 5 | API pod killed under traffic → Service keeps answering, pod replaced | `05-pod-kill.sh` | none (/search traffic) | any cluster with the chart |

## 1. Groq rate limit
**Expected:** the stub log shows `429, retry-after 3s` twice, then `200`; the gap between the
stub's timestamps is ≥ 3 s each time (the client obeyed `retry-after`, no hammering). Ask 1 ends
`status: answered, llm: groq` *(the app thinks it talked to Groq; the reply is the stub's
recorded text)*. Once the demo budget (`LLM_DAILY_BUDGET_DEMO=3` calls) is used, later asks
return `status: budget_exhausted` with `closest_sections` filled and `answer: null` — the user
still gets the best matching sections. **Observed:** not run yet (needs phase-2 `/ask`).

## 2. Database down
**Expected (target behaviour):** with the DB stopped, `/search` and `/ask` return **503** quickly
(not a hang, not 500), `/healthz` stays up and reports the database as down, and everything
answers 200 again once the DB is back, without restarting the API.

**Observed 2026-12-27 with the pre-fix image** (`gatekube-api:loadtest-b29c48b`, API started
while the database was unreachable): the process **exited at start-up** (exit code 3,
`psycopg.OperationalError: connection failed ... Connection refused`), so `/healthz` did not
answer at all. That is the gap this demo exists to show; re-run `02-db-down.sh` after the
connection-pool change to record the fixed behaviour.

## 3. Kafka poison message
**Expected:** the consumer log shows three failed attempts for the bad message, then it is
published to the failed-messages topic (offset +1) with headers naming the error and attempt
count; the main topic keeps flowing. Re-sending a valid change for the same page twice leaves
the section counts unchanged (idempotent: fingerprints match, nothing re-embedded).
**Observed:** not run yet (phase-4 stack; topic names may need `TOPIC=` / `DLQ=`).

## 4. Bad canary → automatic rollback
The "bad" release is the good image plus `deploy/canary-demo/fault_app.py`: ~30 % of
/search and /ask fail with 500 and the rest are 1.5 s slower, while `/healthz` stays green — a
readiness probe alone would let it through.
**Expected:** Argo Rollouts shifts 20 % (1 of 5 pods) to the bad version; the AnalysisRun's
error-rate / p95 query fails twice; the rollout is **aborted**, phase `Degraded`, the canary
ReplicaSet scaled to 0, all serving pods on the previous tag. The good release before it goes
20 % → analysis passes → 100 %.
**Observed:** bad image verified locally 2026-12-27: 4 of 12 `/search` calls returned 500 and
the others took ~1.57 s instead of ~0.05 s; `/healthz` returned ok. The rollout itself has not
run yet (needs the chart + a cluster).

## 5. Pod killed
**Expected:** 120 requests from an in-cluster pod; at most a couple fail during the few hundred
milliseconds the Service still routes to the deleted pod; a new pod is Ready within ~1 min
(models are baked into the image, so start-up is load-only).
**Observed:** not run yet.
