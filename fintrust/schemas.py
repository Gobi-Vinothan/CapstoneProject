"""Pydantic schemas shared across the API, runtimes and tests."""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class AllegationType(str, Enum):
    unauthorized = "unauthorized"
    duplicate = "duplicate"
    suspicious = "suspicious"


class CaseStatus(str, Enum):
    created = "CREATED"
    investigating = "INVESTIGATING"
    awaiting_review = "AWAITING_HUMAN_REVIEW"
    routed = "ROUTED"
    closed = "CLOSED"


class ReviewPriority(str, Enum):
    low = "LOW"
    medium = "MEDIUM"
    high = "HIGH"


class RecommendedRoute(str, Enum):
    standard_dispute = "STANDARD_DISPUTE_PROCESSING"
    manual_fraud_review = "MANUAL_FRAUD_REVIEW"
    insufficient_evidence = "INSUFFICIENT_EVIDENCE_HANDLING"


class RuntimeName(str, Enum):
    langgraph = "langgraph"
    adk = "adk"


# ---------- API payloads ----------

class CaseCreateRequest(BaseModel):
    case_id: str | None = None
    customer_id: str
    transaction_id: str
    complaint_text: str
    allegation_type: AllegationType | None = None
    customer_reported_location: str | None = None


class CaseRecord(BaseModel):
    case_id: str
    customer_id: str
    transaction_id: str
    complaint_text: str
    allegation_type: str | None = None
    customer_reported_location: str | None = None
    status: CaseStatus = CaseStatus.created
    runtime: str | None = None
    artifacts: dict[str, Any] = Field(default_factory=dict)
    recommendation: dict[str, Any] | None = None
    review: dict[str, Any] | None = None
    created_at: str | None = None
    updated_at: str | None = None


class InvestigateRequest(BaseModel):
    runtime: RuntimeName = RuntimeName.langgraph


class AnalystDecision(BaseModel):
    approve: bool
    rationale: str = Field(min_length=5)
    final_route: RecommendedRoute | None = None  # override; defaults to recommended route


class AuditEvent(BaseModel):
    seq: int
    case_id: str
    event_type: str
    actor: str
    payload: dict[str, Any]
    prev_hash: str
    event_hash: str
    created_at: str


# ---------- Pipeline artifacts (runtime-normalized outputs) ----------

class IntakeOutput(BaseModel):
    allegation_category: str
    facts: dict[str, Any]
    summary: str
    unknown_fields: list[str]
    validation_flags: list[str]


class EvidenceOutput(BaseModel):
    transaction: dict[str, Any] | None
    device_recognized: bool | None
    auth_status: str | None
    location_mismatch: bool | None
    duplicate_candidates: list[str]
    source_ids: list[str]
    missing_evidence: list[str]


class HistoryOutput(BaseModel):
    customer_found: bool
    prior_dispute_count: int
    prior_disputes: list[dict[str, Any]]
    verified_confirmation: bool
    confirmed_sibling_ids: list[str]
    missing_evidence: list[str]


class RiskOutput(BaseModel):
    indicators: list[str]
    contradictions: list[str]
    missing_evidence: list[str]
    risk_score: int
    fraud_verdict: Literal[None] = None  # agents never decide fraud


class PolicyCitation(BaseModel):
    doc_id: str
    version: str
    section: str
    chunk_id: str
    score: float
    text: str


class PolicyOutput(BaseModel):
    status: Literal["retrieved", "abstained"]
    citations: list[PolicyCitation]
    abstain_reason: str | None = None


class RecommendationOutput(BaseModel):
    review_priority: ReviewPriority
    recommended_route: RecommendedRoute
    risk_score: int
    evidence_ids: list[str]
    policy_citations: list[PolicyCitation]
    requires_human_review: Literal[True] = True
    rationale: list[str]
