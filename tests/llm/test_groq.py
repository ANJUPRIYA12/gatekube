import json
import logging

import httpx
import pytest
from pydantic import SecretStr

from gatekube.llm.groq import GroqClient
from gatekube.llm.limiter import RateLimiter
from gatekube.llm.types import LLMError, LLMRequest, LLMUnavailable, RateLimited

KEY = "gsk_TEST_secret_value_0123456789"


def ok_body(text="hello [1].", p=50, c=7, model="openai/gpt-oss-120b"):
    return {
        "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": p, "completion_tokens": c, "total_tokens": p + c},
        "model": model,
    }


RL = {
    "x-ratelimit-limit-requests": "1000",
    "x-ratelimit-remaining-requests": "999",
    "x-ratelimit-limit-tokens": "8000",
    "x-ratelimit-remaining-tokens": "7000",
    "x-ratelimit-reset-requests": "1m26s",
    "x-ratelimit-reset-tokens": "7.5s",
}


def make(handler, **kw):
    slept = []
    kw.setdefault("max_retries", 3)
    kw.setdefault("max_wait_s", 90.0)
    c = GroqClient(
        api_key=SecretStr(KEY),
        base_url="https://api.groq.test/openai/v1",
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=slept.append,
        **kw,
    )
    return c, slept


def req(model="openai/gpt-oss-120b", effort="low"):
    return LLMRequest.chat(model, "sys", "user q", max_tokens=300, reasoning_effort=effort)


def test_success_sends_openai_shape_and_reads_usage():
    seen = {}

    def h(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=ok_body(), headers={**RL, "set-cookie": "x"})

    c, _ = make(h)
    r = c.complete(req())
    assert seen["url"] == "https://api.groq.test/openai/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"
    b = seen["body"]
    assert b["model"] == "openai/gpt-oss-120b"
    assert b["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "user q"},
    ]
    assert b["max_completion_tokens"] == 300 and b["temperature"] == 0.0
    assert b["reasoning_effort"] == "low"
    assert b["include_reasoning"] is False  # gpt-oss: don't ship the hidden reasoning back
    assert r.text == "hello [1]." and r.prompt_tokens == 50 and r.completion_tokens == 7
    assert r.source == "groq" and r.cached is False
    assert r.headers["x-ratelimit-remaining-tokens"] == "7000"
    assert "set-cookie" not in r.headers


def test_non_gpt_oss_model_gets_no_include_reasoning():
    seen = {}

    def h(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=ok_body())

    c, _ = make(h)
    c.complete(req(model="qwen/qwen3.8-27b", effort="none"))
    assert "include_reasoning" not in seen["body"]
    assert seen["body"]["reasoning_effort"] == "none"


def test_no_effort_no_param():
    seen = {}

    def h(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=ok_body())

    c, _ = make(h)
    c.complete(req(effort=None))
    assert "reasoning_effort" not in seen["body"]


def test_429_obeys_retry_after_then_succeeds():
    calls = []

    def h(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(429, headers={"retry-after": "4"}, json={"error": {}})
        return httpx.Response(200, json=ok_body())

    c, slept = make(h)
    assert c.complete(req()).text
    assert slept == [4.0, 4.0]


def test_429_bounded_then_rate_limited():
    def h(request):
        return httpx.Response(429, headers={"retry-after": "1"})

    c, slept = make(h, max_retries=2)
    with pytest.raises(RateLimited):
        c.complete(req())
    assert slept == [1.0, 1.0]


def test_429_retry_after_too_long_fails_fast():
    def h(request):
        return httpx.Response(429, headers={"retry-after": "3600"})

    c, slept = make(h)
    with pytest.raises(RateLimited) as e:
        c.complete(req())
    assert slept == [] and e.value.retry_after_s == 3600


def test_5xx_retried_then_unavailable():
    def h(request):
        return httpx.Response(503, text="over capacity")

    c, slept = make(h, max_retries=2)
    with pytest.raises(LLMUnavailable):
        c.complete(req())
    assert len(slept) == 2


def test_404_model_unavailable_no_retry():
    n = []

    def h(request):
        n.append(1)
        return httpx.Response(404, json={"error": {"message": "model not found"}})

    c, _ = make(h)
    with pytest.raises(LLMUnavailable):
        c.complete(req())
    assert len(n) == 1


def test_400_is_llm_error():
    c, _ = make(lambda r: httpx.Response(400, json={"error": {"message": "bad param"}}))
    with pytest.raises(LLMError) as e:
        c.complete(req())
    assert not isinstance(e.value, (RateLimited, LLMUnavailable))
    assert "bad param" in str(e.value)


def test_limiter_learns_from_headers():
    t = {"now": 0.0}
    slept = []
    lim = RateLimiter(10, 8000, clock=lambda: t["now"], sleep=slept.append)
    hdr = {**RL, "x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "5s"}
    c, _ = make(lambda r: httpx.Response(200, json=ok_body(), headers=hdr), limiter=lim)
    c.complete(req())
    lim.max_wait_s = 1  # provider said 0 tokens left for 5 s: the next call must not start
    with pytest.raises(RateLimited):
        c.complete(req())


def test_null_content_is_empty_text():
    body = ok_body()
    body["choices"][0]["message"]["content"] = None
    c, _ = make(lambda r: httpx.Response(200, json=body))
    assert c.complete(req()).text == ""


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(200, json=ok_body()),
        lambda r: httpx.Response(429, headers={"retry-after": "1"}),
        lambda r: httpx.Response(401, json={"error": {"message": f"Invalid API Key {KEY}"}}),
        lambda r: httpx.Response(500, text=f"boom {KEY}"),
        lambda r: (_ for _ in ()).throw(httpx.ConnectError(f"cannot connect {KEY}", request=r)),
    ],
)
def test_key_never_leaks(handler, caplog):
    caplog.set_level(logging.DEBUG)
    c, _ = make(handler, max_retries=1)
    text = repr(c) + str(c)
    try:
        r = c.complete(req())
        text += repr(r)
    except Exception as e:  # noqa: BLE001
        text += str(e) + repr(e) + repr(e.__cause__) + repr(e.__context__)
    text += caplog.text
    assert KEY not in text
    assert KEY[-8:] not in text
