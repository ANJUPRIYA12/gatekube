import json

import yaml
from typer.testing import CliRunner

from gatekube.cli import app
from tests.gate.test_fullrun import slice_result

runner = CliRunner()


def run(*args):
    r = runner.invoke(app, list(args))
    assert r.exit_code in (0, 3), r.output
    return r


def test_full_run_over_three_days_end_to_end(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "writer.md").write_text("v1")
    qdir = tmp_path / "eval" / "questions"
    qdir.mkdir(parents=True)
    qs = [{"id": f"q{i:03d}", "split": "dev" if i <= 80 else "holdout"} for i in range(1, 101)]
    (qdir / "q.yaml").write_text(yaml.safe_dump(qs))
    state = tmp_path / "state" / "full-run.json"

    for day in range(3):
        ids = (
            run(
                "full-run",
                "plan",
                "--state",
                str(state),
                "--max-questions",
                "30",
                "--git-sha",
                "abc",
            )
            .output.strip()
            .split(",")
        )
        assert "q081" not in ids  # holdout never runs
        res = tmp_path / f"r{day}.json"
        res.write_text(json.dumps(slice_result(ids)))
        run(
            "full-run",
            "record",
            "--state",
            str(state),
            "--ids",
            ",".join(ids),
            "--result",
            str(res),
        )
        status = run("full-run", "status", "--state", str(state)).output.strip()
        assert status == ("complete=true" if day == 2 else "complete=false")

    out = tmp_path / "answer-full.json"
    run("full-run", "merge", "--state", str(state), "--out", str(out))
    merged = json.loads(out.read_text())
    assert len(merged["question_ids"]) == 80 and merged["merge"]["slices"] == 3


def test_code_change_restarts_the_run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "writer.md").write_text("v1")
    qdir = tmp_path / "eval" / "questions"
    qdir.mkdir(parents=True)
    (qdir / "q.yaml").write_text(
        yaml.safe_dump([{"id": f"q{i:03d}", "split": "dev"} for i in range(1, 11)])
    )
    state = tmp_path / "s" / "full-run.json"
    ids = run(
        "full-run", "plan", "--state", str(state), "--max-questions", "5", "--git-sha", "a"
    ).output.strip()
    res = tmp_path / "r.json"
    res.write_text(json.dumps(slice_result(ids.split(","))))
    run("full-run", "record", "--state", str(state), "--ids", ids, "--result", str(res))
    assert (
        run(
            "full-run", "plan", "--state", str(state), "--max-questions", "5", "--git-sha", "a"
        ).output.strip()
        == "q006,q007,q008,q009,q010"
    )
    (tmp_path / "prompts" / "writer.md").write_text("v2")  # prompt changed mid-run
    r = run("full-run", "plan", "--state", str(state), "--max-questions", "5", "--git-sha", "b")
    assert r.output.strip().endswith("q001,q002,q003,q004,q005")
    assert not list(state.parent.glob("slice-*.json"))


def test_merge_incomplete_exits_3(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state = tmp_path / "full-run.json"
    state.write_text(
        json.dumps(
            {
                "question_ids": ["q001"],
                "slices": [],
                "git_sha": "a",
                "started_at": "t",
                "code_fingerprint": "x",
            }
        )
    )
    r = runner.invoke(app, ["full-run", "merge", "--state", str(state), "--out", "o.json"])
    assert r.exit_code == 3


def test_budget_cli(tmp_path):
    ledger = tmp_path / "ledger.json"
    assert run("budget", "remaining", "--ledger", str(ledger), "--cap", "60").output.strip() == "60"
    res = tmp_path / "r.json"
    res.write_text(json.dumps(slice_result([f"q{i:03d}" for i in range(1, 21)])))
    run("budget", "charge", "--ledger", str(ledger), "--result", str(res))
    assert run("budget", "remaining", "--ledger", str(ledger), "--cap", "60").output.strip() == "20"
