"""SQLite persistence for cases plus an append-only, hash-chained audit trail."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .schemas import AuditEvent, CaseRecord, CaseStatus


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


class CaseStore:
    """Thread-safe case store. One connection guarded by a lock keeps the audit
    chain ordering deterministic, which is what makes the hash chain verifiable."""

    def __init__(self, db_path: Path | str = ":memory:"):
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cases (
                case_id TEXT PRIMARY KEY,
                customer_id TEXT NOT NULL,
                transaction_id TEXT NOT NULL,
                complaint_text TEXT NOT NULL,
                allegation_type TEXT,
                customer_reported_location TEXT,
                status TEXT NOT NULL,
                runtime TEXT,
                artifacts_json TEXT NOT NULL DEFAULT '{}',
                recommendation_json TEXT,
                review_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_events (
                case_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                actor TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                prev_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (case_id, seq)
            );
            """
        )
        self._conn.commit()

    # ---------- cases ----------

    def create_case(
        self,
        customer_id: str,
        transaction_id: str,
        complaint_text: str,
        allegation_type: str | None,
        customer_reported_location: str | None,
        case_id: str | None = None,
    ) -> CaseRecord:
        case_id = case_id or f"BFS-FRD-{uuid.uuid4().hex[:6].upper()}"
        now = _now()
        with self._lock:
            self._conn.execute(
                """INSERT INTO cases
                   (case_id, customer_id, transaction_id, complaint_text,
                    allegation_type, customer_reported_location, status,
                    created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (case_id, customer_id, transaction_id, complaint_text,
                 allegation_type, customer_reported_location,
                 CaseStatus.created.value, now, now),
            )
            self._conn.commit()
        return self.get_case(case_id)

    def get_case(self, case_id: str) -> CaseRecord:
        row = self._conn.execute(
            "SELECT * FROM cases WHERE case_id = ?", (case_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"case not found: {case_id}")
        return self._row_to_case(row)

    def list_cases(self, status: CaseStatus | None = None) -> list[CaseRecord]:
        if status is None:
            rows = self._conn.execute(
                "SELECT * FROM cases ORDER BY created_at"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM cases WHERE status = ? ORDER BY created_at",
                (status.value,),
            ).fetchall()
        return [self._row_to_case(r) for r in rows]

    def update_case(self, case_id: str, **fields: Any) -> CaseRecord:
        allowed = {
            "status", "runtime", "artifacts", "recommendation", "review",
            "allegation_type", "customer_reported_location",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown case fields: {sorted(unknown)}")
        now = _now()
        sets, vals = ["updated_at = ?"], [now]
        for key, val in fields.items():
            if key in ("artifacts", "recommendation", "review"):
                col, val = f"{key}_json", _canonical(val) if val is not None else None
            else:
                col = key
            sets.append(f"{col} = ?")
            vals.append(val)
        vals.append(case_id)
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE cases SET {', '.join(sets)} WHERE case_id = ?", vals
            )
            if cur.rowcount == 0:
                raise KeyError(f"case not found: {case_id}")
            self._conn.commit()
        return self.get_case(case_id)

    @staticmethod
    def _row_to_case(row: sqlite3.Row) -> CaseRecord:
        return CaseRecord(
            case_id=row["case_id"],
            customer_id=row["customer_id"],
            transaction_id=row["transaction_id"],
            complaint_text=row["complaint_text"],
            allegation_type=row["allegation_type"],
            customer_reported_location=row["customer_reported_location"],
            status=CaseStatus(row["status"]),
            runtime=row["runtime"],
            artifacts=json.loads(row["artifacts_json"] or "{}"),
            recommendation=json.loads(row["recommendation_json"])
            if row["recommendation_json"] else None,
            review=json.loads(row["review_json"]) if row["review_json"] else None,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # ---------- audit trail ----------

    def record_audit(self, case_id: str, event_type: str, actor: str,
                     payload: dict[str, Any]) -> AuditEvent:
        with self._lock:
            row = self._conn.execute(
                "SELECT MAX(seq) AS m FROM audit_events WHERE case_id = ?",
                (case_id,),
            ).fetchone()
            seq = (row["m"] or 0) + 1
            prev = self._conn.execute(
                "SELECT event_hash FROM audit_events WHERE case_id = ? AND seq = ?",
                (case_id, seq - 1),
            ).fetchone()
            prev_hash = prev["event_hash"] if prev else "GENESIS"
            payload_json = _canonical(payload)
            event_hash = hashlib.sha256(
                f"{case_id}|{seq}|{event_type}|{actor}|{payload_json}|{prev_hash}".encode()
            ).hexdigest()
            self._conn.execute(
                """INSERT INTO audit_events
                   (case_id, seq, event_type, actor, payload_json,
                    prev_hash, event_hash, created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (case_id, seq, event_type, actor, payload_json,
                 prev_hash, event_hash, _now()),
            )
            self._conn.commit()
        return AuditEvent(
            seq=seq, case_id=case_id, event_type=event_type, actor=actor,
            payload=json.loads(payload_json), prev_hash=prev_hash,
            event_hash=event_hash,
            created_at=self._conn.execute(
                "SELECT created_at FROM audit_events WHERE case_id=? AND seq=?",
                (case_id, seq),
            ).fetchone()["created_at"],
        )

    def audit_trail(self, case_id: str) -> list[AuditEvent]:
        rows = self._conn.execute(
            "SELECT * FROM audit_events WHERE case_id = ? ORDER BY seq",
            (case_id,),
        ).fetchall()
        return [
            AuditEvent(
                seq=r["seq"], case_id=r["case_id"], event_type=r["event_type"],
                actor=r["actor"], payload=json.loads(r["payload_json"]),
                prev_hash=r["prev_hash"], event_hash=r["event_hash"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def verify_audit_chain(self, case_id: str) -> bool:
        prev_hash = "GENESIS"
        for ev in self.audit_trail(case_id):
            expected = hashlib.sha256(
                f"{ev.case_id}|{ev.seq}|{ev.event_type}|{ev.actor}|"
                f"{_canonical(ev.payload)}|{prev_hash}".encode()
            ).hexdigest()
            if ev.prev_hash != prev_hash or ev.event_hash != expected:
                return False
            prev_hash = ev.event_hash
        return True
