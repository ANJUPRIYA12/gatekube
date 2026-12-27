#!/usr/bin/env bash
# Run the answer eval on a list of question ids. The ONE place the workflows call the
# phase-2 runner, so a change to its flags is a one-line fix here.
#
# Usage: scripts/run_answer_eval.sh <comma-separated ids> <out.json>
# Env:   GROQ_API_KEY (optional; absent -> fake client, result says llm=fake)
#        LLM_DAILY_BUDGET_TESTS (cap on test calls per model for this run)
#        WRITER_PROMPT_PATH (optional; e.g. prompts/experiments/writer_worse.md)
set -euo pipefail
if [ $# -ne 2 ]; then echo "usage: $0 <ids> <out.json>" >&2; exit 64; fi
ids="$1" out="$2"
help=$(uv run gatekube eval-answers --help 2>/dev/null || true)
if ! grep -q -- "--ids" <<<"$help"; then
  echo "::error::'gatekube eval-answers --ids ... --out ...' is not available yet (phase 2 runner)." >&2
  exit 3
fi
# eval-answers writes <dir>/answer-<run>.json; use a unique run name, then copy to $out.
mkdir -p "$(dirname "$out")"
run="gate-$(basename "$out" .json)-$(date -u +%Y%m%dT%H%M%S)"
tmp=$(mktemp -d)
uv run gatekube eval-answers --split all --ids "$ids" --run "$run" --out "$tmp"
cp "$tmp/answer-$run.json" "$out"
cp "$tmp/answer-$run.md" "${out%.json}.md" 2>/dev/null || true
test -s "$out" || { echo "::error::eval-answers wrote no result to $out" >&2; exit 3; }
