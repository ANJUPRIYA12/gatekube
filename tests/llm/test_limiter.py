import pytest

from gatekube.llm.limiter import RateLimiter
from gatekube.llm.types import RateLimited


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def lim(rpm=10, tpm=8000, max_wait=90.0):
    c = Clock()
    return RateLimiter(rpm=rpm, tpm=tpm, max_wait_s=max_wait, clock=c.now, sleep=c.sleep), c


def test_under_limits_no_wait():
    l, c = lim()
    for _ in range(10):
        l.acquire("m", 500)
    assert c.slept == []


def test_eleventh_request_waits_for_window():
    l, c = lim()
    for _ in range(10):
        l.acquire("m", 100)
    l.acquire("m", 100)
    assert sum(c.slept) == pytest.approx(60.0, abs=0.01)


def test_models_are_independent():
    l, c = lim(rpm=1)
    l.acquire("a", 10)
    l.acquire("b", 10)
    assert c.slept == []


def test_tokens_per_minute_waits():
    l, c = lim(tpm=4000)
    l.acquire("m", 2000)
    c.t += 10
    l.acquire("m", 2000)
    l.acquire("m", 2000)  # must wait until the first 2000 leave the window
    assert sum(c.slept) == pytest.approx(50.0, abs=0.01)


def test_wait_longer_than_max_raises():
    l, c = lim(rpm=1, max_wait=5)
    l.acquire("m", 10)
    with pytest.raises(RateLimited):
        l.acquire("m", 10)
    assert c.slept == []


def test_request_bigger_than_tpm_raises():
    l, _ = lim(tpm=1000)
    with pytest.raises(RateLimited):
        l.acquire("m", 5000)


def test_record_actual_tokens_replaces_estimate():
    l, c = lim(tpm=4000)
    ticket = l.acquire("m", 3000)
    l.record("m", ticket, actual_tokens=500)
    l.acquire("m", 3000)  # 500 + 3000 <= 4000, no wait
    assert c.slept == []


def test_headers_remaining_tokens_zero_waits_for_reset():
    l, c = lim()
    l.update_from_headers("m", {"x-ratelimit-remaining-tokens": "0",
                                "x-ratelimit-reset-tokens": "7.5s"})
    l.acquire("m", 100)
    assert sum(c.slept) == pytest.approx(7.5)


def test_headers_remaining_requests_zero_long_reset_raises():
    l, c = lim()
    l.update_from_headers("m", {"x-ratelimit-remaining-requests": "0",
                                "x-ratelimit-reset-requests": "2h"})
    with pytest.raises(RateLimited):
        l.acquire("m", 100)


def test_retry_after_blocks_model():
    l, c = lim()
    l.block("m", 3.0)
    l.acquire("m", 10)
    assert sum(c.slept) == pytest.approx(3.0)
