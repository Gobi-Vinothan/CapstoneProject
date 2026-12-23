"""Versioned policy retrieval (RAG) over synthetic FinTrust policy docs.

Deterministic TF-IDF-style scoring so results are reproducible and testable
offline; swap `PolicyIndex.retrieve` internals for embedding search in
production. Abstains when no passage clears the relevance threshold.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from ..config import POLICIES_DIR
from ..schemas import PolicyCitation, PolicyOutput

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "is", "are", "for", "by",
    "with", "on", "be", "as", "at", "it", "this", "that", "when", "where",
    "must", "not", "the",
}


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


@dataclass
class PolicyChunk:
    doc_id: str
    version: str
    section: str
    chunk_id: str
    text: str
    tf: dict[str, float]


class PolicyIndex:
    """Parses `policies/*.md` into section-level chunks and scores queries."""

    def __init__(self, policies_dir: Path = POLICIES_DIR, min_score: float = 0.12):
        self.min_score = min_score
        self.chunks: list[PolicyChunk] = []
        self._idf: dict[str, float] = {}
        self._load(policies_dir)

    def _load(self, policies_dir: Path) -> None:
        for path in sorted(policies_dir.glob("*.md")):
            self.chunks.extend(self._parse_doc(path))
        n = len(self.chunks)
        df: dict[str, int] = {}
        for c in self.chunks:
            for tok in c.tf:
                df[tok] = df.get(tok, 0) + 1
        self._idf = {t: math.log((1 + n) / (1 + d)) + 1.0
                     for t, d in df.items()}

    @staticmethod
    def _parse_doc(path: Path) -> list[PolicyChunk]:
        text = path.read_text()
        doc_id = path.stem
        version_m = re.search(r"^Version:\s*(.+)$", text, re.MULTILINE)
        version = version_m.group(1).strip() if version_m else "unknown"
        chunks: list[PolicyChunk] = []
        section = "Preamble"
        buf: list[str] = []
        idx = 0

        def flush() -> None:
            nonlocal idx
            body = " ".join(buf).strip()
            if body:
                chunks.append(PolicyIndex._make_chunk(
                    doc_id, version, section, idx, body))
                idx += 1

        for line in text.splitlines():
            if m := re.match(r"##\s+(.+)", line):
                flush()
                buf = []
                section = m.group(1).strip()
            elif line.startswith("#") or re.match(r"^(Version|Effective|Owner):", line):
                continue
            else:
                buf.append(line)
        flush()
        return chunks

    @staticmethod
    def _make_chunk(doc_id, version, section, idx, body) -> PolicyChunk:
        toks = _tokens(body)
        tf: dict[str, float] = {}
        for t in toks:
            tf[t] = tf.get(t, 0.0) + 1.0
        if toks:
            for t in tf:
                tf[t] /= len(toks)
        return PolicyChunk(doc_id, version, section,
                           f"{doc_id}::s{idx}", body, tf)

    def _score(self, query_tokens: list[str], chunk: PolicyChunk) -> float:
        if not query_tokens:
            return 0.0
        score = sum(chunk.tf.get(t, 0.0) * self._idf.get(t, 0.0)
                    for t in query_tokens)
        return score / math.sqrt(len(query_tokens))

    def retrieve(self, query: str, k: int = 3) -> PolicyOutput:
        q_tokens = _tokens(query)
        scored = sorted(
            ((self._score(q_tokens, c), c) for c in self.chunks),
            key=lambda sc: -sc[0],
        )
        citations = [
            PolicyCitation(
                doc_id=c.doc_id, version=c.version, section=c.section,
                chunk_id=c.chunk_id, score=round(s, 4), text=c.text,
            )
            for s, c in scored[:k] if s >= self.min_score
        ]
        if not citations:
            return PolicyOutput(
                status="abstained",
                citations=[],
                abstain_reason="no policy passage met the relevance threshold",
            )
        return PolicyOutput(status="retrieved", citations=citations)


_index: PolicyIndex | None = None


def get_index() -> PolicyIndex:
    global _index
    if _index is None:
        _index = PolicyIndex()
    return _index
