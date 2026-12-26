"""Retrieval comparison: how often an expected section is in the top 5, per search mode."""

from __future__ import annotations

import statistics
import subprocess  # noqa: S404
import time
from collections import defaultdict

from gatekube.types import Section

Ref = tuple[str, str]


def hit_at_k(ranked: list[Section], expected: list[Ref], k: int = 5) -> bool:
    exp = set(expected)
    return any(s.ref in exp for s in ranked[:k])


def mrr_at_k(ranked: list[Section], expected: list[Ref], k: int = 5) -> float:
    exp = set(expected)
    for i, s in enumerate(ranked[:k], start=1):
        if s.ref in exp:
            return 1.0 / i
    return 0.0


def _agg(rows: list[dict]) -> dict:
    n = len(rows)
    return {
        "n": n,
        "hit_at_5": round(sum(r["hit"] for r in rows) / n, 4) if n else None,
        "mrr_at_5": round(sum(r["rr"] for r in rows) / n, 4) if n else None,
    }


def summarize(rows: list[dict]) -> dict:
    out = _agg(rows)
    for key, name in (("version", "by_version"), ("kind", "by_kind")):
        groups: dict[str, list] = defaultdict(list)
        for r in rows:
            groups[r[key]].append(r)
        out[name] = {g: _agg(v) for g, v in sorted(groups.items())}
    return out


def git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,  # noqa: S607
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run(store, embedder, reranker, questions: list[dict], modes, settings) -> dict:
    from gatekube.search.retrieve import search

    per_mode: dict[str, dict] = {}
    details = []
    for mode in modes:
        rows, lat = [], []
        for q in questions:
            exp = [(e["page_path"], e["anchor"]) for e in q["expected"]]
            t0 = time.perf_counter()
            hits = search(store, embedder, reranker, q["question"], q["version"], mode, settings)
            lat.append((time.perf_counter() - t0) * 1000)
            ranked = [h.section for h in hits]
            hit, rr = hit_at_k(ranked, exp), mrr_at_k(ranked, exp)
            rows.append(
                {"id": q["id"], "version": q["version"], "kind": q["kind"], "hit": hit, "rr": rr}
            )
            details.append(
                {
                    "mode": mode,
                    "id": q["id"],
                    "hit": hit,
                    "rr": rr,
                    "expected": [f"{p}#{a}" for p, a in exp],
                    "top5": [f"{s.page_path}#{s.anchor}" for s in ranked],
                }
            )
        summ = summarize(rows)
        lat.sort()
        summ["latency_ms_in_process"] = {
            "p50": round(statistics.median(lat), 1),
            "p95": round(lat[max(0, int(round(0.95 * len(lat))) - 1)], 1),
            "note": "single process, warm models, sequential; includes DB + model time",
        }
        per_mode[mode] = summ
    return {"metrics": per_mode, "details": details}


def to_markdown(result: dict) -> str:
    m = result["metrics"]
    lines = [
        f"# Retrieval comparison — {result['measured_at']}",
        "",
        f"Questions: {result['n_questions']} (ids {result['ids']}), "
        f"check status: {result['question_check']}. git `{result['git_sha'][:10]}`. "
        f"Corpus commits: "
        + ", ".join(f"{v} `{c[:10]}`" for v, c in result["corpus"].items())
        + ".",
        f"Embedder `{result['embed_model']}`, reranker `{result['rerank_model']}`. "
        f"Machine: {result['machine']}.",
        "",
        "| Mode | hit@5 | MRR@5 | p50 ms | p95 ms |",
        "|---|---|---|---|---|",
    ]
    for mode, s in m.items():
        lat = s["latency_ms_in_process"]
        lines.append(
            f"| {mode} | {s['hit_at_5']:.2f} | {s['mrr_at_5']:.2f} | {lat['p50']} | {lat['p95']} |"
        )
    lines += [
        "",
        "## By version (hit@5)",
        "",
        "| Mode | " + " | ".join(m[next(iter(m))]["by_version"]) + " |",
        "|---|" + "---|" * len(m[next(iter(m))]["by_version"]),
    ]
    for mode, s in m.items():
        lines.append(
            f"| {mode} | "
            + " | ".join(f"{v['hit_at_5']:.2f} (n={v['n']})" for v in s["by_version"].values())
            + " |"
        )
    lines += ["", "## By question kind (hit@5)", ""]
    kinds = list(m[next(iter(m))]["by_kind"])
    lines += ["| Mode | " + " | ".join(kinds) + " |", "|---|" + "---|" * len(kinds)]
    for mode, s in m.items():
        lines.append(
            f"| {mode} | "
            + " | ".join(
                f"{s['by_kind'][k]['hit_at_5']:.2f} (n={s['by_kind'][k]['n']})" for k in kinds
            )
            + " |"
        )
    lines += ["", "## Misses (expected section not in top 5)", ""]
    for d in result["details"]:
        if not d["hit"]:
            lines.append(
                f"- **{d['mode']}** {d['id']}: expected {', '.join(d['expected'])}; "
                f"got {', '.join(d['top5']) or '(nothing)'}"
            )
    lines += [
        "",
        "Latency here is in-process (no HTTP), sequential, on the dev container; "
        "see the bench report for the 512 MB container numbers.",
    ]
    return "\n".join(lines) + "\n"
