"""Google Agent Development Kit implementation of the investigation runtime.

A `SequentialAgent` coordinator runs specialized agents (intake, evidence,
risk, policy, report). Each agent is a deterministic BaseAgent subclass that
executes a shared pipeline stage and persists its artifact to session state.
The human-review gate is application-level: the finalize agent is a separate
graph invoked only after the analyst decision is recorded.
"""
from __future__ import annotations

import asyncio
import uuid
from dataclasses import replace
from typing import Any

from google.adk.agents import BaseAgent, SequentialAgent
from google.adk.events import Event, EventActions
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types as genai_types

from ..schemas import AnalystDecision, CaseRecord
from . import pipeline
from .pipeline import PipelineContext

APP_NAME = "fintrust_investigations"
USER_ID = "investigation-service"


class _StageAgent(BaseAgent):
    """ADK agent wrapping one shared pipeline stage; writes artifacts into
    session state so downstream agents see prior results."""

    stage_fn: Any = None
    pipeline_ctx: Any = None

    async def _run_async_impl(self, ctx):
        case = CaseRecord(**ctx.session.state["case"])
        artifacts = dict(ctx.session.state.get("artifacts") or {})
        self.stage_fn(case, self.pipeline_ctx, artifacts)
        yield Event(
            author=self.name,
            invocation_id=ctx.invocation_id,
            actions=EventActions(state_delta={"artifacts": artifacts}),
        )


class _FinalizeAgent(BaseAgent):
    pipeline_ctx: Any = None

    async def _run_async_impl(self, ctx):
        case = CaseRecord(**ctx.session.state["case"])
        artifacts = dict(ctx.session.state.get("artifacts") or {})
        decision = AnalystDecision(**ctx.session.state["decision"])
        actx = replace(self.pipeline_ctx,
                       actor=ctx.session.state.get("actor") or "system")
        result = pipeline.apply_analyst_decision(
            case, actx, artifacts, decision)
        yield Event(
            author=self.name,
            invocation_id=ctx.invocation_id,
            actions=EventActions(state_delta={
                "artifacts": artifacts, "result": result}),
        )


class ADKRuntime:
    name = "adk"

    def __init__(self, ctx: PipelineContext):
        self._ctx = ctx
        mk = lambda stage_name, fn: _StageAgent(
            name=f"{stage_name}_agent", stage_fn=fn, pipeline_ctx=ctx)
        self._coordinator = SequentialAgent(
            name="investigation_coordinator",
            sub_agents=[
                mk("intake", pipeline.stage_intake),
                mk("evidence", pipeline.stage_evidence),
                mk("history", pipeline.stage_history),
                mk("risk", pipeline.stage_risk),
                mk("policy", pipeline.stage_policy),
                mk("report", pipeline.stage_report),
            ],
            description="Runs specialist agents in order and stops at the "
                        "human-review gate.",
        )
        self._finalizer = _FinalizeAgent(
            name="human_review_gate_agent", pipeline_ctx=ctx)
        # One shared session service so the approval-gate run can see the
        # investigation session's accumulated state.
        self._sessions_svc = InMemorySessionService()
        self._runner = Runner(app_name=APP_NAME, agent=self._coordinator,
                              session_service=self._sessions_svc)
        self._fin_runner = Runner(app_name=APP_NAME, agent=self._finalizer,
                                  session_service=self._sessions_svc)
        self._sessions: dict[str, str] = {}  # case_id -> session_id

    async def _run(self, agent_runner, case: CaseRecord,
                   session_id: str, state_delta: dict | None = None):
        kickoff = genai_types.Content(
            role="user",
            parts=[genai_types.Part(
                text=f"run investigation stage for case {case.case_id}")])
        async for _ in agent_runner.run_async(
            user_id=USER_ID, session_id=session_id,
            new_message=kickoff, state_delta=state_delta
        ):
            pass  # events are consumed; results live in session state

    async def _state(self, session_id: str) -> dict:
        session = await self._sessions_svc.get_session(
            app_name=APP_NAME, user_id=USER_ID, session_id=session_id)
        return dict(session.state)

    def investigate(self, case: CaseRecord, ctx: PipelineContext) -> dict[str, Any]:
        async def go():
            session_id = f"case-{case.case_id}-{uuid.uuid4().hex[:8]}"
            await self._sessions_svc.create_session(
                app_name=APP_NAME, user_id=USER_ID, session_id=session_id,
                state={"case": case.model_dump(mode="json"), "artifacts": {}})
            await self._run(self._runner, case, session_id)
            self._sessions[case.case_id] = session_id
            return (await self._state(session_id))["artifacts"]

        return asyncio.run(go())

    def apply_decision(self, case: CaseRecord, ctx: PipelineContext,
                       artifacts: dict[str, Any],
                       decision: AnalystDecision) -> dict[str, Any]:
        async def go():
            session_id = self._sessions.get(case.case_id)
            if session_id is None:
                session_id = f"case-{case.case_id}-{uuid.uuid4().hex[:8]}"
                await self._sessions_svc.create_session(
                    app_name=APP_NAME, user_id=USER_ID, session_id=session_id,
                    state={"case": case.model_dump(mode="json")})
            await self._run(
                self._fin_runner, case, session_id,
                state_delta={
                    "decision": decision.model_dump(mode="json"),
                    "artifacts": dict(artifacts),
                    "actor": ctx.actor,
                })
            return (await self._state(session_id))["result"]

        return asyncio.run(go())
