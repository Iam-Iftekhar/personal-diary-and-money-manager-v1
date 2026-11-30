"""Request dependencies: the session, CSRF, admin and step-up guards.

The guards are the place the rules live, so every route inherits them rather
than repeating them:

* a suspended account is rejected on *every* request, not just at sign-in;
* a state-changing request must carry the CSRF token twice (cookie + header)
  and, when present, a same-origin ``Origin``;
* an admin session is only trusted when a second factor was actually presented;
* sensitive operations additionally require a re-authentication within five
  minutes.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings, get_settings
from app.core.security import constant_time_equals, new_token, token_digest
from app.db.session import get_session
from app.models import User, UserSession

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

STALE_AFTER_SECONDS = 60


def utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


@dataclass(slots=True)
class AuthContext:
    user: User
    session: UserSession


def _unauthorised(reason: str = "authentication_required") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=reason,
        headers={"WWW-Authenticate": "Session"},
    )


async def get_auth(request: Request, db: SessionDep) -> AuthContext:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie)
    if not token:
        raise _unauthorised()

    result = await db.execute(
        select(UserSession)
        .options(selectinload(UserSession.user))
        .where(UserSession.token_hash == token_digest(token))
    )
    session_row = result.scalar_one_or_none()
    if session_row is None or session_row.revoked_at is not None:
        raise _unauthorised()

    now = utcnow()
    if session_row.expires_at <= now:
        raise _unauthorised()
    if session_row.user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="account_inactive"
        )

    if session_row.last_used_at is None or (now - session_row.last_used_at).total_seconds() > (
        STALE_AFTER_SECONDS
    ):
        session_row.last_used_at = now
        await db.commit()

    return AuthContext(user=session_row.user, session=session_row)


CurrentAuth = Annotated[AuthContext, Depends(get_auth)]


def verify_csrf(request: Request) -> None:
    settings = get_settings()
    cookie = request.cookies.get(settings.csrf_cookie)
    header = request.headers.get("x-csrf-token")
    if not cookie or not header or not constant_time_equals(cookie, header):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="csrf_failed")

    origin = request.headers.get("origin")
    if origin is not None and origin not in settings.allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="origin_not_allowed"
        )


async def require_admin(auth: CurrentAuth) -> AuthContext:
    if not auth.user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="admin_required")
    if auth.session.second_factor_at is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="mfa_required")
    return auth


AdminAuth = Annotated[AuthContext, Depends(require_admin)]


def require_mfa_ready(auth: CurrentAuth) -> AuthContext:
    """A pending enrolment session may only reach the enrolment endpoints."""
    if auth.user.mfa_state == "pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="mfa_enrolment_required"
        )
    return auth


ReadyAuth = Annotated[AuthContext, Depends(require_mfa_ready)]


def require_fresh_auth(auth: CurrentAuth) -> AuthContext:
    settings = get_settings()
    stamped = auth.session.reauthenticated_at
    if stamped is None:
        raise _unauthorised("reauth_required")
    if (utcnow() - stamped).total_seconds() > settings.step_up_window_seconds:
        raise _unauthorised("reauth_required")
    return auth


FreshAuth = Annotated[AuthContext, Depends(require_fresh_auth)]


async def require_admin_step_up(auth: AdminAuth, _fresh: FreshAuth) -> AuthContext:
    """An admin change: admin role, a presented factor, and a recent re-auth.

    Both guards run against the same cached ``get_auth`` result, so this is one
    session lookup, not two. The order matters: a non-admin gets 403 before any
    question about freshness, and an admin without a factor gets ``mfa_required``
    rather than a step-up prompt they could not satisfy.
    """
    return auth


AdminStepUp = Annotated[AuthContext, Depends(require_admin_step_up)]


async def require_ready_fresh(auth: ReadyAuth, _fresh: FreshAuth) -> AuthContext:
    """A finished enrolment *and* a recent step-up — for exports and deletion."""
    return auth


ReadyFreshAuth = Annotated[AuthContext, Depends(require_ready_fresh)]


# ---------------------------------------------------------------------- cookies


def issue_csrf_cookie(response: Response) -> str:
    settings = get_settings()
    token = new_token(24)
    response.set_cookie(
        settings.csrf_cookie,
        token,
        max_age=settings.session_ttl_days * 24 * 3600,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    return token


def issue_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.session_cookie,
        token,
        max_age=settings.session_ttl_days * 24 * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def clear_session_cookies(response: Response) -> None:
    """Forget the session but hand back a fresh CSRF token.

    The signing-out browser immediately needs a token for the next sign-in
    form, and rotating it here costs nothing.
    """
    settings = get_settings()
    response.delete_cookie(settings.session_cookie, path="/")
    issue_csrf_cookie(response)
