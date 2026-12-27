# gatekube: a Kubernetes-docs assistant that cites, refuses, and can't ship a worse release

*Draft write-up. The results section only links to measured result files; numbers are filled in
from `eval/results/` once they exist. Nothing here is from the fake model client.*

## The problem

Ask a general chatbot "how do I do X in Kubernetes" and you get a fluent answer that may be for
the wrong version, cite nothing, or be made up. For a platform team that is worse than no answer.
gatekube answers questions about the Kubernetes docs **for the exact version you pick** (v1.38,
v1.37, v1.36), **cites a docs section for every statement**, **refuses** when the docs don't
support an answer — and a release pipeline **blocks any change that makes answers worse**.
The interesting part is not the chat box; it is the engineering around it: versioned indexing,
retrieval measured before generation, a verification step, a quality gate, and cheap, safe
operations.

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    GH[(kubernetes/website<br/>pinned commits<br/>v1.38 / v1.37 / v1.36)]
  end
  subgraph Indexing
    P[Poller] -->|one message per changed page| K[(Kafka)]
    K --> C[Consumer<br/>idempotent, 3 tries]
    C -->|after 3 failures| DLQ[(failed-messages topic)]
    C --> S[Split by heading<br/>fingerprint sections<br/>skip unchanged]
    S --> E[CPU embedder<br/>bge-small]
  end
  GH --> P
  E --> PG[(Postgres + pgvector<br/>text stored once,<br/>refs per version)]
  subgraph Answering
    Q[User question + version] --> R[Keyword + vector search<br/>filtered by version]
    R --> F[RRF merge] --> RR[CPU reranker<br/>top 5]
    RR --> W[Writer LLM<br/>every statement cites]
    W --> V[Checker LLM<br/>citations exist, right version,<br/>support the statement]
    V -->|fail| WID[widen search, retry once] --> W
    V -->|fail twice| REF[Refuse + closest sections]
    V -->|pass| A[Answer with citations]
  end
  PG --> R
  subgraph Release
    CI[GitHub Actions<br/>search tests every change<br/>20 answer questions on prompt/model/search changes] --> G{Quality gate<br/>vs live baseline}
    G -->|worse| X[Blocked]
    G -->|ok| CAN[Argo Rollouts canary<br/>20 % + Prometheus analysis]
    CAN -->|metrics bad| RB[Automatic rollback]
    CAN -->|metrics ok| LIVE[100 %]
  end
```

Infrastructure: Docker images, a Helm chart, a temporary kind cluster in CI (phase 4), and
4-hour AWS EKS sessions created and destroyed by Terraform from GitHub Actions (phase 5).
Observability: OpenTelemetry, Prometheus, Grafana, Langfuse.

## Decisions (one page each)

| decision | page |
|---|---|
| Postgres + pgvector for both keyword and vector search | [0001](decisions/0001-postgres-pgvector-for-both-searches.md) |
| Pinned docs commits per version | [0002](decisions/0002-pinned-commits.md) |
| Split pages by heading | [0003](decisions/0003-split-by-heading.md) |
| Content-addressed sections (shared text stored once) | [0004](decisions/0004-content-addressed-sections.md) |
| Small CPU models for embedding and reranking | [0005](decisions/0005-small-cpu-models.md) |
| RRF merge, then rerank 20 | [0006](decisions/0006-rrf-then-rerank.md) |
| EKS sizing: 2 × m7i-flex.large, public subnets, no NAT | [0040](decisions/0040-eks-sizing-public-subnets-no-nat.md) |
| Infrastructure per session, always destroyed | [0041](decisions/0041-session-based-infra-auto-destroy.md) |
| Budget alert first, ignoring credits | [0042](decisions/0042-budget-alert-first-ignore-credits.md) |
| Canary with metric analysis | [0043](decisions/0043-canary-with-analysis.md) |
| GitHub OIDC + fenced IAM role | [0044](decisions/0044-github-oidc-least-privilege-ish-role.md) |
| k6 load tests, recorded AI replies for /ask | [0045](decisions/0045-load-test-tool-k6.md) |
| Hyderabad with Mumbai fallback | [0046](decisions/0046-region-hyderabad-with-mumbai-fallback.md) |

Decision pages for phases 2–4 (answer graph, checker, gate thresholds, Kafka design) are
linked here as they are written.

## How it is evaluated

- **Test set:** 100 hand-checked questions (`eval/questions/`): 60 ordinary, 20 where the answer
  differs between versions, 20 the docs can't answer. 20 are held out and used only for a final
  check. Each question lists the sections that answer it *in that version*.
- **Retrieval first:** hit@5 and MRR@5 of the expected section for four search modes (keyword,
  vector, merged, merged + rerank), per version and on the version-difference questions. This
  separates "the search missed it" from "the model fumbled it".
- **Answers:** correct-answer rate, valid-citation rate, wrong-version rate, correct-refusal rate
  (unanswerable), false-refusal rate (answerable), p50/p95 latency, tokens per question.
- **Gate:** a candidate's result file is compared with the live baseline; any regression beyond
  `config/gate.yaml` thresholds blocks the release. A deliberately worse prompt is used to prove
  the gate blocks.
- **Honesty rules:** results from the fake model client are never reported as quality; load
  tests and rollback demos use recorded AI replies and say so; anything not measured is
  written as "not measured".
- **Cost:** Groq free tier only (calls queued, `retry-after` obeyed, replies cached; daily
  budget split demo 40 / tests 60 per model). AWS: ≈ $1.34 per 4-hour session at list prices
  ([docs/aws.md](aws.md)), < $30 in total.

## Results

To be filled from `eval/results/`. Only measured files are linked; no number is written here by
hand.

| what | file | status |
|---|---|---|
| Index build (sections, reuse across versions, timings) | [`eval/results/index-2026-12-26-5220new.json`](../eval/results/index-2026-12-26-5220new.json) | measured |
| Retrieval comparison (4 modes) | `eval/results/retrieval-*.json` | to be filled from eval/results |
| Memory and latency in a 512 MB container | `eval/results/bench-*.json` | to be filled from eval/results |
| Answer quality (dev 80, holdout 20) | `eval/results/answer-*.json` | to be filled from eval/results (needs Groq key) |
| Quality gate blocks a worse prompt | CI run link | to be filled |
| /search load test | [`eval/results/load-2026-12-27-pre-fix.md`](../eval/results/load-2026-12-27-pre-fix.md) | **pre-fix only** — documents a memory and a concurrency bug; final run after the fix is to be filled from eval/results |
| /ask load test (recorded AI replies) | `eval/results/load-ask-*.md` | not measured |
| Canary: good promoted, bad rolled back (EKS) | `canary-evidence-<run>` artifact | not run (needs the user's AWS account) |
| AWS cost per session (from the bill) | `eval/results/aws-sessions.md` | not measured |

## What went wrong (so far)

- The first load test against the pre-fix image found that the merged + rerank mode was
  **OOM-killed in its 512 MB container at only 0.5 req/s**; one-at-a-time requests peaked at
  ~461 MiB, so overlapping rerank requests are the likely cause (not yet proven) and that the
  API returned **HTTP 500 on ~3 % of requests at 20 req/s** because one database connection was
  shared between threads. Single-request benchmarks had not shown either.
- The API process **exits at start-up if the database is unreachable** (observed in the
  database-down demo), instead of starting and reporting "not ready".
