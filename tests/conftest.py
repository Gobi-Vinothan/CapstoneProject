import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fintrust.config import FIXTURES_PATH, Settings
from fintrust.evidence.service import EvidenceService
from fintrust.genai.llm import DeterministicLLM
from fintrust.genai.policy_rag import PolicyIndex
from fintrust.main import create_app
from fintrust.runtime.pipeline import PipelineContext
from fintrust.schemas import CaseRecord
from fintrust.store import CaseStore

ANALYST = {"X-API-Key": "dev-analyst-key"}
CUSTOMER = {"X-API-Key": "dev-customer-key"}


@pytest.fixture()
def store() -> CaseStore:
    return CaseStore(":memory:")


@pytest.fixture()
def ctx(store) -> PipelineContext:
    return PipelineContext(
        llm=DeterministicLLM(),
        evidence=EvidenceService(),
        policy=PolicyIndex(),
        audit=store.record_audit,
        actor="test-runtime",
    )


@pytest.fixture()
def quiet_ctx() -> PipelineContext:
    return PipelineContext(
        llm=DeterministicLLM(),
        evidence=EvidenceService(),
        policy=PolicyIndex(),
        actor="test-runtime",
    )


@pytest.fixture()
def client(store) -> TestClient:
    return TestClient(create_app(settings=Settings(), store=store))


def fixture_cases() -> list[CaseRecord]:
    data = json.loads(Path(FIXTURES_PATH).read_text())
    fields = {"case_id", "customer_id", "transaction_id", "complaint_text",
              "allegation_type", "customer_reported_location"}
    return [CaseRecord(**{k: v for k, v in c.items() if k in fields})
            for c in data["cases"]]
