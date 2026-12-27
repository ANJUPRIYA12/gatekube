#!/usr/bin/env bash
# Sum the Groq test calls already charged today (UTC) by other workflow runs.
#
# Every Groq-using run uploads an artifact "groq-calls" holding {"date": ..., "calls": n}.
# Workflow caches are scoped per branch, so a cache cannot share this between PR runs and
# main; the Actions API can. The workflows share one concurrency group, so no other Groq
# run is in progress while this one counts.
#
# Usage: scripts/groq_calls_today.sh <out-ledger.json>      (needs GH_TOKEN, actions: read)
set -euo pipefail
out="$1"
today=$(date -u +%F)
tmp=$(mktemp -d)
total=0
# Only runs of THIS repository's Groq workflows count. Fork pull requests never get the Groq
# secret, and their artifacts are attacker-controlled (security review F-02).
runs=$(gh api -X GET "repos/${GITHUB_REPOSITORY}/actions/runs" \
  -f created=">=${today}" -f per_page=100 --paginate \
  --jq ".workflow_runs[] | select(.id != ${GITHUB_RUN_ID})
        | select(.head_repository.full_name == \"${GITHUB_REPOSITORY}\")
        | select(.path | test(\"^.github/workflows/(answer-gate|full-eval|prove-gate-blocks)[.]yml\"))
        | .id")
for id in $runs; do
  if gh run download "$id" -n groq-calls -D "$tmp/$id" >/dev/null 2>&1; then
    # Never let artifact content reach shell arithmetic: jq yields a number or 0, then we
    # accept only a small decimal integer.
    n=$(jq -r --arg d "$today" \
      'if .date == $d and (.calls|type) == "number" then (.calls|floor) else 0 end' \
      "$tmp/$id/groq-calls.json" 2>/dev/null || echo 0)
    if [[ ! "$n" =~ ^[0-9]{1,6}$ ]]; then
      echo "::warning::ignoring bad groq-calls artifact in run $id"
      continue
    fi
    total=$((total + 10#$n))
  fi
done
printf '{"date": "%s", "calls": %d}\n' "$today" "$total" > "$out"
echo "Groq test calls already used today ($today): $total"
