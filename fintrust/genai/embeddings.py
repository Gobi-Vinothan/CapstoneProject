"""Embedding backends for policy retrieval.

`Embedder.embed(texts)` returns dense vectors; `PolicyIndex` retrieves via
cosine similarity. Three providers, selected by FINTRUST_EMBEDDINGS:

- ``sentence-transformers`` — local semantic model (all-MiniLM-L6-v2);
  requires the optional ``sentence-transformers`` package and a one-time
  model download.
- ``openai`` — ``text-embedding-3-small`` via the approved LLM provider;
  requires OPENAI_API_KEY.
- ``hashing`` — deterministic feature-hashing embedder (default fallback,
  fully offline). It produces real dense vectors from word n-grams so the
  retrieval path is identical in every environment; semantic quality is
  lower than a trained model.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
from typing import Protocol

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class Embedder(Protocol):
    name: str
    default_min_score: float

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedder:
    """Deterministic 256-dim n-gram hashing embedder (offline fallback)."""

    name = "hashing"
    default_min_score = 0.12
    dim = 256

    def _features(self, text: str) -> list[str]:
        toks = _TOKEN_RE.findall(text.lower())
        feats = list(toks)
        feats += [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
        # character trigrams give mild fuzzy matching (e.g. 'unauthorised')
        joined = " ".join(toks)
        feats += [joined[i:i + 3] for i in range(0, max(0, len(joined) - 2))]
        return feats

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for feat in self._features(text):
                h = int.from_bytes(hashlib.sha256(feat.encode()).digest()[:4],
                                   "little")
                vec[h % self.dim] += 1.0 if h & 0x100 else -1.0
            out.append(vec)
        return out


class SentenceTransformerEmbedder:
    """Local semantic embeddings via sentence-transformers."""

    name = "sentence-transformers"
    default_min_score = 0.30

    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        from sentence_transformers import SentenceTransformer  # optional

        self._model = SentenceTransformer(model_name)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self._model.encode(texts)]


class OpenAIEmbedder:
    """Embeddings via the approved OpenAI-compatible provider."""

    name = "openai"
    default_min_score = 0.20

    def __init__(self, api_key: str, model: str = "text-embedding-3-small"):
        from openai import OpenAI  # optional

        self._client = OpenAI(api_key=api_key)
        self._model = model

    def embed(self, texts: list[str]) -> list[list[float]]:
        resp = self._client.embeddings.create(model=self._model, input=texts)
        return [item.embedding for item in resp.data]


def get_embedder(settings=None) -> Embedder:
    """Select an embedder from FINTRUST_EMBEDDINGS: hashing |
    sentence-transformers | openai | auto (default: ST if importable)."""
    provider = os.environ.get("FINTRUST_EMBEDDINGS", "auto")
    if provider == "openai" or (
        provider == "auto" and getattr(settings, "llm_provider", "") == "openai"
        and getattr(settings, "openai_api_key", None)
    ):
        key = getattr(settings, "openai_api_key", None) or os.environ.get(
            "OPENAI_API_KEY")
        if key:
            return OpenAIEmbedder(key)
    if provider in ("auto", "sentence-transformers"):
        try:
            return SentenceTransformerEmbedder()
        except Exception:
            if provider == "sentence-transformers":
                raise
    return HashingEmbedder()
