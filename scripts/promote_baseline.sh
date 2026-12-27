#!/usr/bin/env bash
# Promote a REAL result measured on main to eval/baselines/live-<kind>.json.
# Refuses fake/recorded results, fixtures, other commits and other branches.
# Usage: scripts/promote_baseline.sh <result.json>
set -euo pipefail
if [ $# -ne 1 ]; then echo "usage: $0 <result.json>" >&2; exit 64; fi
exec uv run gatekube promote-baseline "$1" --dest eval/baselines
