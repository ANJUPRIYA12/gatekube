"""Model inference is serialized: parallel ONNX runs multiply peak memory (OOM at 512 MB)."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from gatekube.models.encoders import FastEmbedReranker


class _SlowModel:
    def __init__(self):
        self.running = 0
        self.peak = 0
        self.lock = threading.Lock()

    def rerank(self, query, texts, **kw):
        with self.lock:
            self.running += 1
            self.peak = max(self.peak, self.running)
        time.sleep(0.02)
        with self.lock:
            self.running -= 1
        return [0.0] * len(texts)


def test_rerank_runs_one_at_a_time():
    rr = FastEmbedReranker.__new__(FastEmbedReranker)
    rr.model = _SlowModel()
    rr._lock = threading.Lock()
    rr.batch_size = 8
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda i: rr.score("q", ["a", "b"]), range(12)))
    assert rr.model.peak == 1
