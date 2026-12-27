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
runs=$(gh api -X GET "repos/${GITHUB_REPOSITORY}/actions/runs" \
  -f created=">=${today}" -f per_page=100 --paginate \
  --jq ".workflow_runs[] | select(.id != ${GITHUB_RUN_ID}) | .id")
for id in $runs; do
  if gh run download "$id" -n groq-calls -D "$tmp/$id" >/dev/null 2>&1; then
    n=$(jq -r --arg d "$today" 'if .date == $d then .calls else 0 end' "$tmp/$id/groq-calls.json")
    total=$((total + n))
  fi
done
printf '{"date": "%s", "calls": %d}\n' "$today" "$total" > "$out"
echo "Groq test calls already used today ($today): $total"
