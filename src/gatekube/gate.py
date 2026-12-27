"""Quality gate: block a release whose eval results are worse than the live baseline.

`compare(candidate, baseline, config)` returns a GateReport with status:
- PASS    (exit 0): no gated metric got worse beyond its tolerance.
- BLOCK   (exit 1): at least one gated metric got worse, or is missing from the candidate.
- INVALID (exit 2): the two results cannot be compared (different kinds, question sets or
  LLM sources). Mixing a fake/recorded run with a real Groq run is always INVALID, so a fake
  run can never "pass" against real numbers.

Result files follow docs/contracts.md section 4. Thresholds live in config/gate.yaml.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PASS, BLOCK, INVALID = "PASS", "BLOCK", "INVALID"
_EXIT = {PASS: 0, BLOCK: 1, INVALID: 2}
NOT_QUALITY_LLM = ("fake", "recorded")
KINDS = ("retrieval", "answer")
_EPS = 1e-9

BANNER = (
    "#" * 72
    + "\n#  NOT A QUALITY RESULT: {who} used llm={llm}.\n"
    + "#  Fake/recorded model replies only prove the gate MECHANICS work.\n"
    + "#  Real quality numbers need a run with the Groq key (llm=groq).\n"
    + "#" * 72
)


@dataclass
class Row:
    metric: str
    baseline: float | None
    candidate: float | None
    allowed: float | None
    better: str
    verdict: str  # ok | WORSE | MISSING | no baseline | not measured

    @property
    def change(self) -> float | None:
        if self.baseline is None or self.candidate is None:
            return None
        return self.candidate - self.baseline


@dataclass
class GateReport:
    kind: str | None
    status: str
    rows: list[Row] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    banners: list[str] = field(default_factory=list)
    candidate_meta: dict = field(default_factory=dict)
    baseline_meta: dict = field(default_factory=dict)

    @property
    def not_quality(self) -> bool:
        return bool(self.banners)


def load_config(path: str | Path) -> dict:
    return yaml.safe_load(Path(path).read_text())


def load_result(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def exit_code(report: GateReport) -> int:
    return _EXIT[report.status]


def _meta(r: dict) -> dict:
    keys = ("kind", "measured_at", "git_sha", "llm")
    return {k: r.get(k) for k in keys}


def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int | float):
        return float(v)
    return None


def _question_count(r: dict):
    """Question count(s): a top-level n, or {mode: n} for retrieval results."""
    m = r.get("metrics") or {}
    for key in ("n_questions", "n"):
        if isinstance(r.get(key), int):
            return r[key]
        if isinstance(m.get(key), int):
            return m[key]
    per_mode = {
        k: v["n"] for k, v in m.items() if isinstance(v, dict) and isinstance(v.get("n"), int)
    }
    return per_mode or None


def _check_question_sets(c: dict, b: dict, rep: GateReport) -> None:
    """Strongest common evidence wins: ids, then a hash, then the question count."""
    if isinstance(c.get("question_ids"), list) and isinstance(b.get("question_ids"), list):
        cs, bs = set(c["question_ids"]), set(b["question_ids"])
        if cs != bs:
            rep.reasons.append(
                f"different question sets: {len(cs - bs)} only in candidate "
                f"{sorted(cs - bs)[:5]}, {len(bs - cs)} only in baseline {sorted(bs - cs)[:5]}"
            )
        return
    if c.get("questions_sha256") and b.get("questions_sha256"):
        if c["questions_sha256"] != b["questions_sha256"]:
            rep.reasons.append("different question sets (questions_sha256 differs)")
        return
    cn, bn = _question_count(c), _question_count(b)
    if cn is not None and bn is not None:
        if cn != bn:
            rep.reasons.append(f"different question sets: {cn} vs {bn} questions")
        else:
            rep.warnings.append(
                "could not verify the question ids (no question_ids/questions_sha256); "
                "only the question counts match"
            )
        return
    rep.warnings.append("could not verify that both results used the same questions")


def _judge(name: str, spec: dict, base, cand) -> Row:
    better = spec.get("better", "higher")
    b, c = _num(base), _num(cand)
    if b is None and c is None:
        return Row(name, None, None, None, better, "not measured")
    if b is None:
        return Row(name, None, c, None, better, "no baseline")
    allowed = max(float(spec.get("abs", 0.0)), float(spec.get("rel", 0.0)) * abs(b))
    if c is None:
        return Row(name, b, None, allowed, better, "MISSING")
    if better == "higher":
        worse = c < b - allowed - _EPS
    elif better == "lower":
        worse = c > b + allowed + _EPS
    else:
        raise ValueError(f"{name}: better must be 'higher' or 'lower', not {better!r}")
    return Row(name, b, c, allowed, better, "WORSE" if worse else "ok")


def compare(candidate: dict, baseline: dict, config: dict) -> GateReport:
    ck, bk = candidate.get("kind"), baseline.get("kind")
    rep = GateReport(
        kind=ck, status=PASS, candidate_meta=_meta(candidate), baseline_meta=_meta(baseline)
    )

    for who, r in (("candidate", candidate), ("baseline", baseline)):
        if r.get("llm") in NOT_QUALITY_LLM:
            rep.banners.append(BANNER.format(who=who, llm=r.get("llm")))

    if ck != bk:
        rep.reasons.append(f"different result kinds: candidate={ck!r} baseline={bk!r}")
    elif ck not in KINDS:
        rep.reasons.append(f"kind {ck!r} has no gate rules (expected one of {KINDS})")
    cl, bl = candidate.get("llm"), baseline.get("llm")
    if cl != bl:
        rep.reasons.append(
            f"different LLM sources: candidate llm={cl!r} baseline llm={bl!r}; "
            "fake/recorded and real results must never be compared"
        )
    _check_question_sets(candidate, baseline, rep)
    if rep.reasons:
        rep.status = INVALID
        return rep

    if candidate.get("corpus") != baseline.get("corpus"):
        rep.warnings.append(
            "corpus pins differ between candidate and baseline (docs changed); "
            "differences may come from the docs, not the code"
        )

    cm, bm = candidate.get("metrics") or {}, baseline.get("metrics") or {}
    section = config[ck]
    if ck == "retrieval":
        for mode in section["modes"]:
            cmode, bmode = cm.get(mode) or {}, bm.get(mode) or {}
            for name, spec in section["metrics"].items():
                rep.rows.append(_judge(f"{mode}.{name}", spec, bmode.get(name), cmode.get(name)))
    else:
        for name, spec in section["metrics"].items():
            rep.rows.append(_judge(name, spec, bm.get(name), cm.get(name)))

    if any(r.verdict in ("WORSE", "MISSING") for r in rep.rows):
        rep.status = BLOCK
    return rep


def _fmt(v: float | None, signed: bool = False) -> str:
    if v is None:
        return "-"
    s = f"{v:+.4g}" if signed else f"{v:.4g}"
    return s


def render(rep: GateReport, markdown: bool = False) -> str:
    out: list[str] = []
    banner_lines = list(rep.banners)
    if markdown:
        banner_lines = [
            "> **NOT A QUALITY RESULT** — "
            + b.splitlines()[1].split(":", 1)[1].strip()
            + " Fake/recorded replies only prove the gate mechanics."
            for b in rep.banners
        ]
    out += banner_lines
    c, b = rep.candidate_meta, rep.baseline_meta
    head = f"Quality gate ({rep.kind}): {rep.status}"
    out.append(f"## {head.replace(rep.status, f'**{rep.status}**')}" if markdown else head)
    for label, m in (("candidate", c), ("baseline", b)):
        out.append(
            f"{'- ' if markdown else '  '}{label}: git_sha={m.get('git_sha')} "
            f"measured_at={m.get('measured_at')} llm={m.get('llm')}"
        )
    for r in rep.reasons:
        out.append(f"{'- ' if markdown else '  '}cannot compare: {r}")
    for w in rep.warnings:
        out.append(f"{'- ' if markdown else '  '}warning: {w}")
    if rep.rows:
        hdr = ("metric", "baseline", "candidate", "change", "allowed", "better", "verdict")
        cells = [
            (
                r.metric,
                _fmt(r.baseline),
                _fmt(r.candidate),
                _fmt(r.change, signed=True),
                _fmt(r.allowed),
                r.better,
                r.verdict,
            )
            for r in rep.rows
        ]
        if markdown:
            out.append("")
            out.append("| " + " | ".join(hdr) + " |")
            out.append("|" + "---|" * len(hdr))
            for cl in cells:
                verdict = f"**{cl[-1]}**" if cl[-1] in ("WORSE", "MISSING") else cl[-1]
                out.append("| " + " | ".join((*cl[:-1], verdict)) + " |")
        else:
            widths = [max(len(x[i]) for x in [hdr, *cells]) for i in range(len(hdr))]
            fmt = "  ".join(f"{{:<{w}}}" for w in widths)
            out.append("")
            out.append(("  " + fmt.format(*hdr)).rstrip())
            for cl in cells:
                out.append(("  " + fmt.format(*cl)).rstrip())
    worse = [r for r in rep.rows if r.verdict in ("WORSE", "MISSING")]
    if worse:
        out.append("")
        out.append("Blocked because: " + ", ".join(f"{r.metric} ({r.verdict})" for r in worse))
    out += banner_lines
    return "\n".join(out) + "\n"


# --- gate question selection -------------------------------------------------------------


def load_questions(qdir: str | Path) -> list[dict]:
    """All eval/questions/*.yaml merged and sorted by id (contracts section 1)."""
    items: list[dict] = []
    for p in sorted(Path(qdir).glob("*.yaml")):
        items += yaml.safe_load(p.read_text()) or []
    return sorted(items, key=lambda q: q["id"])


def select_gate_questions(questions: list[dict], config: dict) -> list[str]:
    """The fixed 20 dev questions for the answer gate. Never returns a holdout question."""
    gcfg = config["answer_gate"]
    questions = sorted(questions, key=lambda q: q["id"])
    by_id = {q["id"]: q for q in questions}
    ids = list(gcfg.get("question_ids") or [])
    if ids:
        for i in ids:
            if i not in by_id:
                raise ValueError(f"gate question {i} is not in the question files")
            if by_id[i].get("split") != "dev":
                raise ValueError(f"gate question {i} is split={by_id[i].get('split')!r}, not dev")
        return ids
    chosen: list[str] = []
    for kind, n in gcfg["select"].items():
        pool = [q["id"] for q in questions if q.get("split") == "dev" and q.get("kind") == kind]
        if len(pool) < n:
            raise ValueError(f"need {n} dev questions of kind {kind}, only {len(pool)} exist")
        chosen += pool[:n]
    return sorted(chosen)


# --- promoting a result to the live baseline ---------------------------------------------


class PromotionError(ValueError):
    pass


def promote(result: dict, branch: str, head_sha: str, dest_dir: Path, now: str) -> Path:
    """Copy a REAL result measured on main to eval/baselines/live-<kind>.json.

    Refuses fake/recorded runs, test fixtures, results from another commit, and any branch
    other than main: the baseline is what is live, and only main is deployed.
    """
    kind = result.get("kind")
    if kind not in KINDS:
        raise PromotionError(f"kind {kind!r} cannot be a gate baseline (use one of {KINDS})")
    llm = result.get("llm")
    want = "none" if kind == "retrieval" else "groq"
    if llm != want:
        raise PromotionError(
            f"llm={llm!r}: only real results (llm={want!r}) can be a baseline; "
            "fake/recorded replies are never quality results"
        )
    if "FIXTURE" in str(result.get("notes", "")).upper():
        raise PromotionError("this is a test fixture, not a measurement")
    if branch != "main":
        raise PromotionError(f"baselines are promoted only from main (current: {branch!r})")
    sha = str(result.get("git_sha") or "")
    if not sha or not head_sha or not (head_sha.startswith(sha) or sha.startswith(head_sha)):
        raise PromotionError(
            f"result was measured at commit {sha!r}, but main is at {head_sha!r}; "
            "re-run the eval on the current main commit"
        )
    data = dict(result)
    data["promoted"] = {"at": now, "from_branch": branch}
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"live-{kind}.json"
    out.write_text(json.dumps(data, indent=2) + "\n")
    return out
