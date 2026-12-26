# 0007 — Test question set design

**Status:** accepted, 2026-12-26 (questions still need human review)

## Context
Phase 1 compares four search modes by "is a correct section in the top 5". That needs
questions with known right answers, tied to the exact version the user picks. Later phases
grade written answers and wrong-version mistakes with the same questions.

## Decision
- **Format:** `eval/questions/*.yaml`, schema in `docs/contracts.md` §1. q001–q050 are all
  `split: dev` and answerable: 40 `ordinary`, 10 `version_diff`; 17 v1.38, 17 v1.37, 16 v1.36.
- **How they were chosen:** spread over concepts (architecture, cluster administration,
  configuration, containers, overview, policy, security, storage, windows), tasks
  (administer-cluster, configure-pod-container, tls, tools) and setup, with at most 2
  questions per page. Each is phrased as an engineer would ask it (symptoms, "how do I",
  "why"), not as a copied heading, so keyword overlap with the heading is not a free win.
- **Expected answer = `(page_path, anchor)` pairs**, not chunk ids or URLs. A citation points
  to an anchor; chunk ids change when the splitter or window size changes, and long sections
  split into several parts that share one anchor. Search hits are deduplicated by the same key
  (decision 0006), so hit@5 compares like with like.
- **`version_diff` questions** are built by diffing the same section across v1.36/v1.37/v1.38
  (mostly feature-stage changes such as alpha → beta → stable, default on/off, a required flag).
  `answer_facts` hold what is true in the asked version; `wrong_version_facts` hold what is true
  in another version only. They measure whether the system answers from the wrong version.
- **`evidence`** holds verbatim lines from the expected sections, so a reviewer can check each
  fact without opening the docs, and a script can prove the facts were not invented.
- **Mechanical check:** `eval/tools/check_questions.py` verifies that every expected section
  exists in that version's index, every evidence paragraph appears verbatim (whitespace
  normalised), every `wrong_version_fact` is absent from the asked version's expected text,
  ids are unique, the kind/version counts match, and no page is used more than twice.

## Alternatives
- Generate questions with an LLM from random sections: fast, but tends to copy heading wording
  and needs a Groq budget we keep for answers.
- Grade by URL only: too coarse; a page can have 40 sections.
- Use only ordinary questions: would not test the core promise (version-correct answers).

## Consequences
- The questions are **self-checked by an agent** (`check: self-checked`). The script proves the
  evidence is real text and the sections exist; it does not prove the question is fair, that
  the facts are a complete answer, or that no other section also answers it. The user must
  review them (batches of 10) and change `check` to `user-checked`.
- Another relevant section outside `expected` counts as a miss, so hit@5 may understate quality.
- Questions were written without tuning to search results; search was not run on them while
  writing.
- If the pinned commits change, the checker must be re-run; anchors or text may move.
