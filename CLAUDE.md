# gatekube

Version-aware RAG over the Kubernetes docs (v1.38 main, v1.37, v1.36) with citations,
refusals and a release quality gate. Full brief: `docs/brief.md`. Current plan: `docs/plans/`.

## Rules (from the brief — always apply)

- **Zero cost.** Tell the user before anything needs a sign-up.
- **Secrets:** never in code, logs, git or chat. `.env` is git-ignored; `.env.example` lists names only.
  Never ask the user to paste `GROQ_API_KEY`; never print it (not even partially).
- **Never invent a result.** If it was not measured, say "not measured". Results from the
  fake model client are never reported as quality results.
- **Check current official docs** for library versions and free-tier limits; don't rely on memory.
- **TDD** where there is behaviour to test. Small, clear commits.
- **Test questions** are drafted in batches of 10 for the user to check against the docs.
- **Ask first** before creating a GitHub repo, pushing, deploying or deleting anything.
- **Explain:** after each step, say in simple words what was built, why, and one likely
  interview question. Each main decision gets its own page in `docs/decisions/` (NNNN-title.md).
- **Stop at the end of each phase**, show evidence, wait for the user's yes.
- **Groq free tier only.** Model names live in settings. Budget per model per day: demo 40, tests 60.
  Each call ~2,000 tokens total. Queue calls, obey `retry-after`, cache replies.
- **AWS (phase 5 only):** budget alert first (ignore credits), 2× m7i-flex.large, no NAT gateway,
  no autoscaling, ≤4 h sessions auto-destroyed, nightly leftover check, total < $30. Never upgrade the plan.

## Layout

- `src/gatekube/` — application package
- `tests/` — unit tests (no network, no DB); `tests/integration/` — need Postgres (`-m integration`)
- `eval/` — test questions and evaluation runners; results go to `eval/results/`
- `config/sources.yaml` — pinned kubernetes/website commits per version
- `docs/decisions/` — one page per decision; `docs/plans/` — phase plans

## Commands

(Available once phase 1, task 1 is done.)

```bash
sudo dockerd >/dev/null 2>&1 &          # cloud container only: start Docker daemon
docker compose up -d db                 # Postgres 17 + pgvector
uv sync                                 # install deps
uv run pytest                           # unit tests
uv run pytest -m integration            # tests needing Postgres
uv run ruff check . && uv run ruff format --check .
uv run gatekube fetch                   # download pinned docs into data/
uv run gatekube index                   # chunk, fingerprint, embed, store
uv run gatekube eval-retrieval          # 4-way retrieval comparison -> eval/results/
uv run python bench/run_bench.py        # memory + latency in a 512 MB container
uv sync --extra models --extra tracing  # + optional Langfuse tracing (LANGFUSE_* env)
uv run gatekube eval-answers --split dev --limit 20   # answer eval (resumable; --run NAME)
uv run python eval/answer_eval.py --ids q001,q002     # same, as a script
LLM_MODE=fake uv run uvicorn gatekube.api:app         # POST /ask without a key

uv run gatekube bench                   # memory + latency in a 512 MB container

# Phase 4: Kafka page updates
docker compose up -d kafka              # apache/kafka KRaft single node on localhost:9092
uv run pytest -m integration            # includes tests/integration/test_kafka.py (skips w/o broker)
uv run gatekube poll [--version v1.38] [--since-commit SHA] [--to-commit SHA] [--dry-run]
uv run gatekube consume [--idle-exit N] # apply updates; 3 attempts then gatekube.page-updates.dlq
uv run gatekube replay-dlq | dlq-list | send-update | publish-raw | db-digest

# Phase 4: Kubernetes (Helm + kind)
helm lint --strict deploy/helm/gatekube -f deploy/helm/gatekube/values-kind.yaml
docker build -t gatekube-api:ci . && scripts/kind-e2e.sh   # kind e2e incl. canary rollback
```

LLM client: `LLM_MODE=auto` (Groq if `GROQ_API_KEY` set, else fake) | `fake` | `recorded`
(replays `LLM_RECORD_PATH`) | `groq`. `LLM_RECORD=true` appends replies to `LLM_RECORD_PATH`.
Fake/recorded results are never quality results; eval reports say so in bold.


### Quality gate and site (phase 3)

```bash
uv run gatekube gate --candidate X.json --baseline eval/baselines/live-answer.json  # 0 pass, 1 block, 2 invalid
uv run gatekube gate-questions --sep ,  # the 20 fixed dev ids the answer gate runs
uv run gatekube full-run plan|record|status|merge ...   # 80-question run over days (full-eval.yml)
uv run gatekube budget remaining|charge ...             # daily Groq test-call ledger
scripts/promote_baseline.sh <result.json>   # real results from main only -> eval/baselines/
scripts/prove_gate_blocks.sh                # worse prompt must be BLOCKED (real proof needs Groq)
cd web && npm ci && npm run lint && npm test && npm run build   # Next.js site
```
Workflows: `ci.yml` (every change), `answer-gate.yml` (prompt/model/search changes),
`full-eval.yml` (daily), `prove-gate-blocks.yml` (manual). Deploy steps: `docs/deploy.md`.
Validate workflows with actionlint before committing.
