"""Parity tests: LangGraph and Google ADK must produce identical normalized
artifacts and dispositions for the same cases (same fixtures, same pipeline)."""
import pytest

from fintrust.runtime.adk_runtime import ADKRuntime
from fintrust.runtime.langgraph_runtime import LangGraphRuntime
from fintrust.schemas import AnalystDecision
from tests.conftest import fixture_cases


@pytest.fixture()
def runtimes(quiet_ctx):
    return LangGraphRuntime(quiet_ctx), ADKRuntime(quiet_ctx)


@pytest.mark.parametrize("case", fixture_cases(), ids=lambda c: c.case_id)
def test_investigation_artifacts_identical(runtimes, quiet_ctx, case):
    lg, adk = runtimes
    lg_artifacts = lg.investigate(case, quiet_ctx)
    adk_artifacts = adk.investigate(case, quiet_ctx)
    assert lg_artifacts == adk_artifacts
    assert lg_artifacts["recommendation"]["requires_human_review"] is True
    # Agents reconcile evidence; they never decide fraud.
    assert lg_artifacts["risk"]["fraud_verdict"] is None


def test_recommendation_content_for_reference_case(runtimes, quiet_ctx):
    lg, adk = runtimes
    case = next(c for c in fixture_cases() if c.case_id == "BFS-FRD-1001")
    for rt in (lg, adk):
        rec = rt.investigate(case, quiet_ctx)["recommendation"]
        assert rec["review_priority"] == "HIGH"
        assert rec["recommended_route"] == "MANUAL_FRAUD_REVIEW"
        assert "TXN-98765" in rec["evidence_ids"]
        assert any(c["doc_id"] == "POL-CARD-401" for c in rec["policy_citations"])


def test_missing_transaction_routes_to_insufficient_evidence(runtimes, quiet_ctx):
    lg, adk = runtimes
    case = next(c for c in fixture_cases() if c.case_id == "BFS-FRD-1005")
    for rt in (lg, adk):
        rec = rt.investigate(case, quiet_ctx)["recommendation"]
        assert rec["recommended_route"] == "INSUFFICIENT_EVIDENCE_HANDLING"


@pytest.mark.parametrize("case", fixture_cases()[:2], ids=lambda c: c.case_id)
def test_decision_outcomes_identical(runtimes, quiet_ctx, case):
    lg, adk = runtimes
    lg_artifacts = lg.investigate(case, quiet_ctx)
    adk_artifacts = adk.investigate(case, quiet_ctx)
    decision = AnalystDecision(approve=True,
                               rationale="evidence supports escalation")
    lg_result = lg.apply_decision(case, quiet_ctx, lg_artifacts, decision)
    adk_result = adk.apply_decision(case, quiet_ctx, adk_artifacts, decision)
    assert lg_result == adk_result
    assert lg_result["resulting_status"] == "ROUTED"


def test_rejection_closes_case_on_both_runtimes(runtimes, quiet_ctx):
    lg, adk = runtimes
    case = fixture_cases()[0]
    decision = AnalystDecision(approve=False,
                               rationale="confirmed with customer over call")
    for rt in (lg, adk):
        artifacts = rt.investigate(case, quiet_ctx)
        result = rt.apply_decision(case, quiet_ctx, artifacts, decision)
        assert result["resulting_status"] == "CLOSED"
        assert result["final_route"] == "REJECTED_BY_ANALYST"
