# 0045 — Load tests with k6; /ask load uses recorded AI replies only

**Status:** accepted, 2026-12-26

## Context
Phase 6 needs load tests for /search and /ask that run locally and inside a cluster, and the
Groq free tier (100 calls/model/day) cannot absorb a load test.

## Decision
- **k6 2.4.0** (single static binary / small image): open-model `constant-arrival-rate`
  stages, built-in percentiles and thresholds, JSON summary, runs as a Kubernetes Job for the
  canary traffic too.
- /search load uses no AI model. /ask load requires `LLM_MODE=recorded`: `ask.js` checks the
  first reply in `setup()` and every reply after; any `llm != "recorded"` aborts the test.
- Each search mode runs in a fresh 512 MB container (so one crash cannot spoil the next mode),
  and the report records OOM kills, restarts and log errors next to the latency numbers.
- Reports only contain what k6 and Docker measured (`loadtest/report.py`).

## Alternatives
- Locust: Python (same language as the app), but a closed model (users wait for replies), so
  queueing hides overload; heavier to run as a load generator on a small box.
- hey / wrk: fine for one URL, no scenarios or per-stage reporting.

## Consequences
- JavaScript test scripts in a Python repo (small and self-contained).
- The first run (pre-fix image) found an OOM kill under overlapping rerank requests and 500s at
  20 req/s — see `eval/results/load-2026-12-27-pre-fix.md`.
