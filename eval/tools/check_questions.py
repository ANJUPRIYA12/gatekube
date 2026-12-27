"""Self-check the test questions in eval/questions/ against the fetched docs.

Checks, for every question:
- schema: required keys, allowed values, unique ids;
- every expected (page_path, anchor) exists among the indexed sections of its version;
- every evidence chunk (paragraphs separated by blank lines) appears verbatim
  (whitespace-normalised) in the text of one of the expected sections;
- version_diff: each wrong_version_fact does NOT appear in the expected sections' text
  for the question's version, and wrong_version_facts is empty for other kinds;
- optional counts (--expect-*), used for the phase 1 set q001-q050.

Usage:
    uv run python eval/tools/check_questions.py [--data-dir data/raw] [--ids q001-q050]
        [--expect-kinds ordinary=40,version_diff=10] [--expect-versions v1.38=17,...]
        [--max-per-page 2]

This is a mechanical check. It does not prove a question is well-posed or that the
answer_facts are a complete answer; that still needs a human review.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
QUESTIONS_DIR = ROOT / "eval" / "questions"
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
KINDS = {"ordinary", "version_diff", "unanswerable"}
SPLITS = {"dev", "holdout"}
CHECKS = {"self-checked", "user-checked"}
ID_RE = re.compile(r"^q\d{3}$")


def norm(text: str) -> str:
    return " ".join(text.split())


def evidence_chunks(evidence: str) -> list[str]:
    chunks = [norm(c) for c in re.split(r"\n\s*\n", evidence or "")]
    return [c for c in chunks if c and c != "..."]


def load_questions(qdir: Path) -> list[dict]:
    out: list[dict] = []
    for path in sorted(qdir.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        for q in data:
            q["_file"] = path.name
            out.append(q)
    return sorted(out, key=lambda q: str(q.get("id")))


def load_section_texts(data_dir: Path, versions: set[str]) -> dict[str, dict[tuple, str]]:
    from gatekube.ingest.corpus import version_sections

    texts: dict[str, dict[tuple, str]] = {}
    for v in sorted(versions):
        by_ref: dict[tuple, list[str]] = defaultdict(list)
        for s in version_sections(data_dir / v, v):
            by_ref[(s.page_path, s.anchor)].append(s.text)
        # Parts of one long section share the anchor; join them in order.
        texts[v] = {ref: norm("\n".join(parts)) for ref, parts in by_ref.items()}
    return texts


def parse_counts(spec: str | None) -> dict[str, int]:
    if not spec:
        return {}
    return {k: int(n) for k, n in (item.split("=") for item in spec.split(","))}


def in_id_range(qid: str, spec: str | None) -> bool:
    if not spec:
        return True
    lo, hi = spec.split("-")
    return lo <= qid <= hi


def check(questions: list[dict], texts: dict[str, dict[tuple, str]]) -> list[str]:
    errors: list[str] = []
    seen: Counter = Counter(q.get("id") for q in questions)
    for qid, n in seen.items():
        if n > 1:
            errors.append(f"{qid}: duplicate id ({n}x)")
    for q in questions:
        qid = q.get("id", "?")
        missing = [k for k in REQUIRED if k not in q]
        if missing:
            errors.append(f"{qid}: missing keys {missing}")
            continue
        if not ID_RE.match(str(qid)):
            errors.append(f"{qid}: bad id")
        if q["kind"] not in KINDS:
            errors.append(f"{qid}: bad kind {q['kind']}")
        if q["split"] not in SPLITS:
            errors.append(f"{qid}: bad split {q['split']}")
        if q["check"] not in CHECKS:
            errors.append(f"{qid}: bad check {q['check']}")
        v = q["version"]
        if v not in texts:
            errors.append(f"{qid}: unknown version {v}")
            continue
        if not str(q["question"]).strip():
            errors.append(f"{qid}: empty question")
        facts = q["answer_facts"] or []
        if q["kind"] != "unanswerable" and not 1 <= len(facts) <= 3:
            errors.append(f"{qid}: needs 1-3 answer_facts, has {len(facts)}")

        refs = [(e["page_path"], e["anchor"]) for e in q["expected"] or []]
        if q["kind"] == "unanswerable":
            if refs:
                errors.append(f"{qid}: unanswerable must have expected: []")
            continue
        if not refs:
            errors.append(f"{qid}: answerable question without expected sections")
        bodies = []
        for ref in refs:
            body = texts[v].get(ref)
            if body is None:
                errors.append(f"{qid}: expected {ref} not in {v} sections")
            else:
                bodies.append(body)
        if not bodies:
            continue

        chunks = evidence_chunks(q["evidence"])
        if not chunks:
            errors.append(f"{qid}: empty evidence")
        for chunk in chunks:
            if not any(chunk in b for b in bodies):
                errors.append(f"{qid}: evidence not verbatim in expected sections: {chunk[:90]!r}")

        wrong = q["wrong_version_facts"] or []
        if q["kind"] == "version_diff":
            if not wrong:
                errors.append(f"{qid}: version_diff needs wrong_version_facts")
            for fact in wrong:
                if any(norm(fact).lower() in b.lower() for b in bodies):
                    errors.append(f"{qid}: wrong_version_fact appears in {v} text: {fact!r}")
        elif wrong:
            errors.append(f"{qid}: wrong_version_facts only allowed for version_diff")
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(ROOT / "data" / "raw"))
    ap.add_argument("--questions-dir", default=str(QUESTIONS_DIR))
    ap.add_argument("--ids", help="only check ids in this range, e.g. q001-q050")
    ap.add_argument("--expect-total", type=int)
    ap.add_argument("--expect-kinds", help="e.g. ordinary=40,version_diff=10")
    ap.add_argument("--expect-versions", help="e.g. v1.38=17,v1.37=17,v1.36=16")
    ap.add_argument("--version-tolerance", type=int, default=0)
    ap.add_argument("--max-per-page", type=int, help="max questions whose expected cites a page")
    args = ap.parse_args(argv)

    questions = [
        q
        for q in load_questions(Path(args.questions_dir))
        if in_id_range(str(q.get("id")), args.ids)
    ]
    versions = {q["version"] for q in questions if "version" in q}
    texts = load_section_texts(Path(args.data_dir), versions)
    errors = check(questions, texts)

    kinds = Counter(q.get("kind") for q in questions)
    vers = Counter(q.get("version") for q in questions)
    if args.expect_total is not None and len(questions) != args.expect_total:
        errors.append(f"total {len(questions)} != {args.expect_total}")
    for k, n in parse_counts(args.expect_kinds).items():
        if kinds.get(k, 0) != n:
            errors.append(f"kind {k}: {kinds.get(k, 0)} != {n}")
    for k, n in parse_counts(args.expect_versions).items():
        if abs(vers.get(k, 0) - n) > args.version_tolerance:
            errors.append(f"version {k}: {vers.get(k, 0)} != {n} (±{args.version_tolerance})")

    if args.max_per_page:
        per_page = Counter(
            p for q in questions for p in {e["page_path"] for e in q.get("expected") or []}
        )
        for page, n in sorted(per_page.items()):
            if n > args.max_per_page:
                errors.append(f"page {page}: {n} questions > {args.max_per_page}")

    print(f"questions: {len(questions)}  kinds: {dict(kinds)}  versions: {dict(vers)}")
    pages = {e["page_path"] for q in questions for e in q.get("expected") or []}
    print(f"distinct pages: {len(pages)}")
    for e in errors:
        print("ERROR", e)
    print("OK" if not errors else f"FAILED ({len(errors)} errors)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
