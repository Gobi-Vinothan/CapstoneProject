import hashlib
import json

import pytest


def test_audit_chain_verifies(store):
    store.create_case("CUST-1024", "TXN-1", "complaint", "unauthorized",
                      "Bengaluru", case_id="BFS-FRD-X1")
    store.record_audit("BFS-FRD-X1", "case_created", "alice", {"a": 1})
    store.record_audit("BFS-FRD-X1", "investigation_started", "bob", {"b": 2})
    assert store.verify_audit_chain("BFS-FRD-X1")


def test_audit_chain_detects_tampering(store):
    store.create_case("CUST-1024", "TXN-1", "complaint", "unauthorized",
                      "Bengaluru", case_id="BFS-FRD-X2")
    store.record_audit("BFS-FRD-X2", "case_created", "alice", {"a": 1})
    store.record_audit("BFS-FRD-X2", "review_disposition_recorded", "mallory",
                       {"approved": True})
    # Tamper directly with the stored payload of the first event.
    store._conn.execute(
        "UPDATE audit_events SET payload_json = ? WHERE case_id = ? AND seq = 1",
        (json.dumps({"a": 999}), "BFS-FRD-X2"))
    store._conn.commit()
    assert not store.verify_audit_chain("BFS-FRD-X2")


def test_audit_events_are_sequential_and_hashed(store):
    store.create_case("CUST-1024", "TXN-1", "complaint", None, None,
                      case_id="BFS-FRD-X3")
    e1 = store.record_audit("BFS-FRD-X3", "e1", "a", {})
    e2 = store.record_audit("BFS-FRD-X3", "e2", "a", {})
    assert (e1.seq, e2.seq) == (1, 2)
    assert e1.prev_hash == "GENESIS"
    assert e2.prev_hash == e1.event_hash
    assert hashlib.sha256() is not None  # hashes are 64-hex
    assert len(e1.event_hash) == 64
