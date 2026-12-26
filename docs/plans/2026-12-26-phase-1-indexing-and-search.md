# Phase 1 — Indexing, Search and Retrieval Evaluation — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Index the v1.38/v1.37/v1.36 Kubernetes concepts, tasks and setup docs into Postgres, search them four ways (keyword, meaning, merged, merged + reranking), and measure on 50 checked questions how often the correct section lands in the top 5 — plus memory and speed in a 512 MB container.

**Architecture:** A Python package `gatekube` with a CLI. `fetch` takes the three doc trees at pinned commits; `index` splits each page by heading into sections, fingerprints each section (SHA-256), stores each distinct text once in `sections` and points to it from per-version rows in `section_refs`, and embeds only fingerprints not seen before. `search` runs Postgres full-text search and pgvector similarity, both filtered by version, merges them with Reciprocal Rank Fusion, and reranks the merged list with a small cross-encoder on CPU. A thin FastAPI app exposes `/search` so the 512 MB benchmark measures the real service.

**Tech Stack:** Python 3.13, uv, FastAPI, psycopg 3, pgvector (Python 0.5.x, Postgres image `pgvector/pgvector:pg17`), fastembed (ONNX, CPU), markdown-it-py, pydantic-settings, typer, pytest, ruff, Docker Compose. Versions checked on PyPI on 26 Dec 2026: fastapi 0.168.5, psycopg 3.3.11, pgvector 0.5.1, fastembed 0.10.0, markdown-it-py 4.4.0, pytest 9.2.0, ruff 0.17.8, uv 0.14.0. Pin with `>=` on these in `pyproject.toml`; `uv.lock` pins exactly.

**Spec:** `docs/brief.md` (phase 1 + "HOW IT WORKS: Data, Indexing, Search").

## Global Constraints

- Sources: `content/en/docs/{concepts,tasks,setup}/**/*.md` from github.com/kubernetes/website. English only.
- Versions and branches: `v1.38` = `main`, `v1.37` = `release-1.37`, `v1.36` = `release-1.36`, each at a pinned commit in `config/sources.yaml`. Commits seen on 26 Dec 2026: main `0efa660f0f281d34ef268eb54c2d8bd5d333a4dd`, release-1.37 `d443828423edf828d2ce50f05c2d394357c99bf9`, release-1.36 `48085192be509fff40d1372c2e228e221af55448` (verified: each branch's `hugo.toml` says `version = "v1.38" / "v1.37" / "v1.36"`).
- Every search is filtered by exactly one version. Unknown version → error, never results from another version.
- Final result count: 5 sections.
- Search models run on CPU. Defaults (settings, not code): embedder `BAAI/bge-small-en-v1.5` (384 dims), reranker `Xenova/ms-marco-MiniLM-L-6-v2`. Must be confirmed available in fastembed 0.10 in Task 5; if not, pick the nearest small model and record it in a decision page.
- No Groq calls and no Groq key in phase 1.
- Benchmark container memory limit: `--memory 512m` (Render free plan size per brief).
- Metric: hit@5 = share of questions where at least one expected section is in the top 5. Secondary: MRR@5. Report per mode and per version.
- Never invent a number: every figure in a report is produced by a committed script from a committed or reproducible input, and says when and how it was measured.
- Each main decision → `docs/decisions/NNNN-<slug>.md` (Context / Decision / Alternatives / Consequences, ≤1 page).

## Review Focus

1. **Lines starting with `#` inside code blocks** (shell comments, YAML) must not start a new section. → test in Task 3.
2. **Hugo shortcodes and front matter** (`{{< glossary_tooltip text="Pod" term_id="pod" >}}`, `{{< note >}}…{{< /note >}}`, `{{% heading "prerequisites" %}}`) must not leak raw into section text; the visible text must survive. → test in Task 3.
3. **Awkward user queries** — empty, only punctuation, quotes, `-o jsonpath='{.items[*]}'`, `&|!:` — must return 0+ results without a 500. → test in Task 6 (use `websearch_to_tsquery`, never `to_tsquery` on raw input).
4. **Sections removed or changed between index runs** must disappear from that version's results; text still used by another version must stay. → test in Task 4.
5. **Duplicate headings on one page** ("Example" twice) must get distinct anchors the way Hugo does (`example`, `example-1`) so citations link correctly. → test in Task 3.

---

## File Structure

```
pyproject.toml, uv.lock, docker-compose.yml, Dockerfile
config/sources.yaml                 pinned commits per version
src/gatekube/
  settings.py                       pydantic-settings; all tunables + model names
  cli.py                            typer app: fetch, index, eval-retrieval, bench
  ingest/sources.py                 load sources.yaml, scope filter, fetch at commit
  ingest/chunk.py                   markdown -> Section list (heading split, cleanup, anchors)
  ingest/fingerprint.py             normalize + sha256
  db/schema.sql                     tables + indexes
  db/store.py                       connect, migrate, upsert sections/refs, prune
  models/encoders.py                Embedder / Reranker protocols + fastembed impls
  search/retrieve.py                keyword(), vector(), rrf(), rerank(), search()
  api.py                            FastAPI: /healthz, /search
eval/questions.yaml                 50 questions (5 batches of 10, user-checked)
eval/retrieval.py                   4-mode comparison -> eval/results/
bench/run_bench.py                  512 MB container memory + latency
tests/...                           mirrors src; tests/integration needs Postgres
docs/decisions/0001..00NN-*.md
```

Shared types (defined in Task 3, used everywhere):

```python
@dataclass(frozen=True)
class Section:
    version: str            # "v1.38"
    page_path: str          # "concepts/workloads/pods/_index.md" (relative to content/en/docs)
    page_title: str
    heading_path: tuple[str, ...]   # ("Pods", "Using Pods")
    anchor: str             # "using-pods" ("" for page intro)
    part: int               # 0.. when a long section is windowed
    text: str               # what is embedded and searched: "Title > H2 > H3\n\nbody"
    url: str                # versioned public URL incl. #anchor

@dataclass(frozen=True)
class Hit:
    section: Section
    score: float
    source: str             # "keyword" | "vector" | "hybrid" | "rerank"
```

---

### Task 1: Repository scaffold, settings, local Postgres

**Files:** Create `pyproject.toml`, `docker-compose.yml`, `src/gatekube/__init__.py`, `src/gatekube/settings.py`, `src/gatekube/cli.py`, `tests/test_settings.py`, `docs/decisions/0001-postgres-pgvector-for-both-searches.md`.

**Interfaces:** Produces `Settings` (fields: `database_url: str`, `groq_api_key: SecretStr | None`, `embed_model: str`, `rerank_model: str`, `embed_dim: int = 384`, `keyword_k: int = 20`, `vector_k: int = 20`, `rrf_k: int = 60`, `rerank_candidates: int = 20`, `top_n: int = 5`, `versions: tuple[str,...] = ("v1.38","v1.37","v1.36")`) and `get_settings() -> Settings`.

- [ ] **Step 1: Failing tests** — `test_defaults_match_brief` (top_n == 5, versions == ("v1.38","v1.37","v1.36")); `test_groq_key_never_in_repr` (set env `GROQ_API_KEY=sk-test-123`; `"sk-test-123" not in repr(get_settings())` and not in `str(...)`); `test_missing_groq_key_is_none`.
- [ ] **Step 2:** `uv run pytest tests/test_settings.py` → FAIL (import error).
- [ ] **Step 3:** Implement with pydantic-settings reading `.env`; key is `SecretStr`. `pyproject.toml`: src layout, `[project.scripts] gatekube = "gatekube.cli:app"`, pytest marker `integration`, ruff config. `docker-compose.yml`: service `db` image `pgvector/pgvector:pg17`, user/db/password `gatekube`, port 5432, healthcheck `pg_isready`.
- [ ] **Step 4:** `uv run pytest` → PASS; `uv run ruff check .` clean; `docker compose up -d db` healthy.
- [ ] **Step 5:** Decision 0001 (why one Postgres for keyword + vector instead of Elasticsearch/Qdrant: one system to run, Neon free tier has pgvector, version filter is a plain WHERE). Commit `chore: scaffold package, settings and local Postgres`.

### Task 2: Pinned sources and fetch

**Files:** Create `config/sources.yaml`, `src/gatekube/ingest/sources.py`, `tests/ingest/test_sources.py`, `docs/decisions/0002-pinned-commits.md`.

**Interfaces:** Produces `load_sources(path) -> dict[str, Source]` (`Source(version, branch, commit)`), `in_scope(repo_path: str) -> bool`, `fetch(source: Source, dest: Path) -> list[Path]` (returns in-scope markdown files under `dest/<version>/`), CLI `gatekube fetch`.

- [ ] **Step 1: Failing tests** — `in_scope`: True for `content/en/docs/concepts/x.md`, `content/en/docs/tasks/a/_index.md`, `content/en/docs/setup/b.md`; False for `content/zh-cn/docs/concepts/x.md`, `content/en/docs/reference/x.md`, `content/en/docs/concepts/img.svg`, `content/en/blog/x.md`. `load_sources` rejects a commit that is not 40 hex chars and a duplicate version.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement. Fetch = `git init` + `git fetch --depth 1 --filter=blob:none origin <commit>` + sparse-checkout of `content/en/docs/{concepts,tasks,setup}` (no GitHub API, no token). Write `dest/<version>/COMMIT` and skip refetch if it matches.
- [ ] **Step 4:** Unit tests PASS. Run `uv run gatekube fetch`; record file counts per version in the commit message (measured, not guessed).
- [ ] **Step 5:** Decision 0002 (pinned commits make every result reproducible; bumping a pin is a reviewed change). Commit `feat: fetch pinned docs for three versions`.

### Task 3: Split pages into sections

**Files:** Create `src/gatekube/ingest/chunk.py`, `src/gatekube/types.py` (Section, Hit), `tests/ingest/test_chunk.py`, `tests/ingest/fixtures/*.md` (small hand-written pages), `docs/decisions/0003-split-by-heading.md`.

**Interfaces:** Produces `chunk_page(text: str, version: str, page_path: str, max_words: int = 350) -> list[Section]`, `page_url(version: str, page_path: str, anchor: str) -> str`.

- [ ] **Step 1: Failing tests** (fixtures, no network):
  - `test_splits_on_h2_and_h3` — page with H2 "A", H3 "B", H2 "C" → anchors `["", "a", "b", "c"]`, heading_path of B is `(title, "A", "B")`. Intro with no text is dropped.
  - `test_hash_lines_in_code_fence_do_not_split` *(Review Focus 1)* — ```` ```shell\n# create a pod\nkubectl apply ...``` ```` inside section A stays in A; no section titled "create a pod".
  - `test_shortcodes_cleaned` *(Review Focus 2)* — `{{< glossary_tooltip text="Pod" term_id="pod" >}}` → `Pod`; `{{< note >}}Be careful{{< /note >}}` → `Note: Be careful`; `{{% heading "prerequisites" %}}` → heading "Before you begin"; no `{{` remains in any text; front matter removed, `title:` used as page_title.
  - `test_duplicate_headings_get_hugo_anchors` *(Review Focus 5)* — two "Example" H2s → `example`, `example-1`; explicit `## Foo {#bar}` → `bar`.
  - `test_long_section_windowed` — 900-word section → parts 0,1,2, each ≤ 350 words, split on paragraph boundaries, same anchor.
  - `test_text_has_heading_prefix` — `text` starts with `"<title> > A > B\n\n"`.
  - `test_urls_per_version` — `page_url("v1.38","concepts/workloads/pods/_index.md","using-pods") == "https://kubernetes.io/docs/concepts/workloads/pods/#using-pods"`; v1.37 uses `https://v1-37.docs.kubernetes.io/docs/...`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement with markdown-it-py tokens (headings come from tokens, so fences are safe). Shortcode cleanup by regex before parsing. Anchor = Hugo-style slug (lowercase, drop punctuation, spaces → `-`), dedup with `-1`, `-2`.
- [ ] **Step 4:** Tests PASS. Run over all fetched pages; every page parses without exception; print counts of sections per version and 3 random sections for a manual look.
- [ ] **Step 5:** Decision 0003 (heading sections = the unit a citation points to; windowing because the embedder reads ≤512 tokens). Commit `feat: split docs pages into heading sections`.

### Task 4: Fingerprints, schema, and incremental storage

**Files:** Create `src/gatekube/ingest/fingerprint.py`, `src/gatekube/db/schema.sql`, `src/gatekube/db/store.py`, `tests/ingest/test_fingerprint.py`, `tests/integration/test_store.py`, `docs/decisions/0004-content-addressed-sections.md`.

**Interfaces:**
- `fingerprint(text: str) -> str` — sha256 hex of text with whitespace runs collapsed and ends stripped.
- Schema: `sections(hash text PK, text text, embedding vector(384) NULL, tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED)`; `section_refs(version, page_path, anchor, part, page_title, heading_path text[], url, hash REFERENCES sections, PK(version,page_path,anchor,part))`; HNSW index on `embedding vector_cosine_ops`; GIN on `tsv`; btree on `section_refs(version, hash)`.
- `Store(conninfo)`: `migrate()`, `sync_version(version: str, sections: list[Section]) -> SyncStats` where `SyncStats(new_texts, reused_texts, refs_added, refs_removed)`, `hashes_missing_embeddings() -> list[tuple[str,str]]`, `set_embeddings(rows: list[tuple[str, list[float]]])`, `prune_orphans() -> int`.

- [ ] **Step 1: Failing tests** — unit: `fingerprint("a  b\n") == fingerprint("a b")`, differs for `"a b."`. Integration (`-m integration`, uses compose DB, fresh schema per test):
  - `test_shared_text_stored_once` — same section in v1.37 and v1.36 → 1 row in `sections`, 2 in `section_refs`.
  - `test_second_sync_is_noop` — sync same input twice → second `SyncStats(new_texts=0, refs_added=0, refs_removed=0)`.
  - `test_changed_and_removed_sections` *(Review Focus 4)* — v1.38 drops section X and edits Y → X's ref gone for v1.38, still present for v1.37; `prune_orphans()` removes only texts with no refs.
  - `test_only_new_hashes_need_embedding` — after sync + `set_embeddings`, a sync adding 1 new text → `hashes_missing_embeddings()` has length 1.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement; `sync_version` runs in one transaction.
- [ ] **Step 4:** `uv run pytest -m integration` PASS.
- [ ] **Step 5:** Decision 0004 (content addressing gives "skip unchanged" and "store shared text once" from one mechanism; also the basis for idempotent Kafka updates in phase 4). Commit `feat: content-addressed section storage`.

### Task 5: CPU embedder and reranker; full index build

**Files:** Create `src/gatekube/models/encoders.py`, `tests/models/test_encoders.py`, `tests/fakes.py`, CLI `index`, `docs/decisions/0005-small-cpu-models.md`.

**Interfaces:** `class Embedder(Protocol): dim: int; def embed_docs(texts: list[str]) -> list[list[float]]; def embed_query(text: str) -> list[float]`. `class Reranker(Protocol): def score(query: str, texts: list[str]) -> list[float]`. `FastEmbedEmbedder(model_name)`, `FastEmbedReranker(model_name)`. `tests/fakes.py`: `FakeEmbedder` (deterministic hashed bag-of-words, dim 384), `FakeReranker` (word overlap) — used by all non-model tests.

- [ ] **Step 0: Network prerequisite** — Hugging Face model download must be allowed in this environment (currently blocked). Confirm both default models load in fastembed 0.10; if one is not supported, choose the closest small supported model, note why in decision 0005.
- [ ] **Step 1: Failing tests** (marked `models`, skipped if models can't download): `embed_query` returns 384 floats with L2 norm ≈ 1; "How do I scale a Deployment?" is closer to a scaling sentence than to a Secret sentence; reranker ranks the relevant text first of 3.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement (bge query prefix handled by fastembed's `query_embed`). **Step 4:** PASS.
- [ ] **Step 5:** `uv run gatekube index` builds all three versions; prints and saves `eval/results/index-<date>.json` with sections per version, distinct texts, reuse ratio, embed time. Run it a second time and record that it embeds 0 texts (evidence for "skip unchanged").
- [ ] **Step 6:** Decision 0005; commit `feat: CPU embedder/reranker and full index build`.

### Task 6: Four search modes

**Files:** Create `src/gatekube/search/retrieve.py`, `tests/search/test_rrf.py`, `tests/integration/test_search.py`, `docs/decisions/0006-rrf-then-rerank.md`.

**Interfaces:** `keyword(conn, query, version, k) -> list[Hit]`, `vector(conn, embedder, query, version, k) -> list[Hit]`, `rrf(lists: list[list[Hit]], k: int = 60) -> list[Hit]`, `rerank(reranker, query, hits, n) -> list[Hit]`, `search(conn, embedder, reranker, query, version, mode: Literal["keyword","vector","hybrid","hybrid_rerank"], settings) -> list[Hit]` (always ≤ `top_n`). Raises `UnknownVersion` for a version not in settings.

- [ ] **Step 1: Failing tests** — unit: `rrf` of `[a,b]` and `[b,c]` puts `b` first; ties are stable; identical section from both lists appears once. Integration (fake models, small seeded corpus in two versions):
  - `test_version_filter_never_leaks` — a section that exists only in v1.36 is never returned for v1.38 in any mode.
  - `test_unknown_version_raises` — `"v1.99"` → `UnknownVersion`.
  - `test_awkward_queries_do_not_crash` *(Review Focus 3)* — each of `""`, `"!!!"`, `"kubectl get pods -o jsonpath='{.items[*]}'"`, `"a & b | !c:"`, `'"unclosed'` returns a list (possibly empty) in every mode.
  - `test_returns_at_most_five`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement: keyword uses `websearch_to_tsquery('english', %s)` + `ts_rank_cd`; vector uses `<=>` with `ORDER BY ... LIMIT k` joined on version; hybrid = rrf(keyword 20, vector 20)[:5]; hybrid_rerank = rerank(rrf(...)[:20])[:5]. **Step 4:** PASS.
- [ ] **Step 5:** Decision 0006 (RRF needs no score calibration between FTS and cosine; reranking only 20 keeps CPU cost bounded). Commit `feat: keyword, vector, hybrid and reranked search`.

### Task 7: Search API

**Files:** Create `src/gatekube/api.py`, `tests/test_api.py`, `Dockerfile`.

**Interfaces:** `GET /healthz -> {"status":"ok"}`; `GET /search?q=&version=&mode=hybrid_rerank -> {"version","mode","hits":[{"url","heading_path","anchor","text","score"}],"took_ms"}`. Models loaded once at startup (lifespan).

- [ ] **Step 1: Failing tests** (TestClient, dependency-overridden with fakes): unknown version → 422 listing valid versions; missing `q` → 422; valid → ≤5 hits each with `url` containing `#` or page URL.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. Dockerfile: `python:3.13-slim`, uv install, models downloaded at build time into the image (no download at start), non-root user. **Step 4:** PASS; `docker build` succeeds; image size recorded.
- [ ] **Step 5:** Commit `feat: search API and container image`.

### Task 8: 50 test questions (5 batches of 10, user-checked)

**Files:** Create `eval/questions.yaml`, `src/gatekube/eval/questions.py`, `tests/eval/test_questions.py`, `docs/decisions/0007-question-set-design.md`.

**Interfaces:** Each item: `{id: "q001", version: "v1.37", question: str, expected: [{page_path, anchor}], kind: "ordinary"|"version_specific", source_note: str, status: "draft"|"approved"}`. `load_questions(path) -> list[Question]`.

- [ ] **Step 1: Failing tests** — ids unique; version in settings; every `expected` resolves to a `section_refs` row for that version (integration); exactly 50 items; all `status: approved` before Task 9 counts results.
- [ ] **Step 2:** Mix target across the 50: about 17 per version; spread over concepts/tasks/setup; ~10 whose answer differs by version (feature graduated/removed between 1.36 and 1.38) — found by diffing sections whose hash changed across versions; phrasing like a real user, not copied headings.
- [ ] **Step 3–7: Batch k (k = 1..5)** — draft 10 questions from the actual section text; show the user each question with its expected section URL and the quoted supporting lines; **STOP and wait** for the user's corrections; apply; mark `approved`; commit `eval: questions batch k (approved)`.
- [ ] **Step 8:** Decision 0007. Validator test PASS.

### Task 9: Retrieval comparison

**Files:** Create `eval/retrieval.py`, `tests/eval/test_metrics.py`, outputs `eval/results/retrieval-<date>.{json,md}`.

**Interfaces:** `hit_at_k(ranked: list[Section], expected: list[Ref], k=5) -> bool`, `mrr_at_k(...) -> float`, CLI `gatekube eval-retrieval` (refuses to run if any question is not `approved`).

- [ ] **Step 1: Failing tests** — hit@5 true when expected is rank 5, false at rank 6; MRR 1/3 for rank 3; any of several expected sections counts; match is on (page_path, anchor) ignoring `part`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. Report: table of hit@5 and MRR@5 for the 4 modes, overall + per version + version-specific subset; list of misses per mode with the top-5 returned; corpus commit pins, model names, date, machine. **Step 4:** PASS.
- [ ] **Step 5:** Run on the real index; commit results as produced. Commit `eval: four-way retrieval comparison`.

### Task 10: Memory and speed in a 512 MB container

**Files:** Create `bench/run_bench.py`, outputs `eval/results/bench-<date>.{json,md}`, `docs/decisions/0008-benchmark-method.md`.

- [ ] **Step 1:** Run the API image with `docker run --memory 512m --memory-swap 512m` against the compose Postgres.
- [ ] **Step 2:** Measure and record: cold start to first 200 on `/healthz`; idle memory; peak memory (`memory.peak` from the container cgroup, falling back to `docker stats` sampling, method stated); latency p50/p95 per mode over the 50 questions × 3 runs, sequential, after 5 warm-up calls; OOM kills (must be 0). Report CPU count of the host and that it is a cloud dev container, not the Render free instance.
- [ ] **Step 3:** If peak > 512 MB or OOM: stop and bring options to the user (smaller reranker, fewer candidates, int8 model) — do not quietly change the method.
- [ ] **Step 4:** Decision 0008; commit `bench: memory and latency in 512 MB`.

### Task 11: Phase 1 evidence and stop

- [ ] Write `docs/phase-1-report.md`: what was built, the retrieval table and bench table copied from the result files (with links), what was not measured, known weaknesses, next phase.
- [ ] Full test run: `uv run pytest && uv run pytest -m integration` — paste summary lines.
- [ ] Plain-words summary + one interview question per task.
- [ ] **STOP. Ask the user to approve phase 1.** Ask before any push.
