"""LangGraph implementation of the investigation runtime.

Explicit state machine with a checkpoint-backed human-review interrupt:
the graph runs all specialist nodes, pauses inside `human_review` via
`interrupt()`, and resumes when the API layer supplies the analyst decision.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from ..schemas import AnalystDecision, CaseRecord
from . import pipeline
from .pipeline import PipelineContext


class InvestigationState(TypedDict, total=False):
    case: dict[str, Any]
    artifacts: dict[str, Any]
    decision: dict[str, Any]
    result: dict[str, Any]


class LangGraphRuntime:
    name = "langgraph"

    def __init__(self, ctx: PipelineContext):
        self._ctx = ctx
        self._checkpointer = InMemorySaver()
        self._graph = self._build().compile(checkpointer=self._checkpointer)

    def _build(self) -> StateGraph:
        ctx = self._ctx

        def stage_node(fn):
            def node(state: InvestigationState) -> dict:
                case = CaseRecord(**state["case"])
                artifacts = dict(state.get("artifacts") or {})
                fn(case, ctx, artifacts)
                return {"artifacts": artifacts}
            return node

        def human_review(state: InvestigationState) -> dict:
            decision = dict(interrupt({
                "awaiting": "analyst_decision",
                "recommendation": state["artifacts"]["recommendation"],
            }))
            case = CaseRecord(**state["case"])
            artifacts = dict(state["artifacts"])
            # Analyst identity rides in the resume payload so the audit event
            # records the human, not the runtime.
            actx = replace(ctx, actor=decision.pop("_actor", ctx.actor))
            result = pipeline.apply_analyst_decision(
                case, actx, artifacts, AnalystDecision(**decision))
            return {"decision": decision, "result": result,
                    "artifacts": artifacts}

        g = StateGraph(InvestigationState)
        g.add_node("intake", stage_node(pipeline.stage_intake))
        g.add_node("evidence", stage_node(pipeline.stage_evidence))
        g.add_node("history", stage_node(pipeline.stage_history))
        g.add_node("risk", stage_node(pipeline.stage_risk))
        g.add_node("policy", stage_node(pipeline.stage_policy))
        g.add_node("report", stage_node(pipeline.stage_report))
        g.add_node("human_review", human_review)
        g.add_edge(START, "intake")
        g.add_edge("intake", "evidence")
        g.add_edge("evidence", "history")
        g.add_edge("history", "risk")
        g.add_edge("risk", "policy")
        g.add_edge("policy", "report")
        g.add_edge("report", "human_review")
        g.add_edge("human_review", END)
        return g

    @staticmethod
    def _cfg(case: CaseRecord) -> dict:
        return {"configurable": {"thread_id": f"investigation-{case.case_id}"}}

    def investigate(self, case: CaseRecord, ctx: PipelineContext) -> dict[str, Any]:
        state = self._graph.invoke(
            {"case": case.model_dump(mode="json"), "artifacts": {}},
            config=self._cfg(case),
        )
        return state["artifacts"]

    def apply_decision(self, case: CaseRecord, ctx: PipelineContext,
                       artifacts: dict[str, Any],
                       decision: AnalystDecision) -> dict[str, Any]:
        snapshot = self._graph.get_state(self._cfg(case))
        if not snapshot.values:
            # No checkpoint (e.g. process restart): apply the same pipeline
            # stage directly rather than pretending to resume.
            return pipeline.apply_analyst_decision(case, ctx, dict(artifacts), decision)
        state = self._graph.invoke(
            Command(resume={"_actor": ctx.actor, **decision.model_dump()}),
            config=self._cfg(case))
        return state["result"]
