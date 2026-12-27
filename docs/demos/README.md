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
still gets the best matching sections.
**Observed 2026-12-27** (`eval/results/demo-01-groq-rate-limit-2026-12-27.txt`, local stub, not Groq):
stub log `429` at 02:24:18, `429` at 02:24:22, `200` at 02:24:25, so both `retry-after 3s` waits were obeyed.
Asks 1-3 used 6 stub calls (the budget is per model: writer + checker), and ask 4 returned
`budget_exhausted` with 5 `closest_sections`. Asks 1-3 ended `refused` because the stub's canned
text does not pass the citation check. This checks the mechanics only, not quality.

## 2. Database down
**Expected (target behaviour):** with the DB stopped, `/search` and `/ask` return **503** quickly
(not a hang, not 500), `/healthz` stays up and reports the database as down, and everything
answers 200 again once the DB is back, without restarting the API.

**Observed 2026-12-27, pre-fix image** (`gatekube-api:loadtest-b29c48b`): the API **exited at
start-up** when the DB was unreachable (exit code 3, `psycopg.OperationalError`).

**Observed 2026-12-27 after the fix** (decision 0009; `eval/results/demo-02-db-down-2026-12-27.txt`):
DB up → `/readyz` 200, `/search` 200. DB stopped → `/healthz` 200 (process up), `/readyz` and
`/search` **503 "database unavailable"**. DB back → `/readyz` and `/search` 200 again, same
container, no restart. `/ask` answered 200 with `status: error` throughout because no recorded AI
replies exist yet (they need a Groq key).

## 3. Kafka poison message
**Expected:** a valid update is applied once, and sending it again is a duplicate (database digest unchanged).
A malformed message goes to `gatekube.page-updates.dlq` **at once** (it can never succeed, so
no retries; decision 0031). An update that always fails is retried (2 s, 4 s) and goes to the DLQ
after **3 attempts**. Neither failure changes the database.
**Observed 2026-12-27** (`eval/results/demo-03-kafka-dlq-2026-12-27.txt`, full index, local
Kafka 4.4.0): exactly that. Digest `7c2fff19…` before, after, after the replay and after both
failures. DLQ headers carry `reason=permanent attempt=1` and `reason=max_attempts attempt=3`.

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
