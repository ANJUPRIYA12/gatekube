# 0015 — Prompts are files; each call is fitted to ~2,000 tokens

**Status:** accepted, 2026-12-26

## Context
Prompt changes must be easy to try and must trigger the answer-quality gate (phase 3); the
free tier allows 8,000 tokens a minute, so a call of ~2,000 tokens allows ~4 calls a minute.

## Decision
- `prompts/writer.md` and `prompts/checker.md` are the system prompts; their paths are
  settings (`WRITER_PROMPT_PATH`, `CHECKER_PROMPT_PATH`) so an experiment (or a deliberately
  worse prompt) is a config change. Eval results record each prompt's sha256.
- The user message is built in code: version, question, numbered sections `[n] (version) url`.
- Budget = target (2,000) - completion cap - system prompt - fixed text; section texts share
  the rest by water-filling (short texts kept whole, long ones cut with "…"). Tokens are
  estimated as characters / 3.5 (no offline tokenizer for these models).

## Consequences
- With 5 sections each gets ~180 tokens (~600 characters); with 8 (widened) ~110. Facts deep
  in long sections can be cut — a known cause of INSUFFICIENT/false refusals; measured by the
  eval, tunable via `llm_target_tokens_per_call` and `writer_max_tokens`.
