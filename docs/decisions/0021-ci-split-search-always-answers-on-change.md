# 0021 — CI split: search tests on every change, answer tests only when answers can change

**Status:** accepted, 2026-12-26

## Context
Search tests cost nothing but CPU minutes. Answer tests spend Groq calls, and tests may use only
60 calls per model per day (the demo keeps 40 of the 100).

## Decision
- `ci.yml` on every push and PR: ruff, unit, integration (pgvector service container), the web
  site, and the search tests — build the index (docs, model files and an index dump cached),
  run `gatekube eval-retrieval`, gate against `eval/baselines/live-retrieval.json`.
- `answer-gate.yml` only when `prompts/`, `src/gatekube/{llm,answer,search}/`, `settings.py`
  or `config/` change (or by hand): the 20 fixed dev questions, then the gate against
  `live-answer.json`.
- Without the `GROQ_API_KEY` secret (e.g. fork PRs) the answer gate runs the fake client:
  mechanics only, labelled "NOT a quality result", and the job does not pass/fail on quality.
- All Groq-using workflows share one concurrency group (`groq-tests`) and a daily call ledger
  (0024). If today's budget can't cover a run, the job fails ("not approved, re-run tomorrow")
  rather than skipping silently.
- No baseline yet → the gate step is skipped with a visible notice, never faked.

## Alternatives
- Answer tests on every change: ~40 writer calls per run would exhaust the daily budget after
  one push.
- Nightly answer tests only: a bad prompt could merge before anyone sees it.

## Consequences
- A search-only change triggers both workflows (search affects answers) — intended.
- GitHub keeps only one *pending* run per concurrency group; a third queued Groq run cancels
  the second pending one. Re-run it.
