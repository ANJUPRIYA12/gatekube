"""Check eval/questions/q051-q100.yaml against the indexed corpus.

Run from the repository root (needs the fetched docs in data/raw):

    uv run python eval/tools/check_questions_q051.py            # strict counts
    uv run python eval/tools/check_questions_q051.py --partial  # while drafting batches

Checks:
- schema: ids q051..q100 unique, allowed kind/split/version/check values;
- answerable: every expected (page_path, anchor) exists in that version's sections, pages
  are in the allowed areas, at most 2 questions per page, 1-3 answer_facts, every
  non-empty evidence line appears verbatim (whitespace-normalised) in an expected section;
- version_diff: wrong_version_facts present, and none of them appears (case-insensitive,
  whitespace-normalised) in the expected sections of the asked version;
- ordinary: wrong_version_facts empty;
- unanswerable: expected, answer_facts and wrong_version_facts empty, evidence note present;
- counts (strict mode): 50 questions; 20 ordinary / 10 version_diff / 20 unanswerable;
  holdout = 12 ordinary + 4 version_diff + 4 unanswerable; versions roughly balanced.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

from gatekube.ingest.corpus import version_sections

HERE = Path(__file__).resolve()
DEFAULT_FILE = HERE.parents[1] / "questions" / "q051-q100.yaml"
VERSIONS = ("v1.36", "v1.37", "v1.38")
KINDS = ("ordinary", "version_diff", "unanswerable")
ALLOWED_PREFIXES = tuple(
    [
        f"concepts/{a}/"
        for a in (
            "extend-kubernetes",
            "resource-management",
            "scheduling-eviction",
            "services-networking",
            "workloads",
        )
    ]
    + [
        f"tasks/{a}/"
        for a in (
            "access-application-cluster",
            "configmap-secret",
            "debug",
            "extend-kubectl",
            "extend-kubernetes",
            "inject-data-application",
            "job",
            "manage-daemon",
            "manage-gpus",
            "manage-hugepages",
            "manage-kubernetes-objects",
            "network",
            "run-application",
        )
    ]
)
REQUIRED = (
    "id",
    "split",
    "kind",
    "version",
    "question",
    "expected",
    "answer_facts",
    "wrong_version_facts",
    "evidence",
    "check",
)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def load_sections(raw: Path) -> dict[str, dict[tuple[str, str], str]]:
    out: dict[str, dict[tuple[str, str], str]] = {}
    for v in VERSIONS:
        by_ref: dict[tuple[str, str], list[str]] = {}
        for s in version_sections(raw / v, v):
            by_ref.setdefault(s.ref, []).append(s.text)
        out[v] = {ref: norm("\n".join(texts)) for ref, texts in by_ref.items()}
    return out


def check(questions: list[dict], sections, partial: bool) -> list[str]:
    errs: list[str] = []
    ids = [q.get("id") for q in questions]
    for i, n in Counter(ids).items():
        if n > 1:
            errs.append(f"duplicate id {i}")
    page_use: Counter = Counter()
    for q in questions:
        qid = q.get("id", "?")
        missing = [k for k in REQUIRED if k not in q]
        if missing:
            errs.append(f"{qid}: missing keys {missing}")
            continue
        if not re.fullmatch(r"q(05[1-9]|0[6-9]\d|100)", str(qid)):
            errs.append(f"{qid}: id outside q051..q100")
        if q["kind"] not in KINDS:
            errs.append(f"{qid}: bad kind {q['kind']}")
        if q["split"] not in ("dev", "holdout"):
            errs.append(f"{qid}: bad split {q['split']}")
        if q["version"] not in VERSIONS:
            errs.append(f"{qid}: bad version {q['version']}")
            continue
        if q["check"] not in ("self-checked", "user-checked"):
            errs.append(f"{qid}: bad check {q['check']}")
        if not str(q["question"]).strip():
            errs.append(f"{qid}: empty question")
        secs = sections[q["version"]]
        if q["kind"] == "unanswerable":
            for k in ("expected", "answer_facts", "wrong_version_facts"):
                if q[k]:
                    errs.append(f"{qid}: unanswerable must have empty {k}")
            if not str(q["evidence"]).strip():
                errs.append(f"{qid}: unanswerable needs a verification note in evidence")
            continue
        # answerable
        if not q["expected"]:
            errs.append(f"{qid}: answerable question without expected sections")
        if not 1 <= len(q["answer_facts"]) <= 3:
            errs.append(f"{qid}: needs 1-3 answer_facts")
        texts = []
        for e in q["expected"]:
            ref = (e["page_path"], e["anchor"])
            if not e["page_path"].startswith(ALLOWED_PREFIXES):
                errs.append(f"{qid}: page outside allowed areas: {e['page_path']}")
            if ref not in secs:
                errs.append(f"{qid}: expected ref not in {q['version']}: {ref}")
            else:
                texts.append(secs[ref])
        for p in {e["page_path"] for e in q["expected"]}:
            page_use[p] += 1
        joined = " ".join(texts)
        lines = [norm(x) for x in str(q["evidence"]).splitlines() if x.strip()]
        if not lines:
            errs.append(f"{qid}: empty evidence")
        for line in lines:
            if line not in joined:
                errs.append(f"{qid}: evidence line not found verbatim: {line[:80]!r}")
        if q["kind"] == "version_diff":
            if not q["wrong_version_facts"]:
                errs.append(f"{qid}: version_diff needs wrong_version_facts")
            low = joined.lower()
            for f in q["wrong_version_facts"]:
                if norm(f).lower() in low:
                    errs.append(f"{qid}: wrong_version_fact appears in asked version: {f!r}")
        elif q["wrong_version_facts"]:
            errs.append(f"{qid}: ordinary question must have empty wrong_version_facts")
    for p, n in page_use.items():
        if n > 2:
            errs.append(f"page used by {n} questions (max 2): {p}")

    kinds = Counter(q.get("kind") for q in questions)
    hold = Counter(q.get("kind") for q in questions if q.get("split") == "holdout")
    vers = Counter(q.get("version") for q in questions)
    print(f"questions={len(questions)} kinds={dict(kinds)} holdout={dict(hold)}")
    print(f"versions={dict(vers)}")
    if not partial:
        if len(questions) != 50:
            errs.append(f"expected 50 questions, found {len(questions)}")
        want = {"ordinary": 20, "version_diff": 10, "unanswerable": 20}
        if dict(kinds) != want:
            errs.append(f"kind counts {dict(kinds)} != {want}")
        want_h = {"ordinary": 12, "version_diff": 4, "unanswerable": 4}
        if dict(hold) != want_h:
            errs.append(f"holdout counts {dict(hold)} != {want_h}")
        if vers and (max(vers.values()) - min(vers.values()) > 3 or len(vers) != 3):
            errs.append(f"versions not balanced: {dict(vers)}")
        if sorted(ids) != [f"q{n:03d}" for n in range(51, 101)]:
            errs.append("ids are not exactly q051..q100")
    return errs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, default=DEFAULT_FILE)
    ap.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    ap.add_argument("--partial", action="store_true", help="skip final count checks")
    a = ap.parse_args()
    questions = yaml.safe_load(a.file.read_text(encoding="utf-8")) or []
    errs = check(questions, load_sections(a.raw_dir), a.partial)
    for e in errs:
        print("ERROR", e)
    print("OK" if not errs else f"{len(errs)} problem(s)")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
