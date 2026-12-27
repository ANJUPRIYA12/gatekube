"""Behaviour of scripts/aws-leftovers.sh against a fake `aws` CLI (no network, no AWS account).

The fake CLI answers from a scenario dict and logs every call, so we can check what the script
would report and, above all, what it would DELETE.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "aws-leftovers.sh"

FAKE_AWS = """#!{python}
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_AWS_LOG"], "a") as f:
    f.write(" ".join(args) + "\\n")
sc = json.load(open(os.environ["FAKE_AWS_SCENARIO"]))
region = args[args.index("--region") + 1] if "--region" in args else ""
name = args[args.index("--name") + 1] if "--name" in args else ""
key = " ".join(args[:2])
for k in (f"{{key}}@{{region}}#{{name}}", f"{{key}}@{{region}}", key):
    if k in sc:
        print(sc[k])
        break
"""

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("jq") is None, reason="needs bash and jq"
)


def run(tmp_path: Path, scenario: dict, *args: str) -> tuple[int, str, list[str]]:
    fake = tmp_path / "bin" / "aws"
    fake.parent.mkdir(exist_ok=True)
    fake.write_text(FAKE_AWS.format(python=sys.executable))
    fake.chmod(0o755)
    (tmp_path / "scenario.json").write_text(json.dumps(scenario))
    log = tmp_path / "calls.log"
    env = {
        **os.environ,
        "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}",
        "FAKE_AWS_SCENARIO": str(tmp_path / "scenario.json"),
        "FAKE_AWS_LOG": str(log),
    }
    env.pop("TF_STATE_BUCKET", None)
    p = subprocess.run(
        ["bash", str(SCRIPT), *args], env=env, cwd=tmp_path, capture_output=True, text=True
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return p.returncode, p.stdout + p.stderr, calls


LOGGED_IN = {"sts get-caller-identity": "123456789012"}
BOTH_REGIONS_ON = {**LOGGED_IN, "ec2 describe-regions": "opted-in"}


def test_clean_account_passes(tmp_path):
    code, out, calls = run(tmp_path, BOTH_REGIONS_ON)
    assert code == 0, out
    assert "nothing billable" in out
    assert not [c for c in calls if " delete-" in f" {c}"]


def test_any_instance_fails_loudly(tmp_path):
    sc = {**BOTH_REGIONS_ON, "ec2 describe-instances@ap-south-1": "i-123\tt3.micro\trunning\tNone"}
    code, out, calls = run(tmp_path, sc)
    assert code == 1
    assert "LEFTOVER: EC2 i-123" in out


def test_region_not_enabled_is_skipped(tmp_path):
    sc = {**LOGGED_IN, "ec2 describe-regions": "not-opted-in"}
    code, out, calls = run(tmp_path, sc)
    assert code == 0, out
    assert "not enabled" in out
    assert not [c for c in calls if c.startswith("eks ")]


def tags(sid: str, expires: str) -> str:
    return json.dumps({"project": "gatekube", "session-id": sid, "session-expires-at": expires})


def test_destroy_expired_deletes_only_expired_gatekube_cluster(tmp_path):
    sc = {
        **BOTH_REGIONS_ON,
        "eks list-clusters@ap-south-2": "gatekube-s-111\tgatekube-s-222\tsomeone-else",
        "eks describe-cluster@ap-south-2#gatekube-s-111": tags("111", "2020-01-01T00:00:00Z"),
        "eks describe-cluster@ap-south-2#gatekube-s-222": tags("222", "2999-01-01T00:00:00Z"),
        "eks describe-cluster@ap-south-2#someone-else": json.dumps({"team": "x"}),
        "eks list-nodegroups@ap-south-2": "gatekube-s-111-ng",
    }
    code, out, calls = run(tmp_path, sc, "--destroy-expired")
    assert code == 1  # something was left over: fail loudly even though it was cleaned
    deletes = [c for c in calls if " delete-" in f" {c}"]
    assert any("delete-cluster" in c and "gatekube-s-111" in c for c in deletes)
    assert not any("gatekube-s-222" in c for c in deletes), "active session must not be destroyed"
    assert not any("someone-else" in c for c in deletes), "non-gatekube resources are never touched"
    assert "active session: cluster gatekube-s-222" in out
    assert "not gatekube; NOT touched" in out


def test_report_mode_never_deletes(tmp_path):
    sc = {
        **BOTH_REGIONS_ON,
        "eks list-clusters@ap-south-1": "gatekube-s-9",
        "eks describe-cluster@ap-south-1#gatekube-s-9": tags("9", "2020-01-01T00:00:00Z"),
    }
    code, out, calls = run(tmp_path, sc)
    assert code == 1
    assert "EXPIRED" in out
    assert not [c for c in calls if " delete-" in f" {c}"]


def test_active_session_nodes_are_expected_but_strays_are_flagged(tmp_path):
    sc = {
        **BOTH_REGIONS_ON,
        "eks list-clusters@ap-south-2": "gatekube-s-5",
        "eks describe-cluster@ap-south-2#gatekube-s-5": tags("5", "2999-01-01T00:00:00Z"),
        "ec2 describe-instances@ap-south-2": (
            "i-a\tm7i-flex.large\trunning\tgatekube\t5\ni-b\tm7i-flex.large\trunning\tgatekube\t4"
        ),
        "ec2 describe-volumes@ap-south-2": "vol-a\t30\tin-use\t5",
    }
    code, out, calls = run(tmp_path, sc)
    assert code == 1
    assert "active session node i-a" in out
    assert "LEFTOVER: EC2 i-b" in out
    assert "LEFTOVER: EBS" not in out


def test_active_session_alone_is_not_a_leftover(tmp_path):
    sc = {
        **BOTH_REGIONS_ON,
        "eks list-clusters@ap-south-1": "gatekube-s-6",
        "eks describe-cluster@ap-south-1#gatekube-s-6": tags("6", "2999-01-01T00:00:00Z"),
        "ec2 describe-instances@ap-south-1": "i-c\tm7i-flex.large\trunning\tgatekube\t6",
        "ec2 describe-vpcs@ap-south-1": "vpc-1\t6",
    }
    code, out, _ = run(tmp_path, sc)
    assert code == 0, out


def test_failed_login_is_an_error_not_a_clean_report(tmp_path):
    """Security review F-09: broken credentials must not read as "nothing billable"."""
    code, out, _ = run(tmp_path, {"ec2 describe-regions": "opted-in"})
    assert code == 3
    assert "nothing billable" not in out


def test_unknown_region_state_is_an_error(tmp_path):
    code, out, _ = run(tmp_path, {**LOGGED_IN})  # describe-regions answers nothing
    assert code == 1
    assert "could not check region" in out
