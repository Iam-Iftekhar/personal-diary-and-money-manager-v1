"""Response and request models for the operator panel.

The rule the schemas enforce by their shape: an admin response describes an
account — who it is, whether it is active, how much it has — and never what is
inside it. There is no field here for a diary title, a document, an excerpt, a
note, a transaction amount or a media object, so a future route cannot leak one
by accident without a schema change that the no-content test would catch.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field


class AdminStatsOut(BaseModel):
    users_total: int
    users_active: int
    users_suspended: int
    admins: int
    mfa_enabled: int
    new_users_7d: int
    active_sessions: int
    failed_logins_24h: int


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    role: Literal["user", "admin"]
    status: Literal["active", "suspended"]
    mfa_state: Literal["disabled", "pending", "enabled"]
    created_at: datetime.datetime
    last_login_at: datetime.datetime | None
    session_count: int


class AdminActivityOut(BaseModel):
    """How much a person has written and spent, as counts only."""

    diary_entries: int
    tags: int
    media_assets: int
    tasks: int
    accounts: int
    transactions: int
    transfers: int
    bills: int
    budgets: int


class AdminUserDetailOut(AdminUserOut):
    activity: AdminActivityOut


class AdminUserListOut(BaseModel):
    items: list[AdminUserOut]
    next_cursor: str | None
    total: int


class AdminStatusIn(BaseModel):
    status: Literal["active", "suspended"]


class AdminRoleIn(BaseModel):
    role: Literal["user", "admin"]


class AdminRevokedOut(BaseModel):
    revoked: int


class AuditEventOut(BaseModel):
    id: uuid.UUID
    created_at: datetime.datetime
    action: str
    actor_user_id: uuid.UUID | None
    actor_role: str | None
    target_type: str | None
    target_id: uuid.UUID | None
    user_agent: str | None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AdminAuditOut(BaseModel):
    items: list[AuditEventOut]
    next_cursor: str | None
    total: int


class BackupStatusOut(BaseModel):
    """What the last backup marker says, and nothing it cannot prove.

    Until a marker file exists this is honestly empty: ``recorded_at`` is null
    and the note says so. The panel never shows a plausible-looking timestamp it
    did not read from somewhere.
    """

    recorded_at: datetime.datetime | None
    dump: str | None
    byte_size: int | None
    note: str


class DrillStatusOut(BaseModel):
    """The last restore drill: when it ran, against which dump, and whether it
    passed. Written by ``restore-drill.sh``; never inferred from a dump file.

    ``stale`` is true when the drill ran before the newest backup marker, so a
    green result describes an older restore point and proves nothing about the
    newest one.
    """

    run_at: datetime.datetime | None
    passed: bool | None
    backup: str | None
    stale: bool
    note: str


class AdminHealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    database: Literal["up", "down"]
    active_sessions: int
    audit_events: int
    backup: BackupStatusOut
    drill: DrillStatusOut


__all__ = [
    "AdminActivityOut",
    "AdminAuditOut",
    "AdminHealthOut",
    "AdminRevokedOut",
    "AdminRoleIn",
    "AdminStatsOut",
    "AdminStatusIn",
    "AdminUserDetailOut",
    "AdminUserListOut",
    "AdminUserOut",
    "AuditEventOut",
    "BackupStatusOut",
    "DrillStatusOut",
]
