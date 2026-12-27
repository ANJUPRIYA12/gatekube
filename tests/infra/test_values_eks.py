"""values-eks.yaml must only use keys the chart reads (Helm silently ignores unknown keys),
and the rendered names must match what .github/workflows/aws-session.yml assumes."""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

CHART = Path(__file__).resolve().parents[2] / "deploy/helm/gatekube"
WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/aws-session.yml"
# Free-form maps: any key inside them is valid.
OPEN_MAPS = {("config",)}


def _paths(d, prefix=()):
    for k, v in d.items():
        p = (*prefix, k)
        yield p
        if isinstance(v, dict) and p not in OPEN_MAPS:
            yield from _paths(v, p)


def _has(d, path):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return False
        d = d[k]
    return True


@pytest.mark.parametrize(
    "values_file", ["values-eks.yaml", "values-kind.yaml", "values-rollout.yaml"]
)
def test_every_key_exists_in_chart_defaults(values_file):
    defaults = yaml.safe_load((CHART / "values.yaml").read_text())
    override = yaml.safe_load((CHART / values_file).read_text())
    unknown = [".".join(p) for p in _paths(override) if not _has(defaults, p)]
    assert unknown == [], f"{values_file}: keys the chart does not read: {unknown}"


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm not installed")
def test_rendered_names_match_the_aws_workflow():
    out = subprocess.run(
        [
            "helm",
            "template",
            "gatekube",
            str(CHART),
            "-n",
            "gatekube",
            "-f",
            str(CHART / "values-eks.yaml"),
            "--set",
            "image.tag=t",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    docs = [d for d in yaml.safe_load_all(out) if d]
    by_kind = {(d["kind"], d["metadata"]["name"]): d for d in docs}
    env = yaml.safe_load(WORKFLOW.read_text())["env"]

    rollout = by_kind[("Rollout", env["ROLLOUT_NAME"])]
    assert rollout["spec"]["replicas"] == 5
    assert rollout["spec"]["strategy"]["canary"]["steps"][0] == {"setWeight": 20}
    svc_host, svc_port = env["API_SERVICE_URL"].split("//")[1].split(":")
    svc = by_kind[("Service", svc_host.split(".")[0])]
    assert svc["spec"]["ports"][0]["port"] == int(svc_port)
    assert by_kind[("ConfigMap", "gatekube-config")]["data"]["LLM_MODE"] == "recorded"
    assert ("StatefulSet", "gatekube-postgres") in by_kind
    assert not any(d["kind"] == "HorizontalPodAutoscaler" for d in docs)
