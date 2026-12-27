# Load test: GET /search (no AI model involved)

> **POST-FIX** — measured after the concurrency fixes (decision 0009). The pre-fix run is `load-2026-12-27-pre-fix.md`.

- Measured at: 2026-12-27T02:13:32+00:00 (git e16eb65fc9f9)
- Command: `LABEL=post-fix loadtest/run-local.sh gatekube-api:dev (PORT=18080 MEMORY=512m STAGE_SECONDS=60 RERANK_RATES=0.5,1,2 HYBRID_RATES=5,10,20)`
- Image: `gatekube-api:dev` (sha256:fad045a9e853), container memory limit 512m, 1 uvicorn worker, a fresh container per mode
- Machine: Intel(R) Xeon(R) Processor @ 2.10GHz, 4 CPUs, 16087 MB RAM, Docker 29.10.2, kernel 6.18.44-fc-v5705; load generator grafana/k6:2.4.0 on the same host
- Host load average (1/5/15 min) before: 1.96 2.89 2.94, after: 2.74 2.66 2.81 (other work on the host was not controlled)
- Database: local Postgres 17 + pgvector (docker compose) with the full 3-version index, same host
- Each stage: constant arrival rate for 60 s; requests pick a random query (loadtest/k6/queries.js) and a random version

## Results

| mode | target rps | completed / stage s | completed | dropped | error rate | p50 ms | p95 ms | p99 ms | max ms |
|---|---|---|---|---|---|---|---|---|---|
| hybrid | 5.0 | 5.0 | 300 | 0 | 0 | 40.4 | 59.3 | 66.0 | 76.4 |
| hybrid | 10.0 | 10.017 | 601 | 0 | 0 | 39.1 | 58.5 | 66.4 | 70.8 |
| hybrid | 20.0 | 20.017 | 1201 | 0 | 0 | 41.3 | 71.8 | 84.3 | 116.3 |
| hybrid_rerank | 0.5 | 0.5 | 30 | 0 | 0 | 718.0 | 932.5 | 1036.9 | 1075.0 |
| hybrid_rerank | 1.0 | 1.017 | 61 | 0 | 0 | 691.1 | 810.2 | 920.6 | 994.2 |
| hybrid_rerank | 2.0 | 1.85 | 111 | 0 | 0 | 14287.1 | 20103.5 | 20414.8 | 20446.2 |

`n/a` = not meaningful: most requests in that stage failed, so their latency is not reported.

## Container state per mode

| mode | peak MiB (docker stats, 2 s samples, excl. cache) | cgroup peak MiB (incl. cache) | OOM killed | running at end | top log errors |
|---|---|---|---|---|---|
| hybrid | 462.7 | 473.1 | False | True | none |
| hybrid_rerank | 488.9 | 498.9 | False | True | none |

## Notes

- `dropped` = requests k6 could not start on time because every virtual user was still waiting for a reply; any dropped requests mean the API is past its capacity at that rate.
- `completed / stage s` counts requests finished in the stage (including the up to 30 s graceful stop), divided by the stage length.
- The load generator, the API and Postgres share one host, so these numbers are a lower bound for a dedicated deployment and are not comparable to cloud numbers.
- /ask was NOT load tested in this run. /ask load tests must use recorded AI replies (LLM_MODE=recorded); see loadtest/README.md.
