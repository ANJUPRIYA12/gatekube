# 0012 — Rate limiting, daily budget and reply cache for the Groq free tier

**Status:** accepted, 2026-12-26

## Context
Free tier per model (from the brief, 26 Dec 2026): 10 requests/min, 100/day, 8,000
tokens/min, 200,000 tokens/day. The demo may use 40 calls/day per model and tests 60.
console.groq.com was **not reachable** from the build machine, so these values, the header
names and the request parameters below are from the brief and prior knowledge and are
**unverified**; they all live in settings or in one function so they are easy to correct.

## Decision
- **Order per call:** reply cache -> daily budget -> rate-limit queue -> HTTP.
- **Cache:** key = sha256(model, messages, max_tokens, temperature, reasoning_effort), in
  Postgres (`llm_cache`). A cache hit costs no budget and is flagged `cached`. The purpose
  (demo/tests) is not in the key, so tests and demo share replies.
- **Budget:** `llm_budget(day, model, purpose, used)`; one atomic
  `INSERT .. ON CONFLICT DO UPDATE .. WHERE used < limit RETURNING` so parallel workers can't
  overspend (tested with 4 threads). Day = UTC date. Spent *before* the call (a crash can't
  under-count); not refunded on failure (conservative). Exhausted -> `BudgetExhausted`, no call.
- **Queue:** per model, sliding 60 s window of requests and tokens (estimate = prompt chars/3.5
  + max_tokens, replaced by real usage after the reply). Also obeys what the reply headers
  say (`x-ratelimit-remaining-tokens`/`-reset-tokens`, `-remaining-requests`/`-reset-requests`)
  and `retry-after` on 429. It waits up to `llm_max_wait_s` (90 s), otherwise `RateLimited`.
- **HTTP:** 429 -> sleep `retry-after`, at most `llm_max_retries` (3); 5xx retried with
  backoff; 404 -> `LLMUnavailable`; other 4xx -> `LLMError`.
- **Per-call size:** target ~2,000 tokens. Writer: 700 completion tokens, the rest is prompt;
  section texts are trimmed by water-filling. gpt-oss models get `reasoning_effort: "low"` and
  `include_reasoning: false`; the backup (qwen) gets `reasoning_effort: "none"`.
  `max_completion_tokens` is sent (OpenAI-compatible name). Unverified against Groq docs.
- **Backup writer:** if the writer is rate-limited, unavailable or out of budget, the same
  request goes to `backup_writer_model` (its own budget).

## Alternatives
- Redis for budget/cache: another service to run for free; Postgres is already there.
- Token bucket from headers only: the first call of a process would have no data.
- Count tokens with a real tokenizer: no tokenizer for these models offline; the estimate
  over-counts slightly, which is the safe side.

## Consequences
- The key never leaves `GroqClient`'s per-request header; tests check it never appears in
  logs, reprs or exceptions.
- Without a DB connection the ledger is in memory (warned in logs) — only for scripts/tests.
