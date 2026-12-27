# 0013 — Fake and recorded model clients

**Status:** accepted, 2026-12-26

## Context
No Groq key yet, and CI, load tests and rollback demos must not depend on (or spend) the
free tier. The brief: fake results are never quality results; load tests and rollback demos
use recorded replies and say so.

## Decision
- `FakeLLMClient` (`source: "fake"`): deterministic. The writer fake picks sections whose
  words overlap the question (>= 34% of the question's content words), quotes the best
  sentence with a `[n]` marker, or answers `INSUFFICIENT`. The checker fake marks a statement
  supported when >= 50% of its words are in the cited text. It parses our own prompt format.
- `RecordedLLMClient` (`source: "recorded"`): replays replies from a JSONL file keyed by the
  request's cache key; a missing reply is an error, never a silent fallback.
  `LLM_RECORD=true` wraps any client and appends each reply (no prompts are stored).
- `get_llm_client(settings)`: `LLM_MODE=auto` -> Groq if `GROQ_API_KEY` is set, else fake;
  `fake` / `recorded` / `groq` force one.
- Every API response and eval result carries `llm: groq|fake|recorded`. Eval reports from
  fake/recorded runs start with a bold "NOT quality results" line, and a resumable eval run
  refuses to mix results from different clients.

## Alternatives
- Mocking HTTP only: exercises the Groq client but gives no useful end-to-end behaviour.
- A tiny local LLM on CPU: memory and time cost, and still not the real models.

## Consequences
- The whole pipeline (graph, API, eval, gate mechanics) runs in CI with no key and no network.
- Fake numbers look like metrics; the labels are the safeguard and are tested.
