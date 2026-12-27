"""Fault-injected build of the real API, for the bad-canary demo only.

The fault sits INSIDE the app (the search function is wrapped before the app starts), so the app's
own request metrics on /metrics see the errors and the extra latency, exactly like a real
regression would. /healthz stays healthy, so readiness probes alone would let this release
through; the canary analysis on request metrics must stop it.

/search and /ask both call the search function, so both are affected.
"""

import os
import random
import time

import gatekube.search.retrieve as retrieve

ERROR_RATE = float(os.environ.get("FAULT_ERROR_RATE", "0.3"))
EXTRA_LATENCY_S = float(os.environ.get("FAULT_EXTRA_LATENCY_S", "1.5"))

_real_search = retrieve.search


class InjectedFault(RuntimeError):
    """Raised on purpose by the bad-canary demo image."""


def faulty_search(*args, **kwargs):
    if random.random() < ERROR_RATE:  # noqa: S311 (fault injection, not crypto)
        raise InjectedFault("bad-canary demo: injected failure")
    time.sleep(EXTRA_LATENCY_S)
    return _real_search(*args, **kwargs)


retrieve.search = faulty_search

from gatekube.api import app  # noqa: E402  (must import after the patch)

__all__ = ["app"]
