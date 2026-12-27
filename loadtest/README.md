# Load tests (phase 6)

Tool: **k6 2.4.0** (`grafana/k6:2.4.0` image; version checked 2026-12-26 with
`git ls-remote --tags https://github.com/grafana/k6`). Why k6 and not Locust:
[docs/decisions/0045-load-test-tool-k6.md](../docs/decisions/0045-load-test-tool-k6.md).

| file | what |
|---|---|
| `k6/search.js` | `GET /search`, constant-arrival-rate stages (`RATES=0.5,1,2`), per-stage numbers |
| `k6/ask.js` | `POST /ask`, **recorded AI replies only**: aborts unless every reply says `"llm": "recorded"` |
| `k6/queries.js` | load-test queries (not eval questions; never used for quality) |
| `run-local.sh` | `/search` against the API image in a 512 MB container, writes `eval/results/load-<date>.{json,md}` |
| `report.py` | turns k6 summaries + docker samples into the result files (copies measured numbers only) |

## /search locally (no AI model involved)

```bash
docker compose up -d db                 # Postgres with the full index (uv run gatekube index)
scripts/docker-build.sh gatekube-api:dev
loadtest/run-local.sh gatekube-api:dev  # ~7 min; fresh 512 MB container per search mode
```

## /ask (recorded AI replies — never Groq)

Every /ask load test and every rollback demo uses **recorded AI replies** (`LLM_MODE=recorded`),
so it spends none of the Groq free-tier budget and is never a quality result. Reports must say so
in their first line. Start the API with `LLM_MODE=recorded`, then:

```bash
docker run --rm --user "$(id -u)" --network host -v "$PWD/loadtest/k6:/scripts:ro" -v "$PWD:/out" \
  grafana/k6:2.4.0 run -e BASE_URL=http://127.0.0.1:8000 -e RATES=0.5,1 -e SUMMARY_FILE=/out/ask-summary.json \
  /scripts/ask.js
```

Report template first line (copy as is):

> **All /ask numbers below were measured with recorded AI replies (LLM_MODE=recorded); they measure
> the system around the model, not answer quality or Groq latency.**

Status: /ask load test **not measured yet** (the recorded-replies mode is part of phase 2/3 code).

## Results so far

- [`eval/results/load-2026-12-27-pre-fix.md`](../eval/results/load-2026-12-27-pre-fix.md) — **pre-fix**
  image. Found two real problems: `hybrid_rerank` was OOM-killed in a 512 MB container at 0.5 req/s
  (sequential requests peak at ~461 MiB, so overlapping requests are the likely cause), and `hybrid` returned HTTP 500 on 2.9 % of requests at 20 req/s
  (one database connection shared across threads). Not the project's load-test result; re-run
  after the fixes.
