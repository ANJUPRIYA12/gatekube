import json

import pytest

from gatekube.answer.graph import Answerer
from gatekube.llm.fake import FakeLLMClient
from gatekube.llm.types import BudgetExhausted, LLMError, LLMUnavailable, RateLimited
from gatekube.settings import Settings
from gatekube.types import Hit
from tests.helpers import sec
from tests.llm.scripted import ScriptedClient

S = Settings(_env_file=None)
SCALE = "StatefulSets > Scaling\n\nUse kubectl scale statefulsets web --replicas=5 to scale."
PODS = "Pods > Intro\n\nPods are the smallest deployable units of computing."
KEYS = {
    "status",
    "version",
    "answer",
    "citations",
    "closest_sections",
    "attempts",
    "check",
    "usage",
    "models",
    "llm",
    "took_ms",
}


class Search:
    def __init__(self, first, widened=None):
        self.first, self.widened = first, widened if widened is not None else first
        self.calls = []

    def __call__(self, query, version, top_n, candidates):
        self.calls.append((top_n, candidates))
        texts = self.first if len(self.calls) == 1 else self.widened
        return [
            Hit(sec(version, anchor=f"a{i}", text=t), 1.0 - i / 10, "rerank")
            for i, t in enumerate(texts)
        ][:top_n]


def checker_ok(req):
    n = req.messages[1][1].split("Statements:\n")[1].split("\n\nSections:")[0].count("\n") + 1
    return json.dumps(
        {"statements": [{"i": i, "supported": True, "reason": "ok"} for i in range(n)]}
    )


def checker_no(req):
    return json.dumps({"statements": [{"i": 0, "supported": False, "reason": "no"}]})


def ask(llm, search, q="How do I scale a StatefulSet?", v="v1.37"):
    return Answerer(S, llm, search).ask(q, v, purpose="tests")


def test_answered_with_fake_matches_contract():
    out = ask(FakeLLMClient(), Search([SCALE, PODS]))
    assert set(out) == KEYS
    assert out["status"] == "answered" and out["attempts"] == 1
    assert out["answer"].startswith("In Kubernetes v1.37,")
    assert out["check"] == {"passed": True, "problems": []}
    c = out["citations"][0]
    assert c["n"] == 1 and c["anchor"] == "a0" and c["url"].startswith("https://v1-37.")
    assert set(c) >= {"n", "url", "page_path", "anchor", "heading_path"}
    assert out["usage"]["calls"] == 2 and out["usage"]["prompt_tokens"] > 0
    assert out["models"] == {"writer": S.writer_model, "checker": S.checker_model}
    assert out["llm"] == "fake"
    assert len(out["closest_sections"]) == 2 and out["took_ms"] >= 0
    json.dumps(out)


def test_insufficient_twice_refuses_after_widening():
    search = Search([PODS])
    llm = ScriptedClient(default="INSUFFICIENT")
    out = ask(llm, search, q="What is the airspeed of a swallow?")
    assert out["status"] == "refused" and out["answer"] is None and out["attempts"] == 2
    assert search.calls == [(S.top_n, S.rerank_candidates), (S.widen_top_n, S.widen_candidates)]
    assert out["closest_sections"] and out["citations"] == []
    assert out["usage"]["calls"] == 2  # two writer calls, no checker


def test_check_fails_then_widen_succeeds():
    llm = ScriptedClient(
        {
            S.writer_model: ["Scale with kubectl [1].", "Scale with kubectl [2]."],
            S.checker_model: [checker_no, checker_ok],
        }
    )
    out = ask(llm, Search([PODS], [PODS, SCALE]))
    assert out["status"] == "answered" and out["attempts"] == 2
    assert out["check"]["passed"] is True
    assert any(p["kind"] == "unsupported" and p["attempt"] == 1 for p in out["check"]["problems"])
    assert out["usage"]["calls"] == 4


def test_check_fails_twice_refuses():
    llm = ScriptedClient({S.checker_model: [checker_no, checker_no]}, default="X [1].")
    out = ask(llm, Search([SCALE]))
    assert out["status"] == "refused" and out["attempts"] == 2 and out["answer"] is None
    assert out["check"]["passed"] is False


def test_deterministic_failure_skips_llm_checker():
    llm = ScriptedClient({S.writer_model: ["No citation here.", "Still none."]})
    out = ask(llm, Search([SCALE]))
    assert out["status"] == "refused"
    assert [r.model for r in llm.calls] == [S.writer_model, S.writer_model]
    kinds = {p["kind"] for p in out["check"]["problems"]}
    assert "missing_citation" in kinds


def test_unknown_citation_number_fails_check():
    llm = ScriptedClient({S.writer_model: ["A [9].", "A [9]."]})
    out = ask(llm, Search([SCALE]))
    assert out["status"] == "refused"
    assert {p["kind"] for p in out["check"]["problems"]} == {"unknown_citation"}


def test_checker_invalid_json_is_a_failed_check():
    llm = ScriptedClient(
        {S.writer_model: ["A [1].", "A [1]."], S.checker_model: ["nonsense", "nonsense"]}
    )
    out = ask(llm, Search([SCALE]))
    assert out["status"] == "refused"
    assert {p["kind"] for p in out["check"]["problems"]} == {"checker_invalid"}


@pytest.mark.parametrize("err", [BudgetExhausted("out"), RateLimited("slow")])
def test_budget_exhausted_returns_sections_without_answer(err):
    llm = ScriptedClient({S.writer_model: [err]})
    out = ask(llm, Search([SCALE, PODS]))
    assert out["status"] == "budget_exhausted" and out["answer"] is None
    assert len(out["closest_sections"]) == 2


def test_checker_budget_exhausted():
    llm = ScriptedClient({S.writer_model: ["A [1]."], S.checker_model: [BudgetExhausted("x")]})
    out = ask(llm, Search([SCALE]))
    assert out["status"] == "budget_exhausted" and out["answer"] is None


@pytest.mark.parametrize("err", [LLMUnavailable("down"), LLMError("400")])
def test_model_error_is_error_status(err):
    out = ask(ScriptedClient({S.writer_model: [err]}), Search([SCALE]))
    assert out["status"] == "error" and out["answer"] is None and out["closest_sections"]


def test_no_hits_refuses_without_calling_the_model():
    llm = ScriptedClient()
    out = ask(llm, Search([]))
    assert out["status"] == "refused" and llm.calls == [] and out["attempts"] == 2


def test_backup_writer_reported_in_models():
    llm = ScriptedClient({S.writer_model: ["A [1]."], S.checker_model: [checker_ok]})

    from gatekube.llm.types import LLMReply

    class WrapModel:
        source = "fake"

        def complete(self, req):
            r = llm.complete(req)
            if req.model == S.writer_model:
                return LLMReply(r.text, 1, 1, S.backup_writer_model, source="fake")
            return r

    out = ask(WrapModel(), Search([SCALE]))
    assert out["models"]["writer"] == S.backup_writer_model


def test_cached_flag():
    from gatekube.llm.client import ManagedClient
    from gatekube.llm.ledger import MemoryBudgetLedger, MemoryReplyCache

    c = ManagedClient(
        FakeLLMClient(), MemoryBudgetLedger({"demo": 9, "tests": 9}), MemoryReplyCache()
    )
    a = ask(c, Search([SCALE]))
    b = ask(c, Search([SCALE]))
    assert a["usage"]["cached"] is False and b["usage"]["cached"] is True
