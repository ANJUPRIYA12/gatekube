# Interview guide: likely questions, short honest answers

Answers are grounded in this repository. Where something was not measured, say so.

## RAG and evaluation

**Why measure retrieval separately from answers?**
If the right section isn't in the top 5, no prompt can fix it. Retrieval hit@5 tells me whether
to work on search or on generation, and it's cheap: no LLM calls, so it runs on every change.

**Why keyword + vector instead of only embeddings?**
Kubernetes questions are full of exact tokens — `kubectl drain`, `PodDisruptionBudget`, flag
names — where keyword search is strong; paraphrased questions need vectors. RRF merges ranks
without tuning score scales ([0006](decisions/0006-rrf-then-rerank.md)). The 4-mode comparison
in `eval/results/` shows what each adds.

**How do you stop wrong-version answers?**
Every section row is tied to a version and search is filtered by it; the checker rejects
citations from another version; 20 test questions have answers that differ by version and
list the facts that would be wrong for the picked version, so the wrong-version rate is measured.

**How does it decide to refuse?**
A second model checks each statement against its cited section. If it fails, the search is
widened and the answer rewritten once; if it still fails, the system refuses and shows the
closest sections. 20 unanswerable questions measure correct refusals, and answerable ones
measure false refusals — you need both or "always refuse" looks perfect.

**How do you avoid fooling yourself with your own test set?**
20 of 100 questions are held out and only used for a final check. Questions are checked by
hand against the docs. Fake-model results are never reported as quality.

## Release safety

**What does the quality gate compare?**
A candidate result file against the live baseline (same schema): quality, wrong-version rate,
refusals, latency, tokens. Any regression past `config/gate.yaml` fails the check. I proved it
by submitting a deliberately worse prompt.

**Why canary on top of the offline gate?**
The gate catches quality regressions on a test set; the canary catches what only shows under
real traffic — errors, latency, memory. In the demo the bad release passes its health check
and still gets rolled back because 30 % of requests fail ([0043](decisions/0043-canary-with-analysis.md)).

**Why no service mesh for the 20 %?**
With 5 replicas, 1 canary pod is exactly 20 %. A mesh would cost memory on two small nodes and
add moving parts for no gain at this size.

## Cost and operations

**How do you keep AWS under $30?**
Budget alerts created first and set to ignore credits (otherwise they stay silent while
credits pay); no NAT gateway, no load balancer, no KMS key, no control-plane logs; two fixed
nodes; every session destroyed by a separate always-run job, an hourly reaper keyed on a
`session-expires-at` tag, and a nightly leftover check. List-price arithmetic: ≈ $1.34 per
4-hour session ([docs/aws.md](aws.md)). The real bill per session: not measured yet.

**Why public subnets for nodes — isn't that insecure?**
It trades the $0.056/h NAT gateway for public IPs on nodes. Security groups allow no inbound
from the internet; the app has no public endpoint. For production I'd use private subnets
and NAT or VPC endpoints ([0040](decisions/0040-eks-sizing-public-subnets-no-nat.md)).

**How does CI get AWS credentials?**
GitHub OIDC: short-lived tokens, a role only this repo's `aws` environments can assume,
region-locked, can't create NAT gateways, other instance types, or edit its own permissions
([0044](decisions/0044-github-oidc-least-privilege-ish-role.md)).

**What happens if the teardown fails?**
The teardown job re-lists the session's resources and fails loudly; it retries with direct API
deletion. The hourly reaper destroys anything past its expiry; the nightly check emails on any
billable leftover; budget alerts are the last line.

**How do you stay inside the Groq free tier?**
Model names and limits live in settings. Calls are queued to respect requests/tokens per
minute, `retry-after` is obeyed, replies are cached, and the daily 100 calls per model are split
40 demo / 60 tests. When the budget is used up, the demo still returns the best sections.

## Load testing and failures

**What did load testing find?**
Against the pre-fix image: the merged + rerank mode was OOM-killed in a 512 MB container at
0.5 req/s (one-at-a-time peaked ~461 MiB, so overlapping requests are the likely cause), and
merged search returned 500s on ~3 % of requests at 20 req/s from a shared DB connection
(`eval/results/load-2026-12-27-pre-fix.md`). Single-request benchmarks hid both.

**Why k6?**
Open-model arrival rates (overload shows as dropped requests instead of being hidden by
waiting users), built-in percentiles, and it runs as a Kubernetes Job for canary traffic
([0045](decisions/0045-load-test-tool-k6.md)).

**Why recorded AI replies in load tests?**
A load test would burn the whole daily Groq budget in seconds and its latency would measure
Groq, not my system. The /ask script aborts if any reply isn't recorded.

## Honest limits to mention
- EKS sessions, canary rollback on AWS, the real AWS bill, and /ask load: not run/measured yet
  at the time of writing.
- Free-plan rules for EKS and opt-in regions were read through search results, not the AWS
  pages (blocked in the build environment) — marked UNVERIFIED in docs/aws.md.
