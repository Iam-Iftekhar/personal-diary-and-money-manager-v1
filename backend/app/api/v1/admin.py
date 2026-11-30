"""The operator panel: metadata, counts, and guarded account changes.

Every route here is behind ``AdminAuth`` (admin *and* a second factor actually
presented) and every mutation also behind ``AdminStepUp`` (a re-authentication
within five minutes). Nothing in this module reads a diary document, a
transaction amount, a note or a media object — the queries only count rows.

The rules that keep an operator from locking everyone out live in
``services.admin``; the audit row for each change is written here, beside the
change it records.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, func, select, update

from app.api.deps import AdminAuth, AdminStepUp, SessionDep, SettingsDep, verify_csrf
from app.models import MfaRecoveryCode, User, UserSession
from app.schemas.admin import (
    AdminAuditOut,
    AdminHealthOut,
    AdminRevokedOut,
    AdminRoleIn,
    AdminStatsOut,
    AdminStatusIn,
    AdminUserDetailOut,
    AdminUserListOut,
    AdminUserOut,
)
from app.services import admin as admin_service
from app.services import audit

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

MAX_LIMIT = 100
DEFAULT_LIMIT = 25
MAX_AUDIT_LIMIT = 200


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _offset(cursor: str | None) -> int:
    """The list cursor is an offset, and it is validated rather than trusted."""
    if cursor is None:
        return 0
    try:
        value = int(cursor)
    except ValueError as error:
        raise HTTPException(
            status_code=422, detail="invalid_cursor"
        ) from error
    if value < 0:
        raise HTTPException(
            status_code=422, detail="invalid_cursor"
        )
    return value


# ------------------------------------------------------------------ read routes


@router.get("/stats", response_model=AdminStatsOut)
async def read_stats(auth: AdminAuth, db: SessionDep) -> AdminStatsOut:
    return await admin_service.stats(db)


@router.get("/users", response_model=AdminUserListOut)
async def read_users(
    auth: AdminAuth,
    db: SessionDep,
    q: Annotated[str | None, Query(max_length=120)] = None,
    user_status: Annotated[
        Literal["active", "suspended"] | None, Query(alias="status")
    ] = None,
    role: Literal["user", "admin"] | None = None,
    sort: Literal["created_desc", "created_asc", "last_login_desc", "email"] = "created_desc",
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> AdminUserListOut:
    offset = _offset(cursor)
    items, total = await admin_service.list_users(
        db,
        q=q,
        user_status=user_status,
        role=role,
        sort=sort,
        offset=offset,
        limit=limit,
    )
    return AdminUserListOut(
        items=items,
        next_cursor=str(offset + limit) if offset + limit < total else None,
        total=total,
    )


@router.get("/users/{user_id}", response_model=AdminUserDetailOut)
async def read_user(
    user_id: uuid.UUID, auth: AdminAuth, db: SessionDep
) -> AdminUserDetailOut:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="user_not_found"
        )
    return await admin_service.user_detail(db, user)


@router.get("/audit", response_model=AdminAuditOut)
async def read_audit(
    auth: AdminAuth,
    db: SessionDep,
    action: Annotated[str | None, Query(max_length=64)] = None,
    target_type: Annotated[str | None, Query(max_length=32)] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_AUDIT_LIMIT)] = DEFAULT_LIMIT,
) -> AdminAuditOut:
    return await admin_service.audit_page(
        db,
        action=action,
        target_type=target_type,
        offset=_offset(cursor),
        limit=limit,
    )


@router.get("/health", response_model=AdminHealthOut)
async def read_health(
    auth: AdminAuth, db: SessionDep, settings: SettingsDep
) -> AdminHealthOut:
    return await admin_service.health(db, settings)


# -------------------------------------------------------------- guarded changes


@router.patch(
    "/users/{user_id}/status",
    response_model=AdminUserOut,
    dependencies=[Depends(verify_csrf)],
)
async def change_status(
    user_id: uuid.UUID,
    payload: AdminStatusIn,
    request: Request,
    auth: AdminStepUp,
    db: SessionDep,
) -> AdminUserOut:
    target = await admin_service.lock_user(db, user_id)
    if payload.status == target.status:
        return await admin_service.user_out(db, target)

    was = target.status
    if payload.status == "suspended":
        admin_service.ensure_not_self(auth.user, target, "self_suspend")
        await admin_service.ensure_not_last_active_admin(db, target)
        # A suspension has to end the account's live sessions, or the person
        # keeps working until their cookie expires.
        await db.execute(
            update(UserSession)
            .where(
                UserSession.user_id == target.id,
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=_utcnow())
        )
    target.status = payload.status
    await audit.record(
        db,
        "admin.user.status_changed",
        actor=auth.user,
        target_type="user",
        target_id=target.id,
        request=request,
        metadata={"from": was, "to": payload.status},
    )
    await db.commit()
    return await admin_service.user_out(db, target)


@router.patch(
    "/users/{user_id}/role",
    response_model=AdminUserOut,
    dependencies=[Depends(verify_csrf)],
)
async def change_role(
    user_id: uuid.UUID,
    payload: AdminRoleIn,
    request: Request,
    auth: AdminStepUp,
    db: SessionDep,
) -> AdminUserOut:
    target = await admin_service.lock_user(db, user_id)
    if payload.role == target.role:
        return await admin_service.user_out(db, target)

    admin_service.ensure_not_self(auth.user, target, "self_role_change")
    if payload.role == "admin" and target.mfa_state == "disabled":
        # The database refuses an administrator with no factor; refuse earlier
        # with a message the panel can show.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="mfa_required_for_role"
        )
    if target.role == "admin":
        await admin_service.ensure_not_last_active_admin(db, target)

    was = target.role
    target.role = payload.role
    await audit.record(
        db,
        "admin.user.role_changed",
        actor=auth.user,
        target_type="user",
        target_id=target.id,
        request=request,
        metadata={"from": was, "to": payload.role},
    )
    await db.commit()
    return await admin_service.user_out(db, target)


@router.post(
    "/users/{user_id}/sessions/revoke",
    response_model=AdminRevokedOut,
    dependencies=[Depends(verify_csrf)],
)
async def revoke_sessions(
    user_id: uuid.UUID,
    request: Request,
    auth: AdminStepUp,
    db: SessionDep,
) -> AdminRevokedOut:
    target = await admin_service.lock_user(db, user_id)
    live = await db.scalar(
        select(func.count())
        .select_from(UserSession)
        .where(
            UserSession.user_id == target.id,
            UserSession.revoked_at.is_(None),
        )
    )
    revoked = int(live or 0)
    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == target.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=_utcnow())
    )
    await audit.record(
        db,
        "admin.user.sessions_revoked",
        actor=auth.user,
        target_type="user",
        target_id=target.id,
        request=request,
        metadata={"sessions": revoked},
    )
    await db.commit()
    return AdminRevokedOut(revoked=revoked)


@router.post(
    "/users/{user_id}/mfa/reset",
    response_model=AdminUserOut,
    dependencies=[Depends(verify_csrf)],
)
async def reset_mfa(
    user_id: uuid.UUID,
    request: Request,
    auth: AdminStepUp,
    db: SessionDep,
) -> AdminUserOut:
    target = await admin_service.lock_user(db, user_id)
    if target.mfa_state == "disabled":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="mfa_not_enabled"
        )

    # An administrator may never be left without a factor, so their reset lands
    # in "pending": the next sign-in can only reach enrolment until a new device
    # is confirmed.
    target.mfa_state = "pending" if target.is_admin else "disabled"
    target.mfa_secret_enc = None
    target.mfa_confirmed_at = None
    target.last_totp_step = None
    await db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == target.id))
    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == target.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=_utcnow())
    )
    await audit.record(
        db,
        "admin.user.mfa_reset",
        actor=auth.user,
        target_type="user",
        target_id=target.id,
        request=request,
        metadata={"email": target.email},
    )
    await db.commit()
    return await admin_service.user_out(db, target)


__all__ = ["router"]
