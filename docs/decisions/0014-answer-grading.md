# 0014 — Deterministic answer grading

**Status:** accepted, 2026-12-26

## Context
The quality gate needs numbers that are cheap, repeatable and comparable between releases.
An LLM judge would spend the same scarce daily budget and add its own noise.

## Decision
Each question has 1-3 `answer_facts` and, for version-difference questions,
`wrong_version_facts`. Text is lower-cased and split into tokens `[a-z0-9]+`
(so `--replicas=3` -> `replicas`, `3`). A fact is **stated** when either
1. its tokens appear in order in the answer, where a placeholder like `<name>` matches
   1-3 tokens; or
2. at least 80% of its content words (stop words and placeholders removed) appear anywhere.

Metrics (per run, over finished questions):
- `answer_correct_rate`: answerable questions answered with **all** facts stated.
- `fact_recall`: mean share of facts stated per answerable question (refused = 0); smoother
  than the all-or-nothing rate, useful when facts are full sentences.
- `citation_valid_rate`: answered questions whose citations all match the requested version
  and passed the check (a guard: should be 1.0 by construction).
- `expected_section_cited_rate`: answered answerable questions citing an expected section.
- `wrong_version_rate`: answered questions that state a wrong-version fact or cite another
  version.
- `refusal_correct_rate` (unanswerable refused), `false_refusal_rate` (answerable refused).
- `p50/p95_latency_ms` (nearest rank), `tokens_per_question`, `calls`, `widened_rate`.
`budget_exhausted` and `error` questions are not "finished": they are retried on resume.

## Limits (say these in interviews)
- Paraphrase misses: "five" vs `5`, "turned on" vs "enabled" -> false "incorrect".
- Rule 2 ignores order and negation: "is not enabled by default" contains every word of
  "enabled by default" -> false "correct". Facts should be written to avoid this.
- Short facts (one token) are easy to hit by chance.
- So the rates are a **regression signal** between versions graded the same way, not an
  absolute accuracy claim. Spot-check answers by hand before quoting numbers.

## Alternatives
- LLM-as-judge: better on paraphrase; costs budget, varies run to run.
- Embedding similarity: no clear threshold; hides wrong numbers and flags.
