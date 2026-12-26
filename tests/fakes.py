"""Deterministic stand-ins for the CPU models, used by tests that don't test the models."""

import hashlib
import math
import re


def _tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower())


class FakeEmbedder:
    dim = 384

    def _vec(self, text):
        v = [0.0] * self.dim
        for t in _tokens(text):
            v[int(hashlib.md5(t.encode()).hexdigest(), 16) % self.dim] += 1.0  # noqa: S324
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def embed_docs(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


class FakeReranker:
    def score(self, query, texts):
        q = set(_tokens(query))
        return [float(len(q & set(_tokens(t)))) for t in texts]
