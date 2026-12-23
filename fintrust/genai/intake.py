"""Complaint intake: constrained-schema extraction via the LLM client."""
from __future__ import annotations

from ..schemas import CaseRecord, IntakeOutput
from .llm import INTAKE_SCHEMA, LLMClient


def extract_intake(case: CaseRecord, llm: LLMClient) -> IntakeOutput:
    """Run the GenAI intake step for a case and validate against the schema."""
    raw = llm.complete_json(
        "complaint_intake",
        {
            "complaint_text": case.complaint_text,
            "allegation_type": case.allegation_type,
        },
        INTAKE_SCHEMA,
    )
    out = IntakeOutput.model_validate(raw)

    # Post-validation flags the model cannot see (cross-checks against the record).
    flags = list(out.validation_flags)
    if not case.customer_id:
        flags.append("missing_customer_id")
    if not case.transaction_id:
        flags.append("missing_transaction_id")
    if case.allegation_type and case.allegation_type != out.allegation_category:
        if "allegation_mismatch_with_form_value" not in flags:
            flags.append("allegation_mismatch_with_form_value")
    return out.model_copy(update={"validation_flags": flags})
