"""Small CPU models: a text embedder and a cross-encoder reranker (ONNX via fastembed)."""

from __future__ import annotations

import os
import threading
from typing import Protocol

# Hugging Face's "xet" transfer needs extra hosts; plain HTTPS download is enough for us.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")


class Embedder(Protocol):
    dim: int

    def embed_docs(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class Reranker(Protocol):
    def score(self, query: str, texts: list[str]) -> list[float]: ...


class FastEmbedEmbedder:
    def __init__(
        self,
        model_name: str,
        threads: int | None = None,
        batch_size: int = 32,
        cache_dir: str | None = None,
    ):
        from fastembed import TextEmbedding

        # One ONNX run at a time: runs already use all cores, and parallel runs multiply
        # peak memory (the API was OOM-killed at 512 MB with overlapping requests).
        self._lock = threading.Lock()
        self.model = TextEmbedding(model_name=model_name, threads=threads, cache_dir=cache_dir)
        self.batch_size = batch_size
        self.dim = len(next(iter(self.model.query_embed(["x"]))))

    def embed_docs(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            return [v.tolist() for v in self.model.passage_embed(texts, batch_size=self.batch_size)]

    def embed_query(self, text: str) -> list[float]:
        with self._lock:
            return next(iter(self.model.query_embed([text]))).tolist()


class FastEmbedReranker:
    def __init__(
        self,
        model_name: str,
        threads: int | None = None,
        cache_dir: str | None = None,
        batch_size: int = 32,
    ):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._lock = threading.Lock()  # see FastEmbedEmbedder
        self.batch_size = batch_size
        self.model = TextCrossEncoder(model_name=model_name, threads=threads, cache_dir=cache_dir)

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        with self._lock:
            return [float(x) for x in self.model.rerank(query, texts, batch_size=self.batch_size)]
