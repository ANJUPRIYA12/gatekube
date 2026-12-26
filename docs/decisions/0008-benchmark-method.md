# 0008 — How memory and speed are measured

**Status:** accepted, 2026-12-26

## Context
The brief asks for memory and speed in a 512 MB container (the Render free size). Numbers are
only useful if anyone can re-run them and knows what they include.

## Decision
`bench/run_bench.py` starts the real API image with `--memory 512m --memory-swap 512m` (no swap
escape), and records:
- cold start: `docker run` until `/healthz` returns 200 — models load before serving, so this
  includes model load;
- memory from the container's cgroup (v2 `memory.current`/`memory.peak`, or v1
  `usage_in_bytes`/`max_usage_in_bytes` — this dev host is v1, which also counts page cache, so
  it over-states rather than under-states);
- OOM-kill flag and restart count;
- client-side HTTP latency per mode over the 50 phase-1 questions × 3 runs, sequential, after
  warm-up; plus a 4-parallel burst.
Postgres runs in its own container and is not counted. Results go to
`eval/results/bench-<date>.{json,md}` with the exact command and host.

## Alternatives
- `docker stats` sampling: misses short peaks.
- Measuring on Render itself: the real target, but needs the deploy (phase 3) and gives noisy
  shared-CPU numbers; to be added as a second data point then.

## Consequences
- The dev host has 4 CPUs and no CPU limit by default, so latency is optimistic compared with a
  shared free instance; the report says so. `--cpus` can emulate a smaller share.
