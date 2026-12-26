import pytest

from gatekube.llm.types import LLMRequest, parse_duration, rate_headers


def req(**kw):
    base = dict(model="m", system="s", user="u", max_tokens=100)
    base.update(kw)
    return LLMRequest.chat(**base)


def test_cache_key_stable_and_sensitive():
    assert req().cache_key() == req().cache_key()
    assert req().cache_key() != req(user="u2").cache_key()
    assert req().cache_key() != req(model="m2").cache_key()
    assert req().cache_key() != req(max_tokens=101).cache_key()
    assert req().cache_key() != req(reasoning_effort="low").cache_key()


def test_cache_key_ignores_purpose():
    assert req(purpose="demo").cache_key() == req(purpose="tests").cache_key()


def test_bad_purpose():
    with pytest.raises(ValueError):
        req(purpose="prod")


@pytest.mark.parametrize(
    "v,exp",
    [
        ("2", 2.0),
        ("7.66s", 7.66),
        ("2m59.5s", 179.5),
        ("120ms", 0.12),
        ("1h", 3600),
        (None, None),
        ("junk", None),
    ],
)
def test_parse_duration(v, exp):
    got = parse_duration(v)
    assert got == pytest.approx(exp) if exp is not None else got is None


def test_rate_headers_drop_everything_else():
    h = {
        "authorization": "Bearer x",
        "set-cookie": "c",
        "x-ratelimit-remaining-tokens": "10",
        "retry-after": "3",
    }
    assert rate_headers(h) == {"x-ratelimit-remaining-tokens": "10", "retry-after": "3"}
