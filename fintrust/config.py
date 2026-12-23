"""Configuration for the FinTrust investigation system."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"
FIXTURES_PATH = DATA_DIR / "fixtures.json"
POLICIES_DIR = DATA_DIR / "policies"
DEFAULT_DB_PATH = PACKAGE_DIR.parent / "fintrust.db"

# API-key -> identity/role. Override via FINTRUST_API_KEYS as
# "key1:customer:alice,key2:analyst:bob". Keys here are dev-only placeholders.
DEFAULT_API_KEYS = {
    "dev-customer-key": {"actor": "portal-user", "role": "customer",
                         "customer_id": "CUST-1024"},
    "dev-analyst-key": {"actor": "analyst-singh", "role": "analyst"},
}

# Policy thresholds (rupees, synthetic policy values).
MANUAL_REVIEW_AMOUNT_THRESHOLD = 50_000


@dataclass
class Settings:
    db_path: Path = DEFAULT_DB_PATH
    api_keys: dict = field(default_factory=lambda: dict(DEFAULT_API_KEYS))
    llm_provider: str = os.environ.get("FINTRUST_LLM_PROVIDER", "deterministic")
    openai_api_key: str | None = os.environ.get("OPENAI_API_KEY")
    openai_model: str = os.environ.get("FINTRUST_OPENAI_MODEL", "gpt-4o-mini")
    policy_min_score: float = 0.12

    @classmethod
    def from_env(cls) -> "Settings":
        s = cls()
        if raw := os.environ.get("FINTRUST_DB_PATH"):
            s.db_path = Path(raw)
        if raw := os.environ.get("FINTRUST_API_KEYS"):
            keys = {}
            for part in raw.split(","):
                key, role, actor = part.split(":", 2)
                keys[key] = {"actor": actor, "role": role}
            s.api_keys = keys
        return s


settings = Settings.from_env()
