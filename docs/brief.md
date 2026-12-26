# Project brief (as given, 26 Dec 2026)

Help me build a portfolio project for AI engineering roles. This prompt is the full brief. Build it one phase at a time.

## WHAT IT IS
A question-answering (RAG) system for the Kubernetes docs. It answers for the exact version the user picks, cites its sources, refuses when the docs don't support an answer, and blocks any release that makes its answers worse. Production engineering matters more than the chat screen.

## HOW IT WORKS
- Data: the concepts, tasks and setup pages (English) from github.com/kubernetes/website. Versions 1.38 (main branch), 1.37 and 1.36 (release branches), at pinned commits.
- Indexing: split pages by heading, fingerprint each section, skip unchanged sections, store text shared between versions once.
- Search: keyword search plus meaning-based search in Postgres with pgvector, filtered by version, merged, then the best 5 sections picked by a small ranking model on CPU.
- Answering (LangGraph): write an answer where every statement cites a section, then check that the citations exist, match the version and support the statement. If the check fails, widen the search and try once more, then refuse and show the closest sections.
- Updates: a poller sends one Kafka message per changed page. Processing a message twice changes nothing. After 3 failures it goes to a failed-messages topic.
- Quality gate: a release is blocked if quality, wrong-version answers, refusals, speed or token use get worse than the live version.

## STACK
Python, FastAPI, LangGraph, Postgres with pgvector, Kafka, Docker, Helm, Terraform, Argo Rollouts, GitHub Actions, OpenTelemetry, Prometheus, Grafana, Langfuse, and a small Next.js site. Small open-source search and ranking models run on CPU.

## AI MODEL: GROQ FREE TIER ONLY
- Writer: openai/gpt-oss-120b. Checker: openai/gpt-oss-20b. Backup writer: qwen/qwen3.8-27b. Keep model names in settings.
- Limits per model on 26 Dec 2026: 10 requests a minute, 100 a day, 8,000 tokens a minute, 200,000 a day. Check console.groq.com/docs/rate-limits for changes and read the limit headers in replies.
- Keep each call near 2,000 tokens in total. Queue calls, obey retry-after, and save replies for reuse.
- Of the 100 daily calls per model, the live demo may use 40 and tests 60. When the limit is reached, show the best matching sections without a written answer.
- I will add the key to .env later as GROQ_API_KEY. Until then use a fake model client with sample replies, so everything builds and all tests pass without a key. Never ask me to paste the key in chat, and never print it. Results from the fake client are never reported as quality results.

## PHASES
1. Weeks 1-2: repository, indexing, search, and 50 test questions. Compare keyword only, meaning only, merged, and merged with ranking by how often the correct section is in the top 5. Measure memory and speed in a 512 MB container. No Groq key needed.
2. Weeks 3-4: answering, checking and refusing. Grow the test set to 100: 60 ordinary, 20 where versions differ, 20 the docs can't answer. Keep 20 aside as a final check. Groq key needed for real results.
3. Weeks 5-6: quality gate in GitHub Actions. Every change runs the search tests; changes to prompts, models or search also run 20 answer questions. The full 80-question run is spread over 2 to 3 days. Live demo on Vercel, Render and Neon free plans, plus a public quality page. Prove that a deliberately worse prompt is blocked.
4. Weeks 7-8: Kafka updates, and the complete system in a temporary Kubernetes cluster inside GitHub Actions.
5. Weeks 9-10: AWS EKS with Terraform in Hyderabad (ap-south-2), or Mumbai (ap-south-1) if Hyderabad can't be enabled. New versions get 20% of traffic first and roll back automatically if they fail.
6. Weeks 11-12: load test, failure demos, video script and write-up. Load tests and rollback demos use recorded AI replies, and the reports say so.

## AWS RULES (PHASE 5 ONLY)
- I have a free plan with $100 credit that ends on 26 June 2027. Never upgrade it to a paid plan.
- Create a budget alert first, set to ignore credits. Use 2 m7i-flex.large servers, no NAT gateway and no automatic growth.
- Each session lasts up to 4 hours and is destroyed automatically, with a nightly check for leftovers. Keep total use under $30.

## RULES
- Zero cost. Tell me before I need to sign up for anything.
- Keep secrets out of code, logs and git. Create .env.example and add .env to .gitignore before the first commit.
- Never invent a result. If something wasn't measured, say so.
- Check current official docs for library versions and free limits instead of relying on memory.
- Write tests before code where there is behaviour to test. Make small, clear commits.
- Draft test questions in batches of 10 so I can check each one against the docs.
- Ask me before creating a GitHub repository, pushing, deploying or deleting anything.
- I must be able to explain this in interviews. After each step, tell me in simple words what we built, why, and one likely interview question. Record each main decision in docs/decisions/, under a page each.
- Stop at the end of each phase, show me the evidence, and wait for my yes.
