# 0010 — Answer flow as a LangGraph state machine, widen once, then refuse

**Status:** accepted, 2026-12-26

## Context
The brief asks for: write an answer where every statement cites a section, check it, and if
the check fails widen the search and try once more, then refuse with the closest sections.
This is a small loop with exits; it must be easy to read, test and trace.

## Decision
- `gatekube.answer.graph.Answerer` builds a LangGraph `StateGraph` (langgraph 1.3.6, checked on
  PyPI 2026-12-26): `retrieve -> write -> check -> done`, with conditional edges back to
  `retrieve` (attempt 2) or to `refuse`.
- Attempt 1: hybrid search + rerank, top 5 of 20 candidates. Attempt 2 ("widen"): top 8 of
  40 candidates (`widen_top_n`, `widen_candidates` in settings).
- The writer may answer `INSUFFICIENT`; that skips the checker and goes straight to widen /
  refuse. No search hits at all skips the model call entirely.
- Refuse = `status: refused`, `answer: null`, the closest sections of the last search.
- Our daily budget used up, or the provider still rate-limiting after waiting
  -> `status: budget_exhausted`, closest sections, no answer (the brief's fallback).
- Any other model error -> `status: error`, closest sections, no answer.
- Problems from every attempt are kept (tagged with `attempt`) for debugging and eval.

## Alternatives
- Plain Python `if/else`: fewer dependencies, but the brief names LangGraph and the graph
  gives a picture of the flow, per-node tracing and an easy place to add steps.
- Retrying more than once: each retry costs 2 of ~100 daily calls per model; one widen is
  the brief's rule.
- Retrying the writer without changing the search: same context usually gives the same
  answer at temperature 0, so widening is the change that can help.

## Consequences
- Worst case per question: 4 model calls (writer+checker twice). Best: 2. A refusal after
  two INSUFFICIENT replies costs 2 writer calls.
- The graph is compiled once per `Answerer`; tests drive it with a scripted fake client.
