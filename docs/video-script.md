# Demo video script (5–7 minutes)

Rules for the recording: show real runs only. Any number on screen comes from a file in
`eval/results/` or a CI run, with its file name visible. Rollback and load-test footage uses
recorded AI replies — say so out loud and keep the "llm: recorded" field on screen.

| time | on screen | say (roughly) |
|---|---|---|
| 0:00–0:30 | The web page; pick **v1.36**, ask a question whose answer changed in v1.37 | "Kubernetes changes every release. Ask a normal chatbot and you get an answer for some version, maybe made up. gatekube answers for the version you pick, cites the docs for every sentence, and refuses when the docs don't say." |
| 0:30–1:15 | Answer with [1] [2] markers; click a citation → the exact docs section, v1.36 URL | "Every statement points at a section. Before you see this, a second model checked that each citation exists, belongs to v1.36, and supports the sentence." |
| 1:15–1:45 | Ask something the docs don't cover → refusal + closest sections | "If the check fails twice — once after widening the search — it refuses and shows the closest sections instead of guessing." |
| 1:45–2:30 | Architecture diagram (docs/writeup.md) | "Docs from three pinned versions, split by heading, fingerprinted; text shared between versions is stored once. Search is keyword plus vector in Postgres, merged, then a small CPU reranker picks five." |
| 2:30–3:15 | `eval/results/retrieval-*.json` table: 4 search modes | "I measured search before adding any LLM: how often the right section is in the top 5 for each mode. These are the numbers from that file." (read them from the file) |
| 3:15–4:15 | A PR that makes the prompt deliberately worse → red quality-gate check with the regression listed | "A release can't ship if quality, wrong-version answers, refusals, speed or token use get worse than live. Here is the gate blocking a worse prompt." |
| 4:15–5:15 | `aws-session` run: Terraform apply → canary 20 % → AnalysisRun Failed → rollout aborted, pods on the old version | "On AWS, each demo session is created from zero and destroyed after at most four hours. A new version gets 20 % of traffic. This one is deliberately broken — health checks pass, but 30 % of requests fail — so the metric analysis aborts it and Argo Rollouts rolls back. All AI replies here are recorded." |
| 5:15–5:45 | Teardown job green; `scripts/aws-leftovers.sh` → "nothing billable"; budget page | "Cost guard rails: budget alert first, ignoring credits; no NAT gateway; two fixed nodes; an hourly reaper and a nightly leftover check. About a dollar and a third per session at list prices." |
| 5:45–6:30 | Load-test report + the pre-fix finding | "Load tests found real bugs: the rerank container ran out of memory under overlapping requests, and a shared database connection caused errors at 20 requests a second. Here is the before and after." (only show "after" if it was measured) |
| 6:30–7:00 | Repo: docs/decisions list | "Every decision has a one-page record with the alternatives I rejected. Thanks." |

Checklist before recording:
- [ ] Every number shown exists in `eval/results/` (no fake-client numbers).
- [ ] Groq key never visible (terminal history, `.env`, browser dev tools).
- [ ] AWS console shows no account id/email, or blur it.
- [ ] Recorded-reply footage labelled on screen.
