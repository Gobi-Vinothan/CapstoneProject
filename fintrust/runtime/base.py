"""Runtime interface both orchestrators implement."""
from __future__ import annotations

from typing import Any, Protocol

from ..schemas import AnalystDecision, CaseRecord
from .pipeline import PipelineContext


class InvestigationRuntime(Protocol):
    """Runs the investigation to the human-review gate, then applies the
    analyst decision on resume. Implementations must produce identical
    normalized artifacts for the same case."""

    name: str

    def investigate(self, case: CaseRecord, ctx: PipelineContext) -> dict[str, Any]:
        """Run all specialist stages; returns artifacts incl. `recommendation`.
        The case then waits for human review — no decision is made here."""

    def apply_decision(self, case: CaseRecord, ctx: PipelineContext,
                       artifacts: dict[str, Any],
                       decision: AnalystDecision) -> dict[str, Any]:
        """Apply the analyst's recorded decision and return the review result."""
