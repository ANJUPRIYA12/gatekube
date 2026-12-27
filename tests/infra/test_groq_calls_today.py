"""scripts/groq_calls_today.sh must never execute artifact content (security review F-02) and
must only count runs of this repository's Groq workflows."""

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FAKE_GH = r"""#!/usr/bin/env bash
# fake gh: "api" prints run ids after applying the script's --jq filter to RUNS_JSON;
# "run download <id> -n groq-calls -D dir" writes ARTIFACT_<id>.
if [ "$1" = api ]; then
  jqf=""; while [ $# -gt 0 ]; do [ "$1" = --jq ] && jqf="$2"; shift; done
  jq -r "$jqf" "$RUNS_JSON"; exit 0
fi
if [ "$1" = run ] && [ "$2" = download ]; then
  id="$3"; dir="${@: -1}"; src="$ART_DIR/$id.json"
  [ -f "$src" ] || exit 1; mkdir -p "$dir"; cp "$src" "$dir/groq-calls.json"; exit 0
fi
exit 2
"""


def run(tmp_path, runs, artifacts):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(FAKE_GH)
    (bin_dir / "gh").chmod(0o755)
    art = tmp_path / "art"
    art.mkdir()
    for rid, content in artifacts.items():
        (art / f"{rid}.json").write_text(json.dumps(content))
    runs_json = tmp_path / "runs.json"
    runs_json.write_text(json.dumps({"workflow_runs": runs}))
    out = tmp_path / "ledger.json"
    today = subprocess.run(["date", "-u", "+%F"], capture_output=True, text=True).stdout.strip()
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "RUNS_JSON": str(runs_json),
        "ART_DIR": str(art),
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_RUN_ID": "1",
    }
    p = subprocess.run(
        [str(ROOT / "scripts/groq_calls_today.sh"), str(out)],
        env=env,
        capture_output=True,
        text=True,
    )
    return p, out, today


def _run(rid, repo="o/r", path=".github/workflows/answer-gate.yml"):
    return {"id": rid, "head_repository": {"full_name": repo}, "path": path}


def test_counts_only_this_repos_groq_workflows(tmp_path):
    today = subprocess.run(["date", "-u", "+%F"], capture_output=True, text=True).stdout.strip()
    marker = tmp_path / "pwned"
    p, out, _ = run(
        tmp_path,
        [
            _run(2),  # counted
            _run(3, path=".github/workflows/full-eval.yml"),  # counted
            _run(4, repo="evil/fork"),  # fork PR: ignored
            _run(5, path=".github/workflows/ci.yml"),  # not a Groq workflow: ignored
            _run(6),  # hostile value: ignored
            _run(7),  # absurd value: ignored
        ],
        {
            2: {"date": today, "calls": 4},
            3: {"date": today, "calls": 2},
            4: {"date": today, "calls": 999},
            5: {"date": today, "calls": 999},
            6: {"date": today, "calls": f"a[$(touch {marker})]"},
            7: {"date": today, "calls": 10**9},
        },
    )
    assert p.returncode == 0, p.stderr
    assert json.loads(out.read_text()) == {"date": today, "calls": 6}
    assert not marker.exists()
