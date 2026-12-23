"""Versioned policy retrieval (RAG) over synthetic FinTrust policy docs.

Chunks are embedded into a vector index at load and scored by cosine
similarity (see `genai/embeddings.py` for backends). Abstains when no
passage clears the relevance threshold.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..config import POLICIES_DIR
from ..schemas import PolicyCitation, PolicyOutput
from .embeddings import Embedder, HashingEmbedder, _cosine


@dataclass
class PolicyChunk:
    doc_id: str
    version: str
    section: str
    chunk_id: str
    text: str
    embedding: list[float]


class PolicyIndex:
    """Parses `policies/*.md` into section-level chunks and embeds them."""

    def __init__(self, policies_dir: Path = POLICIES_DIR,
                 embedder: Embedder | None = None,
                 min_score: float | None = None):
        self.embedder = embedder or HashingEmbedder()
        self.min_score = (min_score if min_score is not None
                          else self.embedder.default_min_score)
        self.chunks: list[PolicyChunk] = []
        self._load(policies_dir)

    def _load(self, policies_dir: Path) -> None:
        raw: list[tuple[str, str, str, int, str]] = []
        for path in sorted(policies_dir.glob("*.md")):
            raw.extend(self._parse_doc(path))
        embeddings = self.embedder.embed([r[4] for r in raw])
        for (doc_id, version, section, idx, body), vec in zip(raw, embeddings):
            self.chunks.append(PolicyChunk(
                doc_id, version, section, f"{doc_id}::s{idx}", body, vec))

    @staticmethod
    def _parse_doc(path: Path) -> list[tuple[str, str, str, int, str]]:
        text = path.read_text()
        doc_id = path.stem
        version_m = re.search(r"^Version:\s*(.+)$", text, re.MULTILINE)
        version = version_m.group(1).strip() if version_m else "unknown"
        chunks: list[tuple[str, str, str, int, str]] = []
        section = "Preamble"
        buf: list[str] = []
        idx = 0

        def flush() -> None:
            nonlocal idx
            body = " ".join(buf).strip()
            if body:
                chunks.append((doc_id, version, section, idx, body))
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

    def retrieve(self, query: str, k: int = 3) -> PolicyOutput:
        if not query.strip():
            return PolicyOutput(status="abstained", citations=[],
                                abstain_reason="empty retrieval query")
        q_vec = self.embedder.embed([query])[0]
        scored = sorted(
            ((_cosine(q_vec, c.embedding), c) for c in self.chunks),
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
        from .embeddings import get_embedder  # lazy: backend may need downloads

        _index = PolicyIndex(embedder=get_embedder())
    return _index
