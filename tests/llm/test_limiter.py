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
    rl, c = lim()
    for _ in range(10):
        rl.acquire("m", 500)
    assert c.slept == []


def test_eleventh_request_waits_for_window():
    rl, c = lim()
    for _ in range(10):
        rl.acquire("m", 100)
    rl.acquire("m", 100)
    assert sum(c.slept) == pytest.approx(60.0, abs=0.01)


def test_models_are_independent():
    rl, c = lim(rpm=1)
    rl.acquire("a", 10)
    rl.acquire("b", 10)
    assert c.slept == []


def test_tokens_per_minute_waits():
    rl, c = lim(tpm=4000)
    rl.acquire("m", 2000)
    c.t += 10
    rl.acquire("m", 2000)
    rl.acquire("m", 2000)  # must wait until the first 2000 leave the window
    assert sum(c.slept) == pytest.approx(50.0, abs=0.01)


def test_wait_longer_than_max_raises():
    rl, c = lim(rpm=1, max_wait=5)
    rl.acquire("m", 10)
    with pytest.raises(RateLimited):
        rl.acquire("m", 10)
    assert c.slept == []


def test_request_bigger_than_tpm_raises():
    rl, _ = lim(tpm=1000)
    with pytest.raises(RateLimited):
        rl.acquire("m", 5000)


def test_record_actual_tokens_replaces_estimate():
    rl, c = lim(tpm=4000)
    ticket = rl.acquire("m", 3000)
    rl.record("m", ticket, actual_tokens=500)
    rl.acquire("m", 3000)  # 500 + 3000 <= 4000, no wait
    assert c.slept == []


def test_headers_remaining_tokens_zero_waits_for_reset():
    rl, c = lim()
    rl.update_from_headers(
        "m", {"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "7.5s"}
    )
    rl.acquire("m", 100)
    assert sum(c.slept) == pytest.approx(7.5)


def test_headers_remaining_requests_zero_long_reset_raises():
    rl, c = lim()
    rl.update_from_headers(
        "m", {"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "2h"}
    )
    with pytest.raises(RateLimited):
        rl.acquire("m", 100)


def test_retry_after_blocks_model():
    rl, c = lim()
    rl.block("m", 3.0)
    rl.acquire("m", 10)
    assert sum(c.slept) == pytest.approx(3.0)
