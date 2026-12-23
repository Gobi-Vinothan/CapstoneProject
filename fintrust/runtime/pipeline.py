"""Shared investigation pipeline.

Both runtimes (LangGraph and Google ADK) orchestrate THESE stage functions, so
the normalized outputs are identical by construction — the parity tests assert
that property. Stages never decide fraud; they produce evidence-backed
recommendations that a human analyst must approve.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ..config import MANUAL_REVIEW_AMOUNT_THRESHOLD
from ..evidence.service import EvidenceService
from ..genai.intake import extract_intake
from ..genai.llm import LLMClient
from ..genai.policy_rag import PolicyIndex
from ..schemas import (
    AnalystDecision,
    CaseRecord,
    EvidenceOutput,
    HistoryOutput,
    IntakeOutput,
    PolicyOutput,
    RecommendationOutput,
    RecommendedRoute,
    ReviewPriority,
    RiskOutput,
)

AuditFn = Callable[[str, str, str, dict], None]

STAGES = ["intake", "evidence", "history", "risk", "policy", "report"]


@dataclass
class PipelineContext:
    llm: LLMClient
    evidence: EvidenceService
    policy: PolicyIndex
    audit: AuditFn = lambda case_id, etype, actor, payload: None
    actor: str = "system"


def _emit(ctx: PipelineContext, case_id: str, stage: str, artifact: dict) -> None:
    ctx.audit(case_id, f"stage_{stage}_completed", ctx.actor, artifact)


def _tool(ctx: PipelineContext, case_id: str, tool: str,
          missing: list[str], fn):
    """Call an approved evidence tool. An outage is reported as missing
    evidence plus an audit event — investigations degrade gracefully
    instead of crashing."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 — any tool failure is an evidence gap
        missing.append(f"{tool}_unavailable")
        ctx.audit(case_id, "evidence_tool_outage", ctx.actor,
                  {"tool": tool, "error": str(exc)})
        return None


# ---------------- stages ----------------

def stage_intake(case: CaseRecord, ctx: PipelineContext,
                 artifacts: dict[str, Any]) -> dict[str, Any]:
    out = extract_intake(case, ctx.llm)
    artifacts["intake"] = out.model_dump()
    _emit(ctx, case.case_id, "intake", artifacts["intake"])
    return artifacts


def stage_evidence(case: CaseRecord, ctx: PipelineContext,
                   artifacts: dict[str, Any]) -> dict[str, Any]:
    ev = ctx.evidence
    missing: list[str] = []
    source_ids: list[str] = []

    device_recognized = None
    auth_status = None
    location_mismatch = None
    dup_candidates: list[str] = []

    txn = _tool(ctx, case.case_id, "transaction_tool", missing,
                lambda: ev.get_transaction(case.transaction_id))
    txn_outage = "transaction_tool_unavailable" in missing

    if txn is None and not txn_outage:
        # POL-DEV-077 §3: report every gap rather than fabricate results.
        missing.extend(["transaction_record", "device_record",
                        "authentication_evidence"])
    elif txn is not None:
        source_ids.append(txn["transaction_id"])
        device = _tool(ctx, case.case_id, "device_tool", missing,
                       lambda: ev.get_device(txn.get("device_id") or ""))
        if device is None:
            if "device_tool_unavailable" not in missing:
                missing.append("device_record")
            device_recognized = None
        else:
            device_recognized = bool(device["recognized"])
            source_ids.append(device["device_id"])

        auth = txn.get("auth_evidence") or {}
        auth_status = auth.get("status")
        source_ids.extend(auth.get("event_ids") or [])
        if auth_status in (None, "absent"):
            missing.append("authentication_evidence")

        claimed_loc = (
            (artifacts.get("intake") or {}).get("facts", {})
            .get("customer_claimed_location")
            or case.customer_reported_location
        )
        txn_loc = txn.get("associated_location")
        if claimed_loc and txn_loc:
            location_mismatch = claimed_loc.strip().lower() != txn_loc.strip().lower()
        elif not claimed_loc:
            missing.append("customer_reported_location")

        dup_candidates = _tool(
            ctx, case.case_id, "duplicate_tool", missing,
            lambda: ev.find_duplicate_candidates(txn)) or []

    out = EvidenceOutput(
        transaction=txn,
        device_recognized=device_recognized,
        auth_status=auth_status,
        location_mismatch=location_mismatch,
        duplicate_candidates=dup_candidates,
        source_ids=source_ids,
        missing_evidence=missing,
    )
    artifacts["evidence"] = out.model_dump()
    _emit(ctx, case.case_id, "evidence", artifacts["evidence"])
    return artifacts


def stage_history(case: CaseRecord, ctx: PipelineContext,
                  artifacts: dict[str, Any]) -> dict[str, Any]:
    """Customer History agent: prior disputes and verified confirmations."""
    ev = ctx.evidence
    missing: list[str] = []
    ev_out = EvidenceOutput.model_validate(artifacts["evidence"])

    cust = _tool(ctx, case.case_id, "customer_history_tool", missing,
                 lambda: ev.get_customer(case.customer_id))
    customer_found = cust is not None
    if not customer_found and "customer_history_tool_unavailable" not in missing:
        missing.append("customer_record")

    verified = False
    confirmed_siblings: list[str] = []
    if customer_found:
        confirmations = _tool(
            ctx, case.case_id, "confirmation_tool", missing,
            lambda: [
                ev.customer_confirmed_transaction(
                    case.customer_id, case.transaction_id),
                [s for s in ev_out.duplicate_candidates
                 if ev.customer_confirmed_transaction(case.customer_id, s)],
            ])
        if confirmations:
            verified, confirmed_siblings = confirmations

    out = HistoryOutput(
        customer_found=customer_found,
        prior_dispute_count=len((cust or {}).get("prior_disputes", [])),
        prior_disputes=(cust or {}).get("prior_disputes", []),
        verified_confirmation=verified,
        confirmed_sibling_ids=confirmed_siblings,
        missing_evidence=missing,
    )
    artifacts["history"] = out.model_dump()
    _emit(ctx, case.case_id, "history", artifacts["history"])
    return artifacts


def stage_risk(case: CaseRecord, ctx: PipelineContext,
               artifacts: dict[str, Any]) -> dict[str, Any]:
    intake = IntakeOutput.model_validate(artifacts["intake"])
    ev = EvidenceOutput.model_validate(artifacts["evidence"])
    hist = HistoryOutput.model_validate(artifacts["history"])
    indicators: list[str] = []
    contradictions: list[str] = []
    score = 0

    if ev.transaction is None:
        indicators.append("transaction_record_missing")
    else:
        if ev.location_mismatch:
            score += 30
            indicators.append("location_mismatch")
        if ev.device_recognized is False:
            score += 25
            indicators.append("unrecognized_device")
        if ev.auth_status == "unconfirmed":
            score += 20
            indicators.append("authentication_unconfirmed")
        elif ev.auth_status in (None, "absent"):
            score += 10
            indicators.append("authentication_absent")
        if ev.transaction.get("amount", 0) >= MANUAL_REVIEW_AMOUNT_THRESHOLD:
            score += 10
            indicators.append("amount_above_manual_review_threshold")
        claimed = intake.facts.get("claimed_amount")
        if claimed is not None and claimed != ev.transaction.get("amount"):
            score += 10
            indicators.append("claimed_amount_mismatch")
            contradictions.append(
                "claimed_amount_differs_from_transaction_record")
        if ev.duplicate_candidates:
            if intake.allegation_category == "duplicate":
                indicators.append("duplicate_pattern_consistent")
            else:
                contradictions.append(
                    "duplicate_candidate_present_under_non_duplicate_allegation")
                score += 10

    if hist.prior_dispute_count >= 3:
        score += 15
        indicators.append("elevated_dispute_history")

    if hist.verified_confirmation:
        score -= 40
        contradictions.append("customer_previously_confirmed_transaction")

    flags = set(intake.validation_flags)
    if "allegation_mismatch_with_form_value" in flags:
        score += 5
        indicators.append("allegation_form_text_mismatch")

    out = RiskOutput(
        indicators=indicators,
        contradictions=contradictions,
        missing_evidence=list(ev.missing_evidence) + list(hist.missing_evidence),
        risk_score=max(0, score),
    )
    artifacts["risk"] = out.model_dump()
    _emit(ctx, case.case_id, "risk", artifacts["risk"])
    return artifacts


_POLICY_QUERY_TERMS = {
    "unauthorized": "unauthorized card transaction liability credit evidence",
    "duplicate": "duplicate payment same merchant amount resolution",
    "suspicious": "suspicious transfer beneficiary fraud indicators escalation",
}


def stage_policy(case: CaseRecord, ctx: PipelineContext,
                 artifacts: dict[str, Any]) -> dict[str, Any]:
    intake = IntakeOutput.model_validate(artifacts["intake"])
    risk = RiskOutput.model_validate(artifacts["risk"])
    query = " ".join([
        intake.allegation_category,
        _POLICY_QUERY_TERMS.get(intake.allegation_category, ""),
        *risk.indicators[:4],
        "device authentication location mismatch",
    ])
    try:
        out = ctx.policy.retrieve(query)
    except Exception as exc:  # noqa: BLE001 — retrieval outage -> abstain
        out = PolicyOutput(
            status="abstained", citations=[],
            abstain_reason=f"policy retrieval unavailable: {exc}")
        ctx.audit(case.case_id, "policy_retrieval_outage", ctx.actor,
                  {"error": str(exc)})
    artifacts["policy"] = out.model_dump()
    _emit(ctx, case.case_id, "policy", artifacts["policy"])
    return artifacts


def stage_report(case: CaseRecord, ctx: PipelineContext,
                 artifacts: dict[str, Any]) -> dict[str, Any]:
    ev = EvidenceOutput.model_validate(artifacts["evidence"])
    hist = HistoryOutput.model_validate(artifacts["history"])
    risk = RiskOutput.model_validate(artifacts["risk"])
    policy = PolicyOutput.model_validate(artifacts["policy"])
    intake = IntakeOutput.model_validate(artifacts["intake"])

    rationale: list[str] = []
    evidence_ids = list(ev.source_ids) + [c.chunk_id for c in policy.citations]

    if ev.transaction is None:
        route = RecommendedRoute.insufficient_evidence
        priority = ReviewPriority.medium
        rationale.append("transaction record missing; evidence pack incomplete")
    else:
        score = risk.risk_score
        # POL-DUP-205: a verified duplicate pattern takes the standard route,
        # unless device/location anomalies reclassify it under POL-CARD-401.
        dup_consistent = (
            intake.allegation_category == "duplicate"
            and bool(ev.duplicate_candidates)
            and not ev.location_mismatch
            and ev.device_recognized is not False
        )
        if dup_consistent:
            route = RecommendedRoute.standard_dispute
            priority = ReviewPriority.medium
            rationale.append(
                "settled duplicate pattern consistent with POL-DUP-205")
            if hist.confirmed_sibling_ids:
                rationale.append(
                    "verified confirmation on sibling transaction(s): "
                    + ", ".join(hist.confirmed_sibling_ids))
        elif score >= 50:
            route = RecommendedRoute.manual_fraud_review
            priority = ReviewPriority.high
            rationale.append(
                f"risk score {score} >= 50 with indicators: "
                + ", ".join(risk.indicators))
        elif score >= 25:
            route = RecommendedRoute.manual_fraud_review
            priority = ReviewPriority.medium
            rationale.append(f"moderate risk score {score} warrants manual review")
        else:
            route = RecommendedRoute.standard_dispute
            priority = ReviewPriority.low
            rationale.append("no material fraud indicators; standard handling")

    if policy.status == "abstained":
        rationale.append(f"policy retrieval abstained: {policy.abstain_reason}")
    else:
        rationale.append(
            "policy basis: " + ", ".join(
                f"{c.doc_id} v{c.version} {c.section}" for c in policy.citations))

    out = RecommendationOutput(
        review_priority=priority,
        recommended_route=route,
        risk_score=risk.risk_score,
        evidence_ids=evidence_ids,
        policy_citations=policy.citations,
        rationale=rationale,
    )
    artifacts["recommendation"] = out.model_dump()
    _emit(ctx, case.case_id, "report", artifacts["recommendation"])
    return artifacts


def run_investigation(case: CaseRecord, ctx: PipelineContext) -> dict[str, Any]:
    """Run stages 1-5 and return the artifact map (stops at the review gate)."""
    artifacts: dict[str, Any] = {}
    for stage in (stage_intake, stage_evidence, stage_history, stage_risk,
                  stage_policy, stage_report):
        artifacts = stage(case, ctx, artifacts)
    return artifacts


def apply_analyst_decision(case: CaseRecord, ctx: PipelineContext,
                           artifacts: dict[str, Any],
                           decision: AnalystDecision) -> dict[str, Any]:
    """Stage 6 (human gate): record the analyst disposition. Only reachable
    after AWAITING_HUMAN_REVIEW; never auto-executes refunds or freezes."""
    rec = RecommendationOutput.model_validate(artifacts["recommendation"])
    if decision.approve:
        final_route = (decision.final_route or rec.recommended_route).value
        status = "ROUTED"
    elif decision.final_route is not None:
        # Analyst rejected the recommendation but supplied an explicit route —
        # honor their choice rather than substituting our own.
        final_route = decision.final_route.value
        status = "ROUTED"
    else:
        final_route = "REJECTED_BY_ANALYST"
        status = "CLOSED"
    result = {
        "approved": decision.approve,
        "final_route": final_route,
        "recommended_route": rec.recommended_route.value,
        "route_overridden": decision.final_route is not None
            and decision.final_route != rec.recommended_route,
        "analyst_rationale": decision.rationale,
        "resulting_status": status,
    }
    artifacts["review"] = result
    ctx.audit(case.case_id, "stage_human_review_completed", ctx.actor, result)
    return result
