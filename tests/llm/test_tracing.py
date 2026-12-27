from contextlib import contextmanager

from gatekube.llm.fake import FakeLLMClient
from gatekube.llm.tracing import TracingClient, maybe_trace
from gatekube.llm.types import LLMRequest


def test_no_settings_is_noop(monkeypatch):
    from gatekube.settings import Settings

    for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST"):
        monkeypatch.delenv(k, raising=False)
    c = FakeLLMClient()
    assert maybe_trace(c, Settings(_env_file=None)) is c
    partial = Settings(_env_file=None, langfuse_public_key="pk", langfuse_host="http://x")
    assert maybe_trace(c, partial) is c


def test_all_settings_wrap(monkeypatch):
    import sys
    import types

    from gatekube.settings import Settings

    made = {}

    class LF:
        def __init__(self, **kw):
            made.update(kw)

    monkeypatch.setitem(sys.modules, "langfuse", types.SimpleNamespace(Langfuse=LF))
    s = Settings(
        _env_file=None,
        langfuse_public_key="pk",
        langfuse_secret_key="sk",
        langfuse_host="http://lf",
    )
    c = maybe_trace(FakeLLMClient(), s)
    assert isinstance(c, TracingClient) and made["secret_key"] == "sk"
    assert "sk" not in repr(s.langfuse_secret_key)


class FakeGen:
    def __init__(self, log):
        self.log = log

    def update(self, **kw):
        self.log.append(("update", kw))


class FakeLangfuse:
    def __init__(self):
        self.log = []

    @contextmanager
    def start_as_current_observation(self, **kw):
        self.log.append(("start", kw))
        yield FakeGen(self.log)


def test_traces_generation_with_usage():
    lf = FakeLangfuse()
    c = TracingClient(FakeLLMClient(), lf)
    r = c.complete(LLMRequest.chat("m", "s", "Question: x", max_tokens=5, purpose="demo"))
    start, update = lf.log
    assert start[1]["as_type"] == "generation" and start[1]["model"] == "m"
    assert update[1]["output"] == r.text
    assert update[1]["usage_details"] == {"input": r.prompt_tokens, "output": r.completion_tokens}
    assert c.source == "fake"


def test_tracing_failure_never_breaks_the_call():
    class Broken:
        def start_as_current_observation(self, **kw):
            raise RuntimeError("langfuse down")

    r = TracingClient(FakeLLMClient(), Broken()).complete(
        LLMRequest.chat("m", "s", "u", max_tokens=5)
    )
    assert r.text
