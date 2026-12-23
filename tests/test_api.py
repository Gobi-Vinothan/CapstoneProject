import pytest

from tests.conftest import ANALYST, CUSTOMER, fixture_cases

CASE_BODY = {
    "customer_id": "CUST-1024",
    "transaction_id": "TXN-98765",
    "complaint_text": "I did not make this ₹45,000 online card payment to "
                      "QuickMart Online. I was in Bengaluru.",
    "allegation_type": "unauthorized",
    "customer_reported_location": "Bengaluru",
}


def _create(client) -> str:
    r = client.post("/cases", json=CASE_BODY, headers=CUSTOMER)
    assert r.status_code == 201, r.text
    return r.json()["case_id"]


def test_requires_api_key(client):
    assert client.post("/cases", json=CASE_BODY).status_code == 401


def test_customer_cannot_use_analyst_endpoints(client):
    case_id = _create(client)
    assert client.post(f"/cases/{case_id}/investigate",
                       headers=CUSTOMER).status_code == 403
    assert client.get(f"/cases/{case_id}/audit",
                      headers=CUSTOMER).status_code == 403


@pytest.mark.parametrize("runtime", ["langgraph", "adk"])
def test_full_investigation_lifecycle(client, runtime):
    case_id = _create(client)

    r = client.post(f"/cases/{case_id}/investigate",
                    params={"runtime": runtime}, headers=ANALYST)
    assert r.status_code == 200, r.text
    case = r.json()
    assert case["status"] == "AWAITING_HUMAN_REVIEW"
    assert case["recommendation"]["recommended_route"] == "MANUAL_FRAUD_REVIEW"
    assert case["recommendation"]["review_priority"] == "HIGH"

    # Cannot re-investigate while awaiting review.
    assert client.post(f"/cases/{case_id}/investigate",
                       params={"runtime": runtime},
                       headers=ANALYST).status_code == 409

    r = client.post(f"/cases/{case_id}/review", headers=ANALYST, json={
        "approve": True, "rationale": "location and device mismatch corroborated"})
    assert r.status_code == 200, r.text
    case = r.json()
    assert case["status"] == "ROUTED"
    assert case["review"]["final_route"] == "MANUAL_FRAUD_REVIEW"
    assert case["review"]["analyst"] == "analyst-singh"

    r = client.get(f"/cases/{case_id}/audit", headers=ANALYST)
    events = [e["event_type"] for e in r.json()]
    assert events[0] == "case_created"
    assert "awaiting_human_review" in events
    assert events[-1] == "review_disposition_recorded"


def test_review_requires_awaiting_status(client):
    case_id = _create(client)
    r = client.post(f"/cases/{case_id}/review", headers=ANALYST,
                    json={"approve": True, "rationale": "early"})
    assert r.status_code == 409


def test_analyst_rejection_closes_case(client):
    case_id = _create(client)
    client.post(f"/cases/{case_id}/investigate",
                params={"runtime": "langgraph"}, headers=ANALYST)
    r = client.post(f"/cases/{case_id}/review", headers=ANALYST,
                    json={"approve": False,
                          "rationale": "customer confirmed by phone"})
    assert r.json()["status"] == "CLOSED"


def test_load_fixtures_then_investigate(client):
    r = client.post("/admin/load-fixtures", headers=ANALYST)
    assert r.status_code == 200
    assert "BFS-FRD-1001" in r.json()["loaded"]
    # Idempotent: second call skips everything.
    r = client.post("/admin/load-fixtures", headers=ANALYST)
    assert r.json()["loaded"] == []

    r = client.post("/cases/BFS-FRD-1001/investigate",
                    params={"runtime": "adk"}, headers=ANALYST)
    assert r.json()["recommendation"]["recommended_route"] == "MANUAL_FRAUD_REVIEW"


def test_unknown_case_404(client):
    assert client.get("/cases/NOPE", headers=CUSTOMER).status_code == 404
    assert client.post("/cases/NOPE/investigate",
                       headers=ANALYST).status_code == 404
