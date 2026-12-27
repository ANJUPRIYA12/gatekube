# ruff: noqa: E501  (long Markdown table lines are clearer unwrapped)
"""Turn k6 summaries + container samples into eval/results/load-<date>.{json,md}.

Only copies numbers that k6 and docker measured. Nothing is estimated or filled in.
Standard library only (runs with plain python3).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

UNITS = {"B": 1 / 2**20, "KiB": 1 / 1024, "MiB": 1.0, "GiB": 1024.0}


def parse_mem(lines: list[str]) -> list[float]:
    out = []
    for line in lines:
        m = re.match(r"^([\d.]+)(B|KiB|MiB|GiB)$", line.strip())
        if m:
            out.append(float(m.group(1)) * UNITS[m.group(2)])
    return out


def stage_metrics(summary: dict, stage_seconds: int) -> dict:
    metrics = summary["metrics"]
    stages = sorted(
        {k.split("stage:")[1].rstrip("}") for k in metrics if "{stage:" in k},
        key=lambda s: float(s.removesuffix("rps")),
    )
    out = {}
    for st in stages:
        dur = metrics.get(f"http_req_duration{{stage:{st}}}", {}).get("values", {})
        failed = metrics.get(f"http_req_failed{{stage:{st}}}", {}).get("values", {})
        iters = metrics.get(f"iterations{{stage:{st}}}", {}).get("values", {})
        dropped = metrics.get(f"dropped_iterations{{stage:{st}}}", {}).get("values", {})
        completed = int(iters.get("count", 0))
        err = failed.get("rate", 0.0)
        out[st] = {
            # Latency of refused connections is meaningless: hide it when most requests failed.
            "valid": err < 0.5,
            "target_rps": float(st.removesuffix("rps")),
            "completed_requests": completed,
            "achieved_rps": round(completed / stage_seconds, 3),
            "dropped_iterations": int(dropped.get("count", 0)),
            "error_rate": round(failed.get("rate", 0.0), 4),
            **{
                k: (_r(dur.get(src)) if err < 0.5 else None)
                for k, src in [
                    ("p50_ms", "med"),
                    ("p90_ms", "p(90)"),
                    ("p95_ms", "p(95)"),
                    ("p99_ms", "p(99)"),
                    ("max_ms", "max"),
                ]
            },
        }
    return out


def _r(v):
    return None if v is None else round(v, 1)


LABEL_NOTES = {
    "pre-fix": "measured against an API image from BEFORE the database connection-pool fix. "
    "It documents the failure that the fix addresses; it is NOT the project's load-test result.",
}


def _md(v):
    return "n/a" if v is None else v


def git_sha(root: Path) -> str:
    try:
        cmd = ["git", "-C", str(root), "rev-parse", "HEAD"]
        return subprocess.check_output(cmd, text=True).strip()  # noqa: S603, S607
    except Exception:
        return "unknown"


def corpus(root: Path) -> dict:
    text = (root / "config" / "sources.yaml").read_text()
    pairs = re.findall(r"version:\s*(v[\d.]+)\s*\n\s*branch:.*\n\s*commit:\s*([0-9a-f]+)", text)
    return dict(pairs)


def to_markdown(doc: dict) -> str:
    m = doc["machine"]
    lines = ["# Load test: GET /search (no AI model involved)", ""]
    if doc.get("label"):
        lines += [
            f"> **{doc['label'].upper()}** — {LABEL_NOTES.get(doc['label'], doc['label'])}",
            "",
        ]
    lines += [
        f"- Measured at: {doc['measured_at']} (git {doc['git_sha'][:12]})",
        f"- Command: `{doc['command']}`",
        f"- Image: `{m['image']}` ({m['image_id'][:19]}), container memory limit {m['memory_limit']}, "
        "1 uvicorn worker, a fresh container per mode",
        f"- Machine: {m['cpu_model']}, {m['host_cpus']} CPUs, {m['host_mem_total_mb']} MB RAM, "
        f"Docker {m['docker_version']}, kernel {m['kernel']}; load generator {m['k6_image']} on the same host",
        f"- Host load average (1/5/15 min) before: {m.get('host_loadavg_before')}, after: "
        f"{m.get('host_loadavg_after')} (other work on the host was not controlled)",
        "- Database: local Postgres 17 + pgvector (docker compose) with the full 3-version index, same host",
        f"- Each stage: constant arrival rate for {m['stage_seconds']} s; requests pick a random query "
        "(loadtest/k6/queries.js) and a random version",
        "",
        "## Results",
        "",
        "| mode | target rps | completed / stage s | completed | dropped | error rate | p50 ms | p95 ms | p99 ms | max ms |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for mode, stages in doc["metrics"]["search"].items():
        for v in stages.values():
            lines.append(
                f"| {mode} | {v['target_rps']} | {v['achieved_rps']} | {v['completed_requests']} | "
                f"{v['dropped_iterations']} | {v['error_rate']} | {_md(v['p50_ms'])} | {_md(v['p95_ms'])} | "
                f"{_md(v['p99_ms'])} | {_md(v['max_ms'])} |"
            )
    lines += [
        "",
        "`n/a` = not meaningful: most requests in that stage failed, so their latency is not reported.",
        "",
        "## Container state per mode",
        "",
        "| mode | peak MiB (docker stats, 2 s samples, excl. cache) | cgroup peak MiB (incl. cache) | "
        "OOM killed | running at end | top log errors |",
        "|---|---|---|---|---|---|",
    ]
    for mode, c in doc["metrics"]["containers"].items():
        errs = "; ".join(c["log_errors"]) or "none"
        lines.append(
            f"| {mode} | {_md(c['peak_mib_docker_stats'])} | {_md(c['cgroup_peak_mib_incl_cache'])} | "
            f"{c['oom_killed']} | {c['running_at_end']} | {errs} |"
        )
    lines += [
        "",
        "## Notes",
        "",
        "- `dropped` = requests k6 could not start on time because every virtual user was still waiting "
        "for a reply; any dropped requests mean the API is past its capacity at that rate.",
        "- `completed / stage s` counts requests finished in the stage (including the up to 30 s "
        "graceful stop), divided by the stage length.",
        "- The load generator, the API and Postgres share one host, so these numbers are a lower bound "
        "for a dedicated deployment and are not comparable to cloud numbers.",
        "- /ask was NOT load tested in this run. /ask load tests must use recorded AI replies "
        "(LLM_MODE=recorded); see loadtest/README.md.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--command", required=True)
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    root = Path(__file__).resolve().parents[1]
    machine = json.loads((a.work / "machine.json").read_text())
    stage_s = int(machine["stage_seconds"])
    search = {}
    for f in sorted(a.work.glob("search-*.json")):
        mode = f.stem.removeprefix("search-")
        search[mode] = stage_metrics(json.loads(f.read_text()), stage_s)
    containers = {}
    for mode in search:
        mem = parse_mem((a.work / f"mem-{mode}.txt").read_text().splitlines())
        c = json.loads((a.work / f"container-{mode}.json").read_text())
        pk = c.get("cgroup_peak_bytes_incl_cache")
        errs = a.work / f"errors-{mode}.txt"
        containers[mode] = {
            "peak_mib_docker_stats": round(max(mem), 1) if mem else None,
            "memory_samples": len(mem),
            "cgroup_peak_mib_incl_cache": round(pk / 2**20, 1) if pk else None,
            "oom_killed": c["oom_killed"],
            "running_at_end": c["running_at_end"],
            "exit_code": c["exit_code"],
            "log_errors": [" ".join(x.split()) for x in errs.read_text().splitlines()]
            if errs.exists()
            else [],
        }
    now = datetime.now(UTC)
    doc = {
        "kind": "load",
        "label": a.label or None,
        "measured_at": now.isoformat(timespec="seconds"),
        "git_sha": git_sha(root),
        "llm": "none",
        "corpus": corpus(root),
        "command": a.command,
        "machine": machine,
        "metrics": {
            "search": search,
            "containers": containers,
        },
        "notes": "GET /search only; no AI model is called. Same-host load generator. "
        "/ask not load tested here.",
    }
    a.out.mkdir(parents=True, exist_ok=True)
    suffix = f"-{a.label}" if a.label else ""
    stem = a.out / f"load-{now.date().isoformat()}{suffix}"
    stem.with_suffix(".json").write_text(json.dumps(doc, indent=2) + "\n")
    stem.with_suffix(".md").write_text(to_markdown(doc))
    print(f"wrote {stem}.json and {stem}.md")


if __name__ == "__main__":
    main()
