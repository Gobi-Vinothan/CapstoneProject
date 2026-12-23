"""Read-only evidence services.

These are the only tools the investigation agents may call. They expose a
narrow, read-only surface over fixture data — there is deliberately no write
path, so agents cannot mutate transactions, devices or customer history.
"""
from __future__ import annotations

import json
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..config import FIXTURES_PATH

DUPLICATE_WINDOW_SECONDS = 600  # ten minutes, per POL-DUP-205


@lru_cache(maxsize=1)
def _load() -> dict[str, Any]:
    return json.loads(Path(FIXTURES_PATH).read_text())


class EvidenceService:
    """Approved read-only tool surface for investigation agents."""

    def __init__(self, data: dict[str, Any] | None = None):
        self._data = data if data is not None else _load()

    # --- tools ---

    def get_transaction(self, transaction_id: str) -> dict[str, Any] | None:
        for t in self._data["transactions"]:
            if t["transaction_id"] == transaction_id:
                return dict(t)
        return None

    def get_device(self, device_id: str) -> dict[str, Any] | None:
        for d in self._data["devices"]:
            if d["device_id"] == device_id:
                return dict(d)
        return None

    def get_customer(self, customer_id: str) -> dict[str, Any] | None:
        for c in self._data["customers"]:
            if c["customer_id"] == customer_id:
                return dict(c)
        return None

    def find_duplicate_candidates(self, transaction: dict[str, Any]) -> list[str]:
        """Settled transactions sharing customer/merchant/amount within the
        duplicate window, excluding the transaction itself."""
        try:
            t0 = datetime.fromisoformat(transaction["timestamp"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            return []
        out = []
        for t in self._data["transactions"]:
            if t["transaction_id"] == transaction["transaction_id"]:
                continue
            same = (
                t["customer_id"] == transaction["customer_id"]
                and t["merchant_or_beneficiary"] == transaction["merchant_or_beneficiary"]
                and t["amount"] == transaction["amount"]
                and t["currency"] == transaction["currency"]
                and t["status"] == "settled"
            )
            if not same:
                continue
            try:
                dt = abs((datetime.fromisoformat(t["timestamp"].replace("Z", "+00:00")) - t0).total_seconds())
            except ValueError:
                continue
            if dt <= DUPLICATE_WINDOW_SECONDS:
                out.append(t["transaction_id"])
        return out

    def customer_confirmed_transaction(self, customer_id: str,
                                       transaction_id: str) -> bool:
        cust = self.get_customer(customer_id)
        if not cust:
            return False
        return any(
            v["transaction_id"] == transaction_id
            for v in cust.get("verified_confirmations", [])
        )
