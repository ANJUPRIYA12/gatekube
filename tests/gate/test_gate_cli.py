import json
import shutil
from pathlib import Path

import yaml
from typer.testing import CliRunner

from gatekube.cli import app

FIX = Path(__file__).parent / "fixtures"
runner = CliRunner()


def test_gate_cli_blocks_worse_prompt_with_exit_1(tmp_path):
    summary = tmp_path / "summary.md"
    r = runner.invoke(
        app,
        [
            "gate",
            "--candidate",
            str(FIX / "answer_worse_prompt_groq.json"),
            "--baseline",
            str(FIX / "answer_baseline_groq.json"),
            "--summary",
            str(summary),
        ],
    )
    assert r.exit_code == 1, r.output
    assert "BLOCK" in r.output and "citation_valid_rate" in r.output
    assert "| metric |" in summary.read_text()


def test_gate_cli_pass_exit_0():
    f = str(FIX / "answer_baseline_groq.json")
    r = runner.invoke(app, ["gate", "--candidate", f, "--baseline", f])
    assert r.exit_code == 0, r.output
    assert "PASS" in r.output


def test_gate_cli_fake_vs_groq_exit_2(tmp_path):
    cand = json.loads((FIX / "answer_baseline_groq.json").read_text())
    cand["llm"] = "fake"
    p = tmp_path / "c.json"
    p.write_text(json.dumps(cand))
    r = runner.invoke(
        app, ["gate", "--candidate", str(p), "--baseline", str(FIX / "answer_baseline_groq.json")]
    )
    assert r.exit_code == 2
    assert "NOT A QUALITY RESULT" in r.output


def test_gate_questions_cli(tmp_path):
    qdir = tmp_path / "q"
    qdir.mkdir()
    qs = [{"id": f"q{i:03d}", "kind": "ordinary", "split": "dev"} for i in range(1, 4)]
    (qdir / "a.yaml").write_text(yaml.safe_dump(qs))
    cfg = tmp_path / "gate.yaml"
    shutil.copy(Path(__file__).parents[2] / "config" / "gate.yaml", cfg)
    c = yaml.safe_load(cfg.read_text())
    c["answer_gate"]["select"] = {"ordinary": 2}
    cfg.write_text(yaml.safe_dump(c))
    r = runner.invoke(
        app, ["gate-questions", "--questions", str(qdir), "--config", str(cfg), "--sep", ","]
    )
    assert r.exit_code == 0, r.output
    assert r.output.strip() == "q001,q002"
