# 0020 — Quality gate: what is compared and how much worse is allowed

**Status:** accepted, 2026-12-26

## Context
The brief: block a release if quality, wrong-version answers, refusals, speed or token use get
worse than the live version. Our samples are small (20 gate questions; one question = 0.05)
and LLM replies vary a little between runs, so "any change blocks" would block at random.

## Decision
- `gatekube gate --candidate X --baseline Y` compares two result files (contracts §4) with the
  rules in `config/gate.yaml`. Per metric: `allowed = max(abs, rel × baseline)`; a
  higher-is-better metric blocks if it drops by more than `allowed`, a lower-is-better one if it
  rises by more.
- Gated: retrieval `hit_at_5`, `mrr_at_5` for the production mode `hybrid_rerank` (0.02 = one
  question in 50); answers `answer_correct_rate` (0.10), `citation_valid_rate` (0.05),
  `wrong_version_rate` (**0**), `refusal_correct_rate` (**0**), `false_refusal_rate` (0.07 = one
  of 16 answerable), `p95_latency_ms` (+25% or +300 ms), `tokens_per_question` (+10%).
- Zero tolerance for the two failures the project exists to prevent: wrong-version answers
  and answering what the docs can't support. A false block costs a re-run; a false pass ships.
- Exit codes: 0 PASS, 1 BLOCK, 2 INVALID. INVALID when kinds, question sets (ids, else hash,
  else counts) or LLM sources differ. A `fake`/`recorded` run can never PASS against `groq`.
- A metric in the baseline but missing from the candidate blocks.

## Alternatives
- Statistical tests (e.g. McNemar on per-question outcomes): better, but needs per-question
  records from both runs and enough questions; 20 is too few for useful power.
- Relative tolerances everywhere: meaningless near 0 (wrong_version_rate 0.0 → any rise).

## Consequences
- Thresholds are reasoned, not tuned. Revisit after several real Groq runs of the same code
  show how much the metrics move by themselves.
- Latency is gated on p95 only (p50 is reported, not gated).
