"""Pipeline-level edge cases that sit between intake and the API."""
from fintrust.runtime import pipeline
from fintrust.schemas import AnalystDecision, CaseRecord
from tests.conftest import fixture_cases


def test_duplicate_uses_policy_route_and_sibling_confirmation(quiet_ctx):
    case = next(c for c in fixture_cases() if c.case_id == "BFS-FRD-1002")
    art = pipeline.run_investigation(case, quiet_ctx)
    ev, rec = art["evidence"], art["recommendation"]
    # Sibling TXN-45678 was customer-verified; the disputed leg was not.
    assert ev["verified_confirmation"] is False
    assert ev["confirmed_sibling_ids"] == ["TXN-45678"]
    assert rec["recommended_route"] == "STANDARD_DISPUTE_PROCESSING"
    assert rec["review_priority"] == "MEDIUM"
    assert any("POL-DUP-205" in r for r in rec["rationale"])


def test_missing_transaction_reports_all_evidence_gaps(quiet_ctx):
    case = next(c for c in fixture_cases() if c.case_id == "BFS-FRD-1005")
    art = pipeline.run_investigation(case, quiet_ctx)
    missing = art["evidence"]["missing_evidence"]
    assert "transaction_record" in missing
    assert "device_record" in missing
    assert "authentication_evidence" in missing


def test_claimed_amount_mismatch_becomes_contradiction(quiet_ctx):
    # Customer claims ₹45,000 but the recorded transaction is ₹999.
    case = CaseRecord(
        case_id="BFS-FRD-T1", customer_id="CUST-4096",
        transaction_id="TXN-66012", allegation_type="unauthorized",
        complaint_text="I did not make this ₹45,000 charge to StreamBox.")
    art = pipeline.run_investigation(case, quiet_ctx)
    risk = art["risk"]
    assert "claimed_amount_mismatch" in risk["indicators"]
    assert "claimed_amount_differs_from_transaction_record" in risk["contradictions"]
    assert risk["risk_score"] >= 10


def test_reject_with_explicit_route_honors_analyst_choice(quiet_ctx):
    case = next(c for c in fixture_cases() if c.case_id == "BFS-FRD-1004")
    art = pipeline.run_investigation(case, quiet_ctx)
    result = pipeline.apply_analyst_decision(
        case, quiet_ctx, art,
        AnalystDecision(approve=False, final_route="MANUAL_FRAUD_REVIEW",
                        rationale="additional signals not in the model"))
    assert result["final_route"] == "MANUAL_FRAUD_REVIEW"
    assert result["resulting_status"] == "ROUTED"
    assert result["route_overridden"] is True


def test_reject_without_route_closes_case(quiet_ctx):
    case = fixture_cases()[0]
    art = pipeline.run_investigation(case, quiet_ctx)
    result = pipeline.apply_analyst_decision(
        case, quiet_ctx, art,
        AnalystDecision(approve=False, rationale="confirmed by phone"))
    assert result["final_route"] == "REJECTED_BY_ANALYST"
    assert result["resulting_status"] == "CLOSED"
