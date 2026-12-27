"""Memory and speed of the search API inside a 512 MB container.

Usage: uv run python bench/run_bench.py --image gatekube-api:dev --runs 3

Measures (all from this run, nothing estimated):
- cold start: `docker run` until /healthz answers 200 (models load before serving)
- memory: cgroup v2 memory.current when idle and after the load, memory.peak, OOM kill flag
- latency: client-side HTTP time per /search call, per mode, sequential, after warm-up
- a short concurrent burst (4 parallel clients) to see memory under parallel requests
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess  # noqa: S404
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gatekube.eval.questions import load_questions  # noqa: E402

NAME = "gatekube-bench"
MODES = ("keyword", "vector", "hybrid", "hybrid_rerank")


def sh(*args: str, check: bool = True) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=check).stdout.strip()  # noqa: S603


V1 = {
    "memory.current": "memory/memory.usage_in_bytes",
    "memory.peak": "memory/memory.max_usage_in_bytes",
}


def cgroup(file: str) -> int | None:
    """cgroup v2 file, or its cgroup v1 equivalent (this dev host uses v1)."""
    for f in (file, V1.get(file, file)):
        out = sh("docker", "exec", NAME, "cat", f"/sys/fs/cgroup/{f}", check=False)
        if out.isdigit():
            return int(out)
    return None


def mib(b: int | None) -> float | None:
    return None if b is None else round(b / 1024 / 1024, 1)


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return round(xs[max(0, int(round(p * len(xs))) - 1)], 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default="gatekube-api:dev")
    ap.add_argument("--memory", default="512m")
    ap.add_argument("--cpus", default="")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--port", type=int, default=8077)
    ap.add_argument("--db", default="postgresql://gatekube:gatekube@127.0.0.1:5432/gatekube")
    ap.add_argument("--ids", default="q001-q050")
    ap.add_argument("--out", default="eval/results")
    a = ap.parse_args()

    lo, hi = a.ids.split("-")
    qs = [
        q
        for q in load_questions("eval/questions")
        if lo <= q["id"] <= hi and q["kind"] != "unanswerable"
    ]
    sh("docker", "rm", "-f", NAME, check=False)
    run = [
        "docker",
        "run",
        "-d",
        "--name",
        NAME,
        "--network",
        "host",
        "--memory",
        a.memory,
        "--memory-swap",
        a.memory,
        "-e",
        f"DATABASE_URL={a.db}",
        a.image,
        "uvicorn",
        "gatekube.api:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(a.port),
    ]
    if a.cpus:
        run[3:3] = ["--cpus", a.cpus]
    t0 = time.perf_counter()
    sh(*run)
    base = f"http://127.0.0.1:{a.port}"
    client = httpx.Client(timeout=30, trust_env=False)
    cold = None
    while time.perf_counter() - t0 < 180:
        try:
            if client.get(f"{base}/healthz").status_code == 200:
                cold = time.perf_counter() - t0
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    if cold is None:
        print(sh("docker", "logs", NAME, check=False)[-3000:])
        raise SystemExit("API never became healthy")
    time.sleep(2)
    idle = cgroup("memory.current")

    def call(q: dict, mode: str) -> float:
        t = time.perf_counter()
        r = client.get(
            f"{base}/search", params={"q": q["question"], "version": q["version"], "mode": mode}
        )
        r.raise_for_status()
        return (time.perf_counter() - t) * 1000

    for q in qs[:5]:
        for m in MODES:
            call(q, m)
    lat: dict[str, list[float]] = {m: [] for m in MODES}
    for _ in range(a.runs):
        for q in qs:
            for m in MODES:
                lat[m].append(call(q, m))
    after_seq = cgroup("memory.current")

    def burst(q: dict) -> float:
        with httpx.Client(timeout=60, trust_env=False) as c:
            t = time.perf_counter()
            c.get(
                f"{base}/search",
                params={"q": q["question"], "version": q["version"], "mode": "hybrid_rerank"},
            ).raise_for_status()
            return (time.perf_counter() - t) * 1000

    t = time.perf_counter()
    with ThreadPoolExecutor(4) as ex:
        burst_lat = list(ex.map(burst, qs))
    burst_wall = time.perf_counter() - t
    peak = cgroup("memory.peak")
    oom = sh("docker", "inspect", "-f", "{{.State.OOMKilled}}", NAME)
    restarts = sh("docker", "inspect", "-f", "{{.RestartCount}}", NAME)
    image_size = sh("docker", "image", "inspect", "-f", "{{.Size}}", a.image)
    sh("docker", "rm", "-f", NAME, check=False)

    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    res = {
        "kind": "bench",
        "measured_at": now,
        "llm": "none",
        "git_sha": sh("git", "rev-parse", "HEAD", check=False),
        "setup": {
            "image": a.image,
            "image_size_mib": mib(int(image_size)),
            "memory_limit": a.memory,
            "cpu_limit": a.cpus or "none (shares host CPUs)",
            "host": f"{platform.machine()}, {os.cpu_count()} CPUs, cloud dev container",
                  "load_avg_1_5_15_at_end": [round(x, 2) for x in os.getloadavg()],
            "db": "Postgres 17 + pgvector in a separate container (not counted)",
            "questions": len(qs),
            "runs": a.runs,
            "command": " ".join(sys.argv),
        },
        "metrics": {
            "cold_start_s": round(cold, 2),
            "memory_mib": {
                "idle_after_start": mib(idle),
                "after_sequential": mib(after_seq),
                "peak": mib(peak),
                "limit": a.memory,
            },
            "oom_killed": oom == "true",
            "restarts": int(restarts or 0),
            "latency_ms": {
                m: {"p50": round(statistics.median(v), 1), "p95": pct(v, 0.95), "n": len(v)}
                for m, v in lat.items()
            },
            "burst_4_parallel_hybrid_rerank": {
                "requests": len(burst_lat),
                "wall_s": round(burst_wall, 2),
                "p50_ms": round(statistics.median(burst_lat), 1),
                "p95_ms": pct(burst_lat, 0.95),
            },
        },
        "notes": "Client-side HTTP latency on localhost, sequential unless stated. "
        "Memory is the API container's cgroup: v2 memory.current/memory.peak, or v1 "
        "memory.usage_in_bytes/max_usage_in_bytes (v1 counts page cache too).",
    }
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"bench-{now[:10]}"
    stem.with_suffix(".json").write_text(json.dumps(res, indent=2) + "\n")
    m = res["metrics"]
    md = [
        f"# 512 MB container benchmark — {now}",
        "",
        f"Image `{a.image}` ({res['setup']['image_size_mib']} MiB), memory limit "
        f"{a.memory}, CPU limit: {res['setup']['cpu_limit']}. Host: {res['setup']['host']}, "
          f"load average at end {res['setup']['load_avg_1_5_15_at_end']} (other work shares "
          "these CPUs, which inflates latency). "
        f"{len(qs)} questions × {a.runs} runs per mode, sequential, after 5 warm-up "
        "questions. LLM: none (search only).",
        "",
        f"- Cold start (docker run → /healthz 200, incl. model load): **{m['cold_start_s']} s**",
        f"- Memory idle after start: **{m['memory_mib']['idle_after_start']} MiB**; after "
        f"sequential run: {m['memory_mib']['after_sequential']} MiB; peak (incl. burst): "
        f"**{m['memory_mib']['peak']} MiB** of {a.memory}",
        f"- OOM killed: {m['oom_killed']}; restarts: {m['restarts']}",
        "",
        "| Mode | p50 ms | p95 ms | n |",
        "|---|---|---|---|",
    ]
    md += [f"| {k} | {v['p50']} | {v['p95']} | {v['n']} |" for k, v in m["latency_ms"].items()]
    b = m["burst_4_parallel_hybrid_rerank"]
    md += [
        "",
        f"4 parallel clients, hybrid_rerank, {b['requests']} requests: wall {b['wall_s']} s,"
        f" p50 {b['p50_ms']} ms, p95 {b['p95_ms']} ms.",
        "",
        "Not measured here: the Render free instance itself (its CPU share differs from this "
        "host), network latency to a remote database, and /ask (needs an LLM).",
        "",
        f"Command: `{res['setup']['command']}`",
    ]
    stem.with_suffix(".md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
