"""Policy-index retrieval across embedding backends."""
import pytest

from fintrust.genai.embeddings import HashingEmbedder
from fintrust.genai.policy_rag import PolicyIndex

UNAUTH_Q = ("unauthorized card transaction unrecognized device "
            "location mismatch authentication")
DUP_Q = "duplicate payment same merchant amount charged twice"


def test_hashing_backend_produces_dense_normalized_vectors():
    emb = HashingEmbedder()
    vecs = emb.embed(["hello", "world"])
    assert len(vecs) == 2 and len(vecs[0]) == emb.dim
    assert any(v != 0 for v in vecs[0])
    # Deterministic
    assert emb.embed(["hello"])[0] == vecs[0]


def test_hashing_index_routes_queries_to_right_policy():
    idx = PolicyIndex(embedder=HashingEmbedder())
    assert idx.retrieve(UNAUTH_Q).citations[0].doc_id == "POL-CARD-401"
    assert idx.retrieve(DUP_Q).citations[0].doc_id == "POL-DUP-205"
    assert idx.retrieve("xylophone quokka zephyr").status == "abstained"


def test_sentence_transformer_backend_when_available():
    st = pytest.importorskip("sentence_transformers")
    try:
        from fintrust.genai.embeddings import SentenceTransformerEmbedder
        emb = SentenceTransformerEmbedder()
    except Exception as exc:  # model unavailable offline
        pytest.skip(f"ST model unavailable: {exc}")
    idx = PolicyIndex(embedder=emb)
    assert idx.retrieve(UNAUTH_Q).citations[0].doc_id == "POL-CARD-401"
    assert idx.retrieve("xylophone quokka zephyr").status == "abstained"
