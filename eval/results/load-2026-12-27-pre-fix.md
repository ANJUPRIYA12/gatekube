# Load test: GET /search (no AI model involved)

> **PRE-FIX** — measured against an API image from BEFORE the database connection-pool fix. It documents the failure that the fix addresses; it is NOT the project's load-test result.

- Measured at: 2026-12-27T01:46:19+00:00 (git f0f639047fca)
- Command: `LABEL=pre-fix loadtest/run-local.sh gatekube-api:loadtest-b29c48b (PORT=18080 MEMORY=512m STAGE_SECONDS=60 RERANK_RATES=0.5,1,2 HYBRID_RATES=5,10,20)`
- Image: `gatekube-api:loadtest-b29c48b` (sha256:b29c48b34971), container memory limit 512m, 1 uvicorn worker, a fresh container per mode
- Machine: Intel(R) Xeon(R) Processor @ 2.10GHz, 4 CPUs, 16087 MB RAM, Docker 29.10.2, kernel 6.18.44-fc-v5705; load generator grafana/k6:2.4.0 on the same host
- Host load average (1/5/15 min) before: 1.39 0.36 0.12, after: 9.43 5.41 2.41 (other work on the host was not controlled)
- Database: local Postgres 17 + pgvector (docker compose) with the full 3-version index, same host
- Each stage: constant arrival rate for 60 s; requests pick a random query (loadtest/k6/queries.js) and a random version

## Results

| mode | target rps | completed / stage s | completed | dropped | error rate | p50 ms | p95 ms | p99 ms | max ms |
|---|---|---|---|---|---|---|---|---|---|
| hybrid | 5.0 | 5.017 | 301 | 0 | 0 | 45.1 | 95.0 | 119.2 | 140.9 |
| hybrid | 10.0 | 10.0 | 600 | 0 | 0 | 44.8 | 91.4 | 136.6 | 186.7 |
| hybrid | 20.0 | 20.017 | 1201 | 0 | 0.0291 | 45.4 | 108.7 | 185.0 | 242.0 |
| hybrid_rerank | 0.5 | 0.5 | 30 | 0 | 0.9667 | n/a | n/a | n/a | n/a |
| hybrid_rerank | 1.0 | 1.0 | 60 | 0 | 1 | n/a | n/a | n/a | n/a |
| hybrid_rerank | 2.0 | 2.017 | 121 | 0 | 1 | n/a | n/a | n/a | n/a |

`n/a` = not meaningful: most requests in that stage failed, so their latency is not reported.

## Container state per mode

| mode | peak MiB (docker stats, 2 s samples, excl. cache) | cgroup peak MiB (incl. cache) | OOM killed | running at end | top log errors |
|---|---|---|---|---|---|
| hybrid | 474.7 | 512.0 | False | True | 35 Traceback (most recent call last):; 35 ERROR: Exception in ASGI application; 1 INFO: 127.0.0.1:57062 - "GET /search?q=run%20a%20job%20to%20completion&version=v1.37&mode=hybrid HTTP/1.1" 500 Internal Server Error; 1 INFO: 127.0.0.1:57050 - "GET /search?q=configure%20a%20pod%20to%20use%20a%20configmap&version=v1.36&mode=hybrid HTTP/1.1" 500 Internal Server Error; 1 INFO: 127.0.0.1:57036 - "GET /search?q=run%20a%20job%20to%20completion&version=v1.36&mode=hybrid HTTP/1.1" 500 Internal Server Error |
| hybrid_rerank | 511.8 | n/a | True | False | none |

## Notes

- `dropped` = requests k6 could not start on time because every virtual user was still waiting for a reply; any dropped requests mean the API is past its capacity at that rate.
- `completed / stage s` counts requests finished in the stage (including the up to 30 s graceful stop), divided by the stage length.
- The load generator, the API and Postgres share one host, so these numbers are a lower bound for a dedicated deployment and are not comparable to cloud numbers.
- /ask was NOT load tested in this run. /ask load tests must use recorded AI replies (LLM_MODE=recorded); see loadtest/README.md.
