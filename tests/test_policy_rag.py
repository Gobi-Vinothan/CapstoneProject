from fintrust.genai.policy_rag import PolicyIndex


def test_unauthorized_query_cites_card_policy_with_version():
    out = PolicyIndex().retrieve(
        "unauthorized card transaction unrecognized device "
        "location mismatch authentication")
    assert out.status == "retrieved"
    top = out.citations[0]
    assert top.doc_id == "POL-CARD-401"
    assert top.version == "3.2"
    assert top.section and top.chunk_id


def test_duplicate_query_cites_duplicate_policy():
    out = PolicyIndex().retrieve(
        "duplicate payment same merchant amount charged twice")
    assert out.status == "retrieved"
    assert out.citations[0].doc_id == "POL-DUP-205"


def test_abstains_when_nothing_relevant():
    out = PolicyIndex().retrieve("xylophone quokka zephyr")
    assert out.status == "abstained"
    assert out.citations == []
    assert out.abstain_reason


def test_every_citation_carries_doc_version_section_chunk():
    out = PolicyIndex().retrieve("device recognition authentication evidence")
    for c in out.citations:
        assert c.doc_id.startswith("POL-")
        assert c.version != "unknown"
        assert c.section
        assert c.chunk_id
