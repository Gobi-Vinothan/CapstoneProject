"""API-key auth with role enforcement for the FastAPI service."""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status

from .config import Settings


class Principal:
    def __init__(self, actor: str, role: str, customer_id: str | None = None):
        self.actor = actor
        self.role = role
        self.customer_id = customer_id  # bound customer for customer-role keys

    def __repr__(self) -> str:  # pragma: no cover
        return f"Principal(actor={self.actor!r}, role={self.role!r})"


def make_auth_dependency(cfg: Settings):
    def get_principal(x_api_key: str | None = Header(default=None)) -> Principal:
        if not x_api_key or x_api_key not in cfg.api_keys:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="missing or invalid API key",
            )
        info = cfg.api_keys[x_api_key]
        return Principal(actor=info["actor"], role=info["role"],
                         customer_id=info.get("customer_id"))

    def require_analyst(p: Principal = Depends(get_principal)) -> Principal:
        if p.role != "analyst":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="analyst role required",
            )
        return p

    return get_principal, require_analyst
