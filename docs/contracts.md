# Shared contracts

Interfaces that several parts of the system depend on. Change them only together with every
user listed.

## 1. Test questions — `eval/questions/*.yaml`

All files in `eval/questions/` are loaded and merged, sorted by `id`.

```yaml
- id: q001                 # q001..q100, unique
  split: dev               # dev (80) | holdout (20, never used for tuning; final check only)
  kind: ordinary           # ordinary | version_diff | unanswerable
  version: v1.37           # the version the user picked
  question: "How do I ...?"   # phrased like a real user, not a copied heading
  expected:                # sections that answer it in THAT version; [] for unanswerable
    - {page_path: tasks/run-application/scale-stateful-set.md, anchor: scaling-statefulsets}
  answer_facts:            # 1-3 short facts a correct answer must state (for grading)
    - "kubectl scale statefulsets <name> --replicas=<n>"
  wrong_version_facts: []  # version_diff only: facts true in another version but NOT this one
  evidence: |              # verbatim lines from the expected section(s), for human checking
    ...
  check: self-checked      # self-checked | user-checked
```

Phase 1 retrieval eval uses `q001`–`q050` (all `split: dev`, answerable).
Phase 2 adds `q051`–`q100`. Totals: 60 ordinary, 20 version_diff, 20 unanswerable;
20 `holdout` = 12 ordinary + 4 version_diff + 4 unanswerable, all from q051–q100.

## 2. Search — `gatekube.search.retrieve.search`

```python
search(store, embedder, reranker, query: str, version: str, mode: str, settings,
       top_n: int | None = None) -> list[Hit]
# modes: "keyword" | "vector" | "hybrid" | "hybrid_rerank"; raises UnknownVersion
```
`Hit.section` is `gatekube.types.Section` (version, page_path, page_title, heading_path,
anchor, part, text, url). `Section.ref == (page_path, anchor)`.

## 3. HTTP API (`gatekube.api:create_app`)

- `GET /healthz` → `{"status":"ok"}`
- `GET /search?q=&version=&mode=hybrid_rerank` → `{version, mode, hits:[hit], took_ms}`
- `POST /ask {"question": str, "version": str}` → (phase 2; 422 on unknown version or a
  blank / >500-char question)
  ```json
  {"status": "answered|refused|budget_exhausted|error",
   "version": "v1.37",
   "answer": "text with [1] style citation markers, or null",
   "citations": [{"n": 1, "url": "...", "page_path": "...", "anchor": "...",
                  "heading_path": ["..."], "version": "v1.37"}],   // version: added phase 2
   "closest_sections": [hit],            // always present; shown on refusal/budget
   "attempts": 1,                        // 1 or 2 (widened search)
   "check": {"passed": true, "problems": []},
   "usage": {"calls": 2, "prompt_tokens": 0, "completion_tokens": 0, "cached": false},
   "models": {"writer": "...", "checker": "..."},
   "llm": "groq|fake|recorded",          // fake/recorded results are never quality results
   "took_ms": 0}
  ```
- `GET /metrics` → Prometheus text (phase 4/5)

## 4. Eval result files — `eval/results/*.json`

Every result file has:
```json
{"kind": "retrieval|answer|bench|index", "measured_at": "ISO-8601 UTC",
 "git_sha": "...", "llm": "groq|fake|recorded|none", "corpus": {"v1.38": "<commit>", ...},
 "metrics": {...}, "notes": "..."}
```
Retrieval metrics: `{"<mode>": {"hit_at_5": float, "mrr_at_5": float, "n": int,
"by_version": {...}, "version_diff": {...}}}`.
Answer metrics (phase 2/3): `answer_correct_rate`, `citation_valid_rate`,
`wrong_version_rate`, `refusal_correct_rate` (on unanswerable), `false_refusal_rate`
(on answerable), `p50_latency_ms`, `p95_latency_ms`, `tokens_per_question`.

The quality gate (phase 3) compares a candidate result to the live baseline
`eval/baselines/live.json` (same schema) and blocks on regressions; thresholds live in
`config/gate.yaml`. Results with `llm: fake` can run the gate mechanics in tests, but are
labelled and never published as quality numbers.

## 5. Settings / environment

All names in `gatekube.settings.Settings` (env vars are the upper-case field names).
`GROQ_API_KEY` is a `SecretStr`, absent → fake client. Never log or print it.
