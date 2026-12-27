# Project status (2026-12-27)

What is built, what was **measured**, and what is **blocked on you**. Nothing here is invented:
a result is listed only with the file that holds it.

| Phase | Built | Measured (file) | Blocked on |
|---|---|---|---|
| 1 Indexing + search | fetch, chunk, content-addressed store, 4 search modes, 50 questions | retrieval hit@5: keyword 0.38, vector 0.82, hybrid 0.74, hybrid+rerank **0.92** (`eval/results/retrieval-2026-12-26.md`); 512 MB bench: no OOM, peak 492.6 MiB (`bench-2026-12-27.md`) | — |
| 2 Answer / check / refuse | LangGraph flow, Groq client, budget ledger, reply cache, fake + recorded clients, 100 questions | tests only (fake client = **not** a quality result) | `GROQ_API_KEY` in `.env` for real answer quality |
| 3 Quality gate + site | gate, 4 workflows, Next.js site, Render/Vercel/Neon configs | CI green on GitHub (run 52044562126); gate mechanics with the fake client only | Groq key (baseline); sign-ups for Render, Vercel, Neon; merge to `main` or a PR so manual workflows can run |
| 4 Kafka + kind | idempotent updates, retry and DLQ, Helm chart with Argo canary, metrics | Kafka against a real broker (integration test, `demo-03-kafka-dlq-2026-12-27.txt`) | kind can't run in this sandbox: needs `kind-e2e.yml` on `main` or a PR |
| 5 AWS EKS | Terraform (budget alert first, credits ignored, 2× m7i-flex.large, no NAT), 4 h sessions, hourly reaper | `terraform validate` / `test` with mocks only | your AWS account: steps in `docs/aws.md`; read the Free-plan pages first |
| 6 Load + demos + write-up | k6 load test, 5 failure demos, write-up, video script, interview guide | load after fixes: 0 errors, no OOM (`load-2026-12-27-post-fix.md`); demos 1–3 (`demo-0*.txt`) | demos 4–5 need a cluster; recorded AI replies need the Groq key |

## Your next steps, in order
1. Put `GROQ_API_KEY` in `.env` (never in chat). Run `uv run gatekube eval-answers --split dev --limit 20`,
   then record replies with `LLM_RECORD=true` for the demos.
2. Open a PR from `claude/friendly-bardeen-nvfg5q` to `main`. This runs kind e2e and the answer gate.
3. Sign-ups (all free tiers; check the current limits first): Neon, Render, Vercel. See `docs/deploy.md`.
4. AWS only after reading `docs/aws.md`: create the budget alert first.
