"""FinTrust fraud-investigation REST API.

Validates intake, enforces auth, persists cases, drives the selected
investigation runtime (LangGraph or Google ADK) to the human-review gate, and
exposes the audit trail. Consequential actions (routing, closure) require an
authenticated analyst — the system never auto-refunds, freezes, or decides
fraud.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, status

from .auth import Principal, make_auth_dependency
from .config import FIXTURES_PATH, Settings
from .evidence.service import EvidenceService
from .genai.llm import get_llm
from .genai.policy_rag import get_index
from .runtime.adk_runtime import ADKRuntime
from .runtime.langgraph_runtime import LangGraphRuntime
from .runtime.pipeline import PipelineContext
from .schemas import (
    AnalystDecision,
    AuditEvent,
    CaseCreateRequest,
    CaseRecord,
    CaseStatus,
    RuntimeName,
)
from .store import CaseStore


def create_app(settings: Settings | None = None,
               store: CaseStore | None = None) -> FastAPI:
    cfg = settings or Settings.from_env()
    store = store or CaseStore(cfg.db_path)
    get_principal, require_analyst = make_auth_dependency(cfg)

    base_ctx = PipelineContext(
        llm=get_llm(cfg),
        evidence=EvidenceService(),
        policy=get_index(),
        audit=store.record_audit,
        actor="investigation-runtime",
    )
    runtimes = {
        RuntimeName.langgraph.value: LangGraphRuntime(base_ctx),
        RuntimeName.adk.value: ADKRuntime(base_ctx),
    }

    app = FastAPI(title="FinTrust Fraud Investigation API", version="0.1.0")

    def _case_or_404(case_id: str) -> CaseRecord:
        try:
            return store.get_case(case_id)
        except KeyError:
            raise HTTPException(status.HTTP_404_NOT_FOUND,
                                f"case {case_id} not found")

    @staticmethod
    def _check_case_access(case: CaseRecord, p: Principal) -> None:
        # Customer-role keys bound to a customer_id may only touch their own
        # cases; unbound keys and analysts are unrestricted.
        if (p.role == "customer" and p.customer_id
                and case.customer_id != p.customer_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "case belongs to a different customer")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/cases", status_code=status.HTTP_201_CREATED)
    def create_case(req: CaseCreateRequest,
                    p: Principal = Depends(get_principal)) -> CaseRecord:
        if (p.role == "customer" and p.customer_id
                and req.customer_id != p.customer_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "cannot file a case for a different customer")
        try:
            case = store.create_case(
                customer_id=req.customer_id,
                transaction_id=req.transaction_id,
                complaint_text=req.complaint_text,
                allegation_type=req.allegation_type.value
                    if req.allegation_type else None,
                customer_reported_location=req.customer_reported_location,
                case_id=req.case_id,
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"case {req.case_id} already exists")
        store.record_audit(case.case_id, "case_created", p.actor,
                           req.model_dump(mode="json"))
        return case

    @app.get("/cases")
    def list_cases(status_filter: CaseStatus | None = Query(default=None, alias="status"),
                   _: Principal = Depends(require_analyst)) -> list[CaseRecord]:
        return store.list_cases(status_filter)

    @app.get("/cases/{case_id}")
    def get_case(case_id: str,
                 p: Principal = Depends(get_principal)) -> CaseRecord:
        case = _case_or_404(case_id)
        _check_case_access(case, p)
        return case

    @app.post("/cases/{case_id}/investigate")
    def investigate(case_id: str, runtime: RuntimeName = RuntimeName.langgraph,
                    p: Principal = Depends(require_analyst)) -> CaseRecord:
        case = _case_or_404(case_id)
        if case.status not in (CaseStatus.created, CaseStatus.investigating):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"case is {case.status.value}; cannot start investigation")
        store.update_case(case_id, status=CaseStatus.investigating,
                          runtime=runtime.value)
        store.record_audit(case_id, "investigation_started", p.actor,
                           {"runtime": runtime.value})
        artifacts = runtimes[runtime.value].investigate(case, base_ctx)
        case = store.update_case(
            case_id,
            status=CaseStatus.awaiting_review,
            artifacts=artifacts,
            recommendation=artifacts["recommendation"],
        )
        store.record_audit(case_id, "awaiting_human_review", "system",
                           {"runtime": runtime.value,
                            "recommended_route":
                                artifacts["recommendation"]["recommended_route"],
                            "review_priority":
                                artifacts["recommendation"]["review_priority"]})
        return case

    @app.post("/cases/{case_id}/review")
    def review(case_id: str, decision: AnalystDecision,
               p: Principal = Depends(require_analyst)) -> CaseRecord:
        case = _case_or_404(case_id)
        if case.status != CaseStatus.awaiting_review:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"case is {case.status.value}; not awaiting review")
        if not case.runtime:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "case has no investigation runtime")
        analyst_ctx = replace(base_ctx, actor=p.actor)
        result = runtimes[case.runtime].apply_decision(
            case, analyst_ctx, case.artifacts or {}, decision)
        review_payload = {
            **result,
            "analyst": p.actor,
            "rationale": decision.rationale,
        }
        case = store.update_case(
            case_id,
            status=CaseStatus.routed if result["resulting_status"] == "ROUTED"
                   else CaseStatus.closed,
            review=review_payload,
        )
        store.record_audit(case_id, "review_disposition_recorded", p.actor,
                           review_payload)
        return case

    @app.get("/cases/{case_id}/audit")
    def audit(case_id: str,
              _: Principal = Depends(require_analyst)) -> list[AuditEvent]:
        _case_or_404(case_id)
        return store.audit_trail(case_id)

    @app.post("/admin/load-fixtures")
    def load_fixtures(p: Principal = Depends(require_analyst)) -> dict[str, Any]:
        data = json.loads(Path(FIXTURES_PATH).read_text())
        loaded, skipped = [], []
        for fc in data.get("cases", []):
            try:
                store.get_case(fc["case_id"])
                skipped.append(fc["case_id"])
                continue
            except KeyError:
                pass
            store.create_case(
                customer_id=fc["customer_id"],
                transaction_id=fc["transaction_id"],
                complaint_text=fc["complaint_text"],
                allegation_type=fc.get("allegation_type"),
                customer_reported_location=fc.get("customer_reported_location"),
                case_id=fc["case_id"],
            )
            store.record_audit(fc["case_id"], "case_created", p.actor,
                               {"source": "fixtures"})
            loaded.append(fc["case_id"])
        return {"loaded": loaded, "skipped_existing": skipped}

    return app


app = create_app()
