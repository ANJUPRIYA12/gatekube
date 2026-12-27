import pytest

from gatekube.answer.citations import split_statements
from gatekube.answer.prompts import (
    CheckerParseError,
    build_checker_request,
    build_writer_request,
    fit_texts,
    load_prompt,
    parse_checker,
)
from gatekube.llm.types import estimate_tokens
from gatekube.settings import Settings
from tests.helpers import sec


def S(**kw):
    return Settings(_env_file=None, **kw)


def test_fit_texts_short_untouched_long_trimmed():
    texts = ["short", "x" * 10_000, "y" * 10_000]
    out = fit_texts(texts, budget_tokens=1000)
    assert out[0] == "short"
    assert sum(estimate_tokens(t) for t in out) <= 1000
    # the leftover from the short text is shared by the long ones, equally
    assert abs(len(out[1]) - len(out[2])) <= 5


def test_fit_texts_zero_budget():
    assert fit_texts(["abc"], 0) == ["…"] or fit_texts(["abc"], 0) == [""]


def test_load_prompt_resolves_from_repo_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # cwd without prompts/: falls back to the package's repo root
    assert "INSUFFICIENT" in load_prompt("prompts/writer.md")


def test_writer_request_fits_target_and_numbers_sections():
    s = S()
    secs = [sec("v1.37", anchor=f"a{i}", text="word " * 3000) for i in range(5)]
    req = build_writer_request(s, "How do I scale?", "v1.37", secs, purpose="demo")
    assert req.model == s.writer_model and req.purpose == "demo"
    assert req.max_tokens == s.writer_max_tokens
    assert req.reasoning_effort == s.writer_reasoning_effort
    user = req.messages[1][1]
    assert "v1.37" in user and "How do I scale?" in user
    for n in range(1, 6):
        assert f"[{n}]" in user
    assert req.estimated_tokens() <= s.llm_target_tokens_per_call


def test_writer_request_model_override():
    s = S()
    req = build_writer_request(s, "q", "v1.38", [sec("v1.38")], model=s.backup_writer_model)
    assert req.model == s.backup_writer_model
    assert req.reasoning_effort == s.backup_reasoning_effort


def test_checker_request_includes_only_cited_sections():
    s = S()
    secs = [
        sec("v1.37", anchor="a", text="alpha text"),
        sec("v1.37", anchor="b", text="beta"),
        sec("v1.37", anchor="c", text="gamma words"),
    ]
    st = split_statements("Alpha [1]. Gamma [3].")
    req = build_checker_request(s, "v1.37", st, secs)
    user = req.messages[1][1]
    assert "alpha text" in user and "gamma words" in user and "beta" not in user
    assert "0." in user and "1." in user
    assert req.model == s.checker_model
    assert req.estimated_tokens() <= s.llm_target_tokens_per_call


def test_parse_checker_ok_with_noise():
    txt = (
        'Sure:\n```json\n{"statements":[{"i":0,"supported":true,"reason":"ok"},'
        '{"i":1,"supported":false,"reason":"no"}]}\n```'
    )
    got = parse_checker(txt, 2)
    assert [g["supported"] for g in got] == [True, False]


@pytest.mark.parametrize(
    "txt",
    [
        "not json",
        '{"statements":[{"i":0,"supported":true}]}',
        '{"statements":[{"i":0,"supported":"yes"},{"i":1,"supported":true}]}',
    ],
)
def test_parse_checker_rejects(txt):
    with pytest.raises(CheckerParseError):
        parse_checker(txt, 2)
