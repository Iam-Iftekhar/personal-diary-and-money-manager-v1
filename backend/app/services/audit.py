"""Audit trail.

Every security-relevant action writes one row. Metadata is limited to values
that are safe to keep: never passwords, codes, secrets, tokens or cookies.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import fingerprint
from app.models import AuditEvent, User


def client_ip_hash(request: Request | None) -> str | None:
    if request is None or request.client is None:
        return None
    return fingerprint(request.client.host)


def client_user_agent(request: Request | None) -> str | None:
    if request is None:
        return None
    agent = request.headers.get("user-agent")
    return agent[:255] if agent else None


async def record(
    db: AsyncSession,
    action: str,
    *,
    actor: User | None = None,
    actor_role: str | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    request: Request | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_user_id=actor.id if actor is not None else None,
            actor_role=actor.role if actor is not None else actor_role,
            action=action,
            target_type=target_type,
            target_id=target_id,
            ip_hash=client_ip_hash(request),
            user_agent=client_user_agent(request),
            event_metadata=metadata or {},
        )
    )
