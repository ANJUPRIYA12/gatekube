# 0022 — The 80-question run is spread over 2–3 days

**Status:** accepted, 2026-12-26

## Context
Worst case a question costs the writer model 2 calls (first try + one retry with a wider
search). 80 dev questions × 2 = 160 calls, but tests may use only 60 calls per model per day.

## Decision
- `full-eval.yml` runs daily (03:23 UTC) and on demand. Each day it asks the shared ledger how
  many test calls are left, runs `floor(left / 2)` questions (≤ 30), and records the slice.
  80 questions finish on day 3 (30 + 30 + 20) if no gate run used budget that day.
- State (question list, slices done, code fingerprint) is a small JSON in `eval/state/`,
  carried between days with **actions/cache** (restore newest `full-run-*`, save a new key each
  run). Chosen over artifacts because a scheduled run always uses the default branch, so all
  runs see the same cache, and restore needs no API calls. If the cache is evicted (7 days
  unused) the run restarts: slower, never wrong.
- If prompts, LLM/answer/search code, settings or config change mid-run, the run restarts:
  slices from different code are not one measurement.
- Merging slices: rates and averages weighted by question count (or by
  `metrics.denominators` if the runner provides them); p50/p95 latency = the **max** over
  slices, an upper bound, stated in the result's notes.
- A finished real run on `main` is committed to `eval/results/answer-full-<date>.json`, which
  the Quality page shows at its next build.
- Holdout questions are never in this run.

## Alternatives
- Reply cache only (re-run all 80 daily, cached replies cost nothing): latency would then be
  measured on cache hits, which makes the speed metric meaningless.
- Paid tier: against the zero-cost rule.

## Consequences
- Exact pooled percentiles need per-question latencies in the slice results; until the runner
  writes them, merged latency is an upper bound.
