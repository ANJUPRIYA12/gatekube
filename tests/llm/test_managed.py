import pytest
from pydantic import SecretStr

from gatekube.llm.client import FallbackClient, ManagedClient, get_llm_client
from gatekube.llm.fake import FakeLLMClient
from gatekube.llm.groq import GroqClient
from gatekube.llm.ledger import MemoryBudgetLedger, MemoryReplyCache
from gatekube.llm.recorded import RecordedLLMClient, RecordingClient
from gatekube.llm.types import (
    BudgetExhausted,
    LLMError,
    LLMRequest,
    LLMUnavailable,
    RateLimited,
)
from gatekube.settings import Settings
from tests.llm.scripted import ScriptedClient


def req(model="w", purpose="tests", u="q"):
    return LLMRequest.chat(model, "s", u, max_tokens=10, purpose=purpose)


def managed(limits=None, inner=None):
    inner = inner or ScriptedClient()
    led = MemoryBudgetLedger(limits or {"demo": 1, "tests": 2})
    return ManagedClient(inner, led, MemoryReplyCache()), inner, led


def test_cache_hit_costs_no_budget_and_no_call():
    c, inner, led = managed()
    a = c.complete(req())
    b = c.complete(req())
    assert a.cached is False and b.cached is True and b.text == a.text
    assert len(inner.calls) == 1 and led.used("w", "tests") == 1


def test_budget_exhausted_makes_no_call():
    c, inner, _ = managed({"demo": 1, "tests": 1})
    c.complete(req(u="1"))
    with pytest.raises(BudgetExhausted):
        c.complete(req(u="2"))
    assert len(inner.calls) == 1


def test_cached_reply_served_even_when_budget_exhausted():
    c, inner, _ = managed({"demo": 1, "tests": 1})
    c.complete(req(u="1"))
    assert c.complete(req(u="1")).cached


def test_purposes_are_separate():
    c, _, _ = managed({"demo": 1, "tests": 1})
    c.complete(req(u="1", purpose="demo"))
    c.complete(req(u="2", purpose="tests"))
    with pytest.raises(BudgetExhausted):
        c.complete(req(u="3", purpose="demo"))


@pytest.mark.parametrize("err", [RateLimited("x"), LLMUnavailable("x"), BudgetExhausted("x")])
def test_fallback_to_backup_writer(err):
    inner = ScriptedClient({"w": [err]})
    c = FallbackClient(inner, primary="w", backup="b", backup_effort="none")
    r = c.complete(req("w"))
    assert r.model == "b"
    assert [x.model for x in inner.calls] == ["w", "b"]
    assert inner.calls[1].reasoning_effort == "none"


def test_no_fallback_for_other_models_or_plain_errors():
    inner = ScriptedClient({"c": [RateLimited("x")], "w": [LLMError("bad request")]})
    c = FallbackClient(inner, primary="w", backup="b", backup_effort=None)
    with pytest.raises(RateLimited):
        c.complete(req("c"))
    with pytest.raises(LLMError):
        c.complete(req("w"))


def test_backup_failure_propagates():
    inner = ScriptedClient({"w": [RateLimited("x")], "b": [BudgetExhausted("y")]})
    c = FallbackClient(inner, primary="w", backup="b", backup_effort=None)
    with pytest.raises(BudgetExhausted):
        c.complete(req("w"))


def _base(client):
    while hasattr(client, "inner"):
        client = client.inner
    return client


def test_factory_no_key_is_fake(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    c = get_llm_client(Settings(_env_file=None))
    assert c.source == "fake" and isinstance(_base(c), FakeLLMClient)


def test_factory_key_is_groq_managed():
    s = Settings(_env_file=None, groq_api_key=SecretStr("gsk_x"))
    c = get_llm_client(s)
    assert c.source == "groq"
    assert isinstance(_base(c), GroqClient)
    chain, x = [], c
    while hasattr(x, "inner"):
        chain.append(type(x).__name__)
        x = x.inner
    assert "ManagedClient" in chain and "FallbackClient" in chain


def test_factory_forced_fake_even_with_key():
    s = Settings(_env_file=None, groq_api_key=SecretStr("gsk_x"), llm_mode="fake")
    assert get_llm_client(s).source == "fake"


def test_factory_groq_without_key_errors(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        get_llm_client(Settings(_env_file=None, llm_mode="groq"))


def test_factory_recorded(tmp_path):
    p = tmp_path / "r.jsonl"
    RecordingClient(FakeLLMClient(), p).complete(req())
    c = get_llm_client(Settings(_env_file=None, llm_mode="recorded", llm_record_path=str(p)))
    assert c.source == "recorded" and isinstance(_base(c), RecordedLLMClient)
    assert c.complete(req()).source == "recorded"


def test_factory_record_mode_wraps(tmp_path):
    p = tmp_path / "r.jsonl"
    s = Settings(_env_file=None, llm_mode="fake", llm_record=True, llm_record_path=str(p))
    get_llm_client(s).complete(req())
    assert p.read_text().count("\n") == 1


def test_bad_mode():
    with pytest.raises(ValueError):
        get_llm_client(Settings(_env_file=None, llm_mode="nope"))
