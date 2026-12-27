# 0024 — One daily Groq test budget shared by every workflow

**Status:** accepted, 2026-12-26

## Context
Three workflows spend Groq test calls (answer gate, full run, prove-gate-blocks), on different
branches. Groq counts per organisation, so together they must stay within 60 calls per model
per day, or the live demo loses its 40.

## Decision
- All three share the concurrency group `groq-tests` (one Groq run at a time).
- Each run charges what it used to an artifact `groq-calls` = `{"date", "calls"}` (max calls on
  any one model; worst case `2 × questions` if the result does not report usage).
- Before running, `scripts/groq_calls_today.sh` sums today's `groq-calls` artifacts from all
  runs via the Actions API, and `gatekube budget remaining` gives what is left; that number is
  passed to the runner as `LLM_DAILY_BUDGET_TESTS`.

## Alternatives
- actions/cache ledger: caches are scoped per branch, so PR runs and main runs would not see
  each other's charges.
- A ledger in a database: needs a hosted DB secret in CI; more moving parts.

## Consequences
- Needs `actions: read` permission. Artifacts expire after 3 days (enough for "today").
