#!/usr/bin/env bash
# Prove the quality gate blocks a deliberately worse writer prompt.
#
#   scripts/prove_gate_blocks.sh [baseline.json]      (default: eval/baselines/live-answer.json)
#
# 1. Runs the 20 gate questions with WRITER_PROMPT_PATH=prompts/experiments/writer_worse.md.
# 2. Gates the result against the baseline and expects BLOCK (exit 1).
#
# Real proof: needs GROQ_API_KEY (in .env or the environment) and a real live-answer baseline.
# Without the key the fake client is used. Its replies do not follow the system prompt, so a
# fake run cannot show the worse prompt being worse: it runs both prompts, prints the gate
# verdict and says clearly that this proves the MECHANICS only. Exit codes: 0 = proof held
# (or mechanics ran), 1 = the gate failed to block a real worse run, 3 = could not run.
set -euo pipefail
cd "$(dirname "$0")/.."
baseline="${1:-eval/baselines/live-answer.json}"
out=out/prove
mkdir -p "$out"

llm_of() { uv run python -c 'import json,sys; print(json.load(open(sys.argv[1])).get("llm"))' "$1"; }

ids=$(uv run gatekube gate-questions --sep ,)
echo "gate questions: $ids"

WRITER_PROMPT_PATH=prompts/experiments/writer_worse.md \
  scripts/run_answer_eval.sh "$ids" "$out/worse.json"
llm=$(llm_of "$out/worse.json")
echo "worse-prompt run finished: llm=$llm"

if [ "$llm" = "groq" ]; then
  if [ ! -f "$baseline" ]; then
    echo "No real baseline at $baseline: promote a real run from main first (eval/baselines/README.md)." >&2
    exit 3
  fi
  set +e
  uv run gatekube gate --candidate "$out/worse.json" --baseline "$baseline"
  code=$?
  set -e
  case "$code" in
    1) echo "PROOF HELD: the gate BLOCKED the deliberately worse prompt (real Groq run)."; exit 0 ;;
    0) echo "PROOF FAILED: the gate PASSED a deliberately worse prompt." >&2; exit 1 ;;
    *) echo "Could not compare (gate exit $code): see the reasons above." >&2; exit 3 ;;
  esac
fi

echo
echo "################################################################"
echo "#  NOT A QUALITY RESULT: llm=$llm. Mechanics only.             "
echo "#  The fake client ignores the system prompt, so this cannot   "
echo "#  show the worse prompt being worse. Real proof needs Groq.   "
echo "################################################################"
scripts/run_answer_eval.sh "$ids" "$out/normal.json"
set +e
uv run gatekube gate --candidate "$out/worse.json" --baseline "$out/normal.json"
code=$?
set -e
echo "mechanics: gate ran on two fake results and exited $code (0 pass, 1 block, 2 invalid)."
[ "$code" -le 2 ] || exit 3
