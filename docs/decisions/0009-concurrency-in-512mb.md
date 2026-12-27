# 0009 — Concurrency in a 512 MB container

**Status:** accepted (2026-12-27)

## Problem

Load tests in a 512 MB container found three bugs:

1. **HTTP 500 under parallel `/search`** (2.9 % at 20 req/s for `hybrid`). FastAPI runs sync handlers
   in a thread pool, but the `Store` and the LLM budget ledger each had **one psycopg connection
   shared by all threads**. psycopg connections are not safe to use from several threads at once.
2. **OOM kill with overlapping reranks** (`hybrid_rerank` at 0.5 req/s). Each ONNX run allocates
   working memory. Two or three at once pushed the process past 512 MB (peak 511.8 MiB, then killed).
   Requests sent one at a time peaked at about 461 MiB.
3. **Crash at start-up when Postgres is down** (exit 3, `psycopg.OperationalError`), so `/healthz` never answered.

## Decision

- **One connection per thread** (`gatekube.db.connection.ThreadLocalConnection`). Connections are
  opened lazily, so there are at most as many as working threads. It is simpler than a pool and needs no extra library.
- **At most 4 requests do work at once** (`MAX_CONCURRENT_REQUESTS`); the rest wait up to
  `QUEUE_TIMEOUT_S` (30 s), then get **503 busy**. This also caps the number of DB connections.
- **One ONNX run at a time per model** (a lock in each encoder). A single run already uses every core,
  so running more in parallel adds memory without adding throughput.
- `MALLOC_ARENA_MAX=2` in the image, so glibc does not create a memory arena for every thread.
- **Database down gives 503, not a crash:** `OperationalError` → 503 "database unavailable". Start-up
  no longer needs the DB. `/healthz` is liveness only, and the new `/readyz` (used as the Kubernetes
  readiness probe) checks the DB.

## Evidence

- Regression tests: `tests/integration/test_search.py::test_parallel_searches_on_one_store`
  (3 of 4 modes failed before the fix), `tests/test_api.py` (concurrency cap, 503 when busy, 503 when the DB is down, `/readyz`),
  `tests/models/test_inference_lock.py`.
- After the fix: `eval/results/bench-2026-12-27.md` (no OOM; peak 492.6 MiB of 512) and
  `eval/results/load-2026-12-27-post-fix.md`. The run before the fix is kept as `load-2026-12-27-pre-fix.md`.

## Trade-offs

- With reranking, parallel requests **queue** instead of running together: 4 clients saw p50 3.3 s
  instead of 0.9 s. On this hardware, that is the price of not being killed.
- The margin at peak is about 19 MiB. More traffic needs more replicas, not more threads.

## Interview question

*"Why not just raise the thread pool or add uvicorn workers?"* Each worker loads both models
again (about 340 MiB), and each parallel ONNX run adds working memory. In 512 MB, the only safe
kind of parallelism is more pods.
