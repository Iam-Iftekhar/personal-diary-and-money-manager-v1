"""Queries and guard rules behind the operator panel.

Two jobs live here, both deliberately away from the routes:

* **Read models.** Counts and metadata only — the panel is how an operator sees
  *that* an account exists and is used, never *what* was written or spent.
* **The rules that protect an account.** An admin cannot suspend or demote
  themselves, cannot demote or suspend the last active administrator, cannot
  grant the role to an account with no second factor, and cannot reach any of it
  without the guard in ``deps`` seeing a step-up.

The mutations themselves stay in the router so the audit row is written in the
same place as the change it records.
"""

from __future__ import annotations

import datetime
import json
import uuid
from pathlib import Path
from typing import Any, Literal, cast

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.core.config import Settings
from app.models import (
    Account,
    AuditEvent,
    Bill,
    Budget,
    DiaryEntry,
    MediaAsset,
    Tag,
    Task,
    Transaction,
    Transfer,
    User,
    UserSession,
)
from app.schemas.admin import (
    AdminActivityOut,
    AdminAuditOut,
    AdminHealthOut,
    AdminStatsOut,
    AdminUserDetailOut,
    AdminUserOut,
    AuditEventOut,
    BackupStatusOut,
    DrillStatusOut,
)

UserSort = Literal["created_desc", "created_asc", "last_login_desc", "email"]
NO_BACKUP = "No backup recorded yet."
NO_DRILL = "No restore drill recorded yet."


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


# ------------------------------------------------------------------ read models


def _escape_like(value: str) -> str:
    """Make a person's search text a literal pattern.

    ``%`` and ``_`` are wildcards in ``ILIKE``; left unescaped, a search for
    ``%`` would return every account. The backslash is the escape character
    passed to ``ilike(..., escape="\\\\")`` below.
    """
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _session_count() -> Any:
    """A correlated count of live sessions, for the list's "open" column."""
    return (
        select(func.count())
        .select_from(UserSession)
        .where(
            UserSession.user_id == User.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > _utcnow(),
        )
        .correlate(User)
        .scalar_subquery()
    )


async def _live_sessions(db: AsyncSession, user_id: uuid.UUID) -> int:
    count = await db.scalar(
        select(func.count())
        .select_from(UserSession)
        .where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > _utcnow(),
        )
    )
    return int(count or 0)


async def user_out(db: AsyncSession, user: User) -> AdminUserOut:
    return AdminUserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=cast(Literal["user", "admin"], user.role),
        status=cast(Literal["active", "suspended"], user.status),
        mfa_state=cast(Literal["disabled", "pending", "enabled"], user.mfa_state),
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        session_count=await _live_sessions(db, user.id),
    )


def stats_query(now: datetime.datetime) -> Any:
    counts = {
        "users_total": select(func.count()).select_from(User),
        "users_active": select(func.count())
        .select_from(User)
        .where(User.status == "active"),
        "users_suspended": select(func.count())
        .select_from(User)
        .where(User.status == "suspended"),
        "admins": select(func.count()).select_from(User).where(User.role == "admin"),
        "mfa_enabled": select(func.count())
        .select_from(User)
        .where(User.mfa_state == "enabled"),
        "new_users_7d": select(func.count())
        .select_from(User)
        .where(User.created_at > now - datetime.timedelta(days=7)),
        "active_sessions": select(func.count())
        .select_from(UserSession)
        .where(UserSession.revoked_at.is_(None), UserSession.expires_at > now),
        "failed_logins_24h": select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.action == "auth.login.failed",
            AuditEvent.created_at > now - datetime.timedelta(hours=24),
        ),
    }
    return select(*[query.scalar_subquery() for query in counts.values()])


async def stats(db: AsyncSession) -> AdminStatsOut:
    row = (await db.execute(stats_query(_utcnow()))).one()
    (
        users_total,
        users_active,
        users_suspended,
        admins,
        mfa_enabled,
        new_users_7d,
        active_sessions,
        failed_logins_24h,
    ) = (int(value or 0) for value in row)
    return AdminStatsOut(
        users_total=users_total,
        users_active=users_active,
        users_suspended=users_suspended,
        admins=admins,
        mfa_enabled=mfa_enabled,
        new_users_7d=new_users_7d,
        active_sessions=active_sessions,
        failed_logins_24h=failed_logins_24h,
    )


def _user_filters(
    q: str | None, user_status: str | None, role: str | None
) -> list[Any]:
    filters: list[Any] = []
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        filters.append(
            or_(
                User.email.ilike(pattern, escape="\\"),
                User.display_name.ilike(pattern, escape="\\"),
            )
        )
    if user_status is not None:
        filters.append(User.status == user_status)
    if role is not None:
        filters.append(User.role == role)
    return filters


def _user_order(sort: UserSort) -> list[Any]:
    if sort == "created_asc":
        return [User.created_at.asc(), User.id.asc()]
    if sort == "last_login_desc":
        return [User.last_login_at.desc().nulls_last(), User.created_at.desc()]
    if sort == "email":
        return [User.email.asc(), User.id.asc()]
    return [User.created_at.desc(), User.id.desc()]


async def list_users(
    db: AsyncSession,
    *,
    q: str | None,
    user_status: str | None,
    role: str | None,
    sort: UserSort,
    offset: int,
    limit: int,
) -> tuple[list[AdminUserOut], int]:
    filters = _user_filters(q, user_status, role)
    total = await db.scalar(select(func.count()).select_from(User).where(*filters))
    rows = (
        await db.execute(
            select(User, _session_count().label("sessions"))
            .where(*filters)
            .order_by(*_user_order(sort))
            .offset(offset)
            .limit(limit)
        )
    ).all()
    items = [
        AdminUserOut(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            role=cast(Literal["user", "admin"], user.role),
            status=cast(Literal["active", "suspended"], user.status),
            mfa_state=cast(Literal["disabled", "pending", "enabled"], user.mfa_state),
            created_at=user.created_at,
            last_login_at=user.last_login_at,
            session_count=int(sessions or 0),
        )
        for user, sessions in rows
    ]
    return items, int(total or 0)


async def _count(db: AsyncSession, model: type[Any], user_id: uuid.UUID) -> int:
    count = await db.scalar(
        select(func.count()).select_from(model).where(model.user_id == user_id)
    )
    return int(count or 0)


async def user_detail(db: AsyncSession, user: User) -> AdminUserDetailOut:
    base = await user_out(db, user)
    activity = AdminActivityOut(
        diary_entries=await _count(db, DiaryEntry, user.id),
        tags=await _count(db, Tag, user.id),
        media_assets=await _count(db, MediaAsset, user.id),
        tasks=await _count(db, Task, user.id),
        accounts=await _count(db, Account, user.id),
        transactions=await _count(db, Transaction, user.id),
        transfers=await _count(db, Transfer, user.id),
        bills=await _count(db, Bill, user.id),
        budgets=await _count(db, Budget, user.id),
    )
    return AdminUserDetailOut(**base.model_dump(), activity=activity)


async def audit_page(
    db: AsyncSession,
    *,
    action: str | None,
    target_type: str | None,
    offset: int,
    limit: int,
) -> AdminAuditOut:
    filters: list[Any] = []
    if action:
        filters.append(AuditEvent.action.ilike(f"{_escape_like(action)}%", escape="\\"))
    if target_type:
        filters.append(AuditEvent.target_type == target_type)

    total = await db.scalar(select(func.count()).select_from(AuditEvent).where(*filters))
    rows = (
        await db.scalars(
            select(AuditEvent)
            .where(*filters)
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return AdminAuditOut(
        items=[
            AuditEventOut(
                id=row.id,
                created_at=row.created_at,
                action=row.action,
                actor_user_id=row.actor_user_id,
                actor_role=row.actor_role,
                target_type=row.target_type,
                target_id=row.target_id,
                user_agent=row.user_agent,
                metadata=row.event_metadata or {},
            )
            for row in rows
        ],
        next_cursor=str(offset + limit) if offset + limit < int(total or 0) else None,
        total=int(total or 0),
    )


# ----------------------------------------------------------------------- health


def _parse_time(value: object) -> datetime.datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.UTC)
    return parsed


def _read_marker(path: Path) -> BackupStatusOut:
    if not path.exists():
        return BackupStatusOut(recorded_at=None, dump=None, byte_size=None, note=NO_BACKUP)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return BackupStatusOut(
            recorded_at=None,
            dump=None,
            byte_size=None,
            note="A backup marker exists but could not be read.",
        )
    recorded_at = _parse_time(data.get("created_at") if isinstance(data, dict) else None)
    if recorded_at is None:
        return BackupStatusOut(
            recorded_at=None,
            dump=None,
            byte_size=None,
            note="A backup marker exists but records no timestamp.",
        )
    dump = data.get("dump") if isinstance(data, dict) else None
    size = data.get("dump_bytes") if isinstance(data, dict) else None
    return BackupStatusOut(
        recorded_at=recorded_at,
        dump=dump if isinstance(dump, str) else None,
        byte_size=int(size) if isinstance(size, int) else None,
        note="Last successful backup, from the marker file.",
    )


def drill_path(manifest_path: Path) -> Path:
    return manifest_path.with_name("restore-drill.json")


def _is_stale(
    run_at: datetime.datetime | None, newest_backup_at: datetime.datetime | None
) -> bool:
    return run_at is not None and newest_backup_at is not None and run_at < newest_backup_at


def _read_drill(
    path: Path, newest_backup_at: datetime.datetime | None
) -> DrillStatusOut:
    if not path.exists():
        return DrillStatusOut(
            run_at=None, passed=None, backup=None, stale=False, note=NO_DRILL
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DrillStatusOut(
            run_at=None,
            passed=None,
            backup=None,
            stale=False,
            note="A drill report exists but could not be read.",
        )
    if not isinstance(data, dict):
        return DrillStatusOut(
            run_at=None,
            passed=None,
            backup=None,
            stale=False,
            note="A drill report exists but could not be read.",
        )
    run_at = _parse_time(data.get("run_at"))
    passed = data.get("status")
    backup = data.get("backup")
    stale = _is_stale(run_at, newest_backup_at)
    if passed not in {"passed", "failed"} or run_at is None:
        return DrillStatusOut(
            run_at=run_at,
            passed=None,
            backup=backup if isinstance(backup, str) else None,
            stale=stale,
            note="A drill report exists but records no result.",
        )
    ok = passed == "passed"
    if stale and ok:
        note = (
            "The last drill passed, but it predates the newest backup; "
            "the newest backup is not proven."
        )
    elif stale:
        note = "The last drill failed and predates the newest backup."
    elif ok:
        note = "The last drill restored the newest backup and the checks matched."
    else:
        note = "The last drill failed; the most recent backup is not proven."
    return DrillStatusOut(
        run_at=run_at,
        passed=ok,
        backup=backup if isinstance(backup, str) else None,
        stale=stale,
        note=note,
    )


def backup_status(settings: Settings) -> BackupStatusOut:
    """Read the restore-point marker if one is configured, and say so if not.

    ``scripts/backup.sh`` writes that marker. Until one exists the honest answer
    is that no backup is recorded — never a placeholder date.
    """
    path = settings.backup_manifest_path
    if path is None:
        return BackupStatusOut(recorded_at=None, dump=None, byte_size=None, note=NO_BACKUP)
    return _read_marker(path)


async def health(db: AsyncSession, settings: Settings) -> AdminHealthOut:
    database: Literal["up", "down"] = "up"
    status_value: Literal["ok", "degraded"] = "ok"
    try:
        await db.execute(select(1))
    except SQLAlchemyError:
        database = "down"
        status_value = "degraded"

    sessions = await db.scalar(
        select(func.count())
        .select_from(UserSession)
        .where(UserSession.revoked_at.is_(None), UserSession.expires_at > _utcnow())
    )
    events = await db.scalar(select(func.count()).select_from(AuditEvent))
    backup = backup_status(settings)
    drill = (
        _read_drill(drill_path(settings.backup_manifest_path), backup.recorded_at)
        if settings.backup_manifest_path is not None
        else DrillStatusOut(
            run_at=None, passed=None, backup=None, stale=False, note=NO_DRILL
        )
    )
    return AdminHealthOut(
        status=status_value,
        version=__version__,
        database=database,
        active_sessions=int(sessions or 0),
        audit_events=int(events or 0),
        backup=backup,
        drill=drill,
    )


# ----------------------------------------------------------------------- guards


async def lock_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="user_not_found"
        )
    return user


def ensure_not_self(actor: User, target: User, detail: str) -> None:
    if actor.id == target.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


async def ensure_not_last_active_admin(db: AsyncSession, target: User) -> None:
    """Refuse to remove the only active administrator.

    With today's routes the actor is always an active admin, so this can only
    fire for a self-targeted change — which ``ensure_not_self`` already refuses.
    It stays because the guard has to hold even if a route ever lets one admin
    act on another while the actor is being demoted in the same request, and
    because the last-admin rule is the one that must never regress.
    """
    if target.role != "admin" or target.status != "active":
        return
    count = await db.scalar(
        select(func.count())
        .select_from(User)
        .where(User.role == "admin", User.status == "active")
    )
    if int(count or 0) <= 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="last_admin")


__all__ = [
    "audit_page",
    "backup_status",
    "ensure_not_last_active_admin",
    "ensure_not_self",
    "health",
    "list_users",
    "lock_user",
    "stats",
    "user_detail",
    "user_out",
]
