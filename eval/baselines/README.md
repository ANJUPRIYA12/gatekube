# Live baselines

The quality gate compares every candidate result with the result of the version that is
**live** (deployed from `main`). Those live results are kept here:

| file | produced by | used by |
|---|---|---|
| `live-retrieval.json` | `gatekube eval-retrieval` (no LLM, `llm: none`) | `ci.yml` search tests |
| `live-answer.json` | the 20 gate questions, real Groq run (`llm: groq`) | `answer-gate.yml`, `prove-gate-blocks.yml` |

**There is no baseline file yet.** None is committed until a real measurement exists. Until
then the workflows skip the gate step and say so in the job summary ("no live baseline yet").
No number in this folder is ever typed by hand.

## Rules

1. **Only real results.** `llm` must be `none` (retrieval) or `groq` (answer). Results from the
   fake model client (`llm: fake`) or recorded replies (`llm: recorded`) prove only that the
   mechanics work; they are never baselines and never quality results.
2. **Only from `main`.** A baseline describes what is live, and only `main` is deployed. The
   result's `git_sha` must be the commit `main` is at when you promote it.
3. **Same question set.** The gate refuses (exit 2) to compare results from different
   question sets, so after changing the gate questions you must promote a new baseline.
4. **Promotion is a reviewed commit.** The new file goes through a normal commit on `main`, so
   the history shows when and why the bar moved.

## How to promote

On `main`, after a real run (for example the artifact of a green `answer-gate` run on main,
or `eval/results/retrieval-*.json` from `gatekube eval-retrieval`):

```bash
git switch main && git pull
scripts/promote_baseline.sh eval/results/retrieval-2027-01-05.json   # -> live-retrieval.json
scripts/promote_baseline.sh answer-gate-result.json                   # -> live-answer.json
git add eval/baselines && git commit -m "eval: promote live baseline (<why>)"
```

`gatekube promote-baseline` refuses fake/recorded results, test fixtures, results measured at
another commit, and any branch other than `main`.

## When to promote

- First real measurement (sets the bar for the first time).
- After a change that passed the gate and was deployed, if it made things **better** —
  otherwise the gate keeps comparing against an older, lower bar.
- After a deliberate, reviewed trade-off (e.g. slower but more correct): say so in the commit.

Contract note: `docs/contracts.md` section 4 mentions `eval/baselines/live.json`; the gate uses
one file per result kind (`live-<kind>.json`) because retrieval and answer results have
different metrics and are produced by different jobs.
