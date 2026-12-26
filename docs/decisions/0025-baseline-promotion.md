# 0025 — Only real results from main become the live baseline

**Status:** accepted, 2026-12-26

## Decision
`eval/baselines/live-<kind>.json` is written only by `gatekube promote-baseline`, which refuses
fake/recorded results, test fixtures, results measured at another commit, and branches other
than `main`. Promotion is a normal reviewed commit. No baseline is committed until a real
measurement exists; until then the workflows skip the gate step with a visible notice.

## Why
The gate is only as honest as its baseline. A hand-typed or fake baseline would make every
later PASS/BLOCK meaningless.

## Consequences
After changing the gate question list, the old baseline is INVALID (different question set)
and a new one must be promoted.
