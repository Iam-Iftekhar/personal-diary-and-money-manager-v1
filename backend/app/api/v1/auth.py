"""Sign-in, second factor, password and session endpoints."""

from __future__ import annotations

import datetime
import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentAuth,
    SessionDep,
    clear_session_cookies,
    issue_csrf_cookie,
    issue_session_cookie,
    utcnow,
    verify_csrf,
)
from app.core.config import get_settings
from app.core.security import (
    decrypt_secret,
    hash_password,
    hash_recovery_code,
    new_token,
    password_needs_rehash,
    token_digest,
    totp_step,
    verify_password,
    verify_password_dummy,
)
from app.models import MfaChallenge, MfaRecoveryCode, PasswordResetToken, User, UserSession
from app.schemas.auth import (
    ForgotPasswordIn,
    LoginIn,
    MfaVerifyIn,
    PasswordChangeIn,
    ReauthIn,
    RegisterIn,
    ResetPasswordIn,
    SessionListOut,
    SessionOut,
    UserOut,
)
from app.services import audit
from app.services.rate_limit import limiter
from app.services.seed import seed_new_user

logger = logging.getLogger("ifty.auth")

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

IP_UNKNOWN = "unknown"


def _client_ip(request: Request) -> str:
    return request.client.host if request.client is not None else IP_UNKNOWN


def _failure_key(scope: str, email: str, request: Request) -> str:
    return f"{scope}:{email}:{_client_ip(request)}"


def _retry_after(key: str) -> int | None:
    settings = get_settings()
    return limiter.retry_after(
        key, settings.login_failure_limit, settings.login_failure_window_seconds
    )


def _too_many(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="too_many_attempts",
        headers={"Retry-After": str(retry_after)},
    )


async def _create_session(
    db: AsyncSession,
    user: User,
    request: Request,
    *,
    second_factor: bool,
) -> str:
    settings = get_settings()
    token = new_token()
    now = utcnow()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=token_digest(token),
            user_agent=audit.client_user_agent(request),
            ip_hash=audit.client_ip_hash(request),
            second_factor_at=now if second_factor else None,
            # A completed sign-in counts as fresh; the step-up window starts here
            # and only needs renewing for sensitive actions later on.
            reauthenticated_at=now,
            last_used_at=now,
            expires_at=now + datetime.timedelta(days=settings.session_ttl_days),
        )
    )
    user.last_login_at = now
    await db.flush()
    return token


async def _consume_second_factor(db: AsyncSession, user: User, code: str) -> bool:
    """Accept a TOTP code or a recovery code exactly once.

    A TOTP step that is not greater than the last accepted one is refused, so a
    code cannot be replayed inside its own 30-second window.
    """
    if user.mfa_state != "enabled" or user.mfa_secret_enc is None:
        return False

    cleaned = "".join(character for character in code if character.isdigit())
    if len(cleaned) == 6:
        secret = decrypt_secret(user.mfa_secret_enc).decode("ascii")
        step = totp_step(secret, cleaned)
        if step is None:
            return False
        if user.last_totp_step is not None and step <= user.last_totp_step:
            return False
        user.last_totp_step = step
        return True

    digest = hash_recovery_code(code)
    result = await db.execute(
        select(MfaRecoveryCode).where(
            MfaRecoveryCode.user_id == user.id,
            MfaRecoveryCode.code_hash == digest,
            MfaRecoveryCode.used_at.is_(None),
        )
    )
    recovery = result.scalar_one_or_none()
    if recovery is None:
        return False
    recovery.used_at = utcnow()
    return True


@router.get("/csrf", summary="Issue a CSRF cookie for sign-in forms")
async def csrf_token(response: Response) -> dict[str, str]:
    return {"csrf_token": issue_csrf_cookie(response)}


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=UserOut,
    dependencies=[Depends(verify_csrf)],
)
async def register(
    payload: RegisterIn,
    request: Request,
    response: Response,
    db: SessionDep,
) -> User:
    email = str(payload.email).lower()
    if email == payload.password.strip().lower():
        raise HTTPException(status_code=422, detail="password_matches_email")

    existing = await db.scalar(select(User.id).where(User.email == email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="email_taken")

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
    )
    db.add(user)
    await db.flush()
    await seed_new_user(db, user)

    token = await _create_session(db, user, request, second_factor=False)
    await audit.record(db, "auth.register", actor=user, request=request)
    await db.commit()

    issue_session_cookie(response, token)
    issue_csrf_cookie(response)
    return user


@router.post(
    "/login",
    dependencies=[Depends(verify_csrf)],
    responses={429: {"description": "Too many attempts"}},
)
async def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    db: SessionDep,
) -> dict[str, Any]:
    email = str(payload.email).lower()
    key = _failure_key("login", email, request)
    retry_after = _retry_after(key)
    if retry_after is not None:
        raise _too_many(retry_after)

    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        verify_password_dummy(payload.password)
        limiter.record_failure(key, get_settings().login_failure_window_seconds)
        await audit.record(
            db,
            "auth.login.failed",
            request=request,
            metadata={"email": email, "reason": "unknown_account"},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_credentials"
        )

    if not verify_password(user.password_hash, payload.password):
        limiter.record_failure(key, get_settings().login_failure_window_seconds)
        await audit.record(
            db,
            "auth.login.failed",
            actor=user,
            request=request,
            metadata={"reason": "bad_password"},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_credentials"
        )

    if user.status != "active":
        await audit.record(db, "auth.login.blocked", actor=user, request=request)
        await db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="account_inactive")

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    if user.mfa_state == "enabled":
        settings = get_settings()
        challenge = new_token()
        db.add(
            MfaChallenge(
                user_id=user.id,
                token_hash=token_digest(challenge),
                expires_at=utcnow()
                + datetime.timedelta(seconds=settings.mfa_challenge_ttl_seconds),
                ip_hash=audit.client_ip_hash(request),
            )
        )
        await audit.record(db, "auth.mfa.challenge", actor=user, request=request)
        await db.commit()
        return {"mfa_required": True, "challenge": challenge}

    limiter.clear(key)
    token = await _create_session(db, user, request, second_factor=False)
    await audit.record(db, "auth.login", actor=user, request=request)
    await db.commit()

    issue_session_cookie(response, token)
    issue_csrf_cookie(response)
    return {"mfa_required": False, "user": UserOut.model_validate(user).model_dump(mode="json")}


@router.post(
    "/mfa/verify",
    dependencies=[Depends(verify_csrf)],
    responses={429: {"description": "Too many attempts"}},
)
async def verify_mfa(
    payload: MfaVerifyIn,
    request: Request,
    response: Response,
    db: SessionDep,
) -> dict[str, Any]:
    settings = get_settings()
    challenge = await db.scalar(
        select(MfaChallenge).where(MfaChallenge.token_hash == token_digest(payload.challenge))
    )
    if (
        challenge is None
        or challenge.consumed_at is not None
        or challenge.expires_at <= utcnow()
        or challenge.attempts >= settings.mfa_attempt_limit
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="challenge_expired"
        )

    user = await db.get(User, challenge.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="challenge_expired"
        )

    # A suspended account must not be able to finish a sign-in that began while
    # it was still active.
    if user.status != "active":
        await audit.record(db, "auth.login.blocked", actor=user, request=request)
        await db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="account_inactive")

    key = _failure_key("mfa", user.email, request)
    retry_after = _retry_after(key)
    if retry_after is not None:
        raise _too_many(retry_after)

    if not await _consume_second_factor(db, user, payload.code):
        challenge.attempts += 1
        limiter.record_failure(key, settings.login_failure_window_seconds)
        await audit.record(
            db,
            "auth.mfa.failed",
            actor=user,
            request=request,
            metadata={"attempts": challenge.attempts},
        )
        if challenge.attempts >= settings.mfa_attempt_limit:
            challenge.consumed_at = utcnow()
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_code"
        )

    challenge.consumed_at = utcnow()
    limiter.clear(key)
    token = await _create_session(db, user, request, second_factor=True)
    await audit.record(db, "auth.login", actor=user, request=request, metadata={"mfa": True})
    await db.commit()

    issue_session_cookie(response, token)
    issue_csrf_cookie(response)
    return {"mfa_required": False, "user": UserOut.model_validate(user).model_dump(mode="json")}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(verify_csrf)])
async def logout(
    request: Request,
    response: Response,
    auth: CurrentAuth,
    db: SessionDep,
) -> None:
    auth.session.revoked_at = utcnow()
    await audit.record(db, "auth.logout", actor=auth.user, request=request)
    await db.commit()
    clear_session_cookies(response)


@router.post("/reauth", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(verify_csrf)])
async def reauthenticate(
    payload: ReauthIn,
    request: Request,
    auth: CurrentAuth,
    db: SessionDep,
) -> None:
    settings = get_settings()
    key = _failure_key("reauth", auth.user.email, request)
    retry_after = _retry_after(key)
    if retry_after is not None:
        raise _too_many(retry_after)

    valid = verify_password(auth.user.password_hash, payload.password)
    if valid and auth.user.mfa_state == "enabled":
        code = payload.code or ""
        valid = bool(code) and await _consume_second_factor(db, auth.user, code)
    if not valid:
        limiter.record_failure(key, settings.login_failure_window_seconds)
        await audit.record(db, "auth.reauth.failed", actor=auth.user, request=request)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_credentials"
        )

    limiter.clear(key)
    now = utcnow()
    auth.session.reauthenticated_at = now
    if auth.user.mfa_state == "enabled":
        auth.session.second_factor_at = now
    await audit.record(db, "auth.reauth", actor=auth.user, request=request)
    await db.commit()


@router.post(
    "/password", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(verify_csrf)]
)
async def change_password(
    payload: PasswordChangeIn,
    request: Request,
    auth: CurrentAuth,
    db: SessionDep,
) -> None:
    if not verify_password(auth.user.password_hash, payload.current_password):
        await audit.record(db, "auth.password.change_failed", actor=auth.user, request=request)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_credentials"
        )

    auth.user.password_hash = hash_password(payload.new_password)
    auth.user.password_changed_at = utcnow()
    auth.session.reauthenticated_at = utcnow()
    # Any outstanding reset link stops working once the password is changed.
    await db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == auth.user.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=utcnow())
    )
    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == auth.user.id,
            UserSession.id != auth.session.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
    )
    await audit.record(db, "auth.password.changed", actor=auth.user, request=request)
    await db.commit()


@router.post(
    "/password/forgot",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def forgot_password(
    payload: ForgotPasswordIn,
    request: Request,
    db: SessionDep,
) -> None:
    """Always answers the same way, whether or not the address is registered."""
    settings = get_settings()
    email = str(payload.email).lower()
    key = _failure_key("forgot", email, request)
    if _retry_after(key) is not None:
        return

    limiter.record_failure(key, settings.login_failure_window_seconds)

    user = await db.scalar(select(User).where(User.email == email))
    if user is None or user.status != "active":
        await db.commit()
        return

    # Only the newest link may be used; requesting another invalidates the last.
    await db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=utcnow())
    )

    token = new_token()
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=token_digest(token),
            expires_at=utcnow() + datetime.timedelta(minutes=settings.reset_token_ttl_minutes),
            requested_ip_hash=audit.client_ip_hash(request),
        )
    )
    await audit.record(db, "auth.password.reset_requested", actor=user, request=request)
    await db.commit()

    # No mail transport is wired yet; the link is written to the server log so a
    # single-operator development install can complete the flow. A transport
    # would replace this line with a send.
    logger.info(
        "password reset for %s: %s/auth/reset-password?token=%s",
        user.email,
        settings.app_base_url.rstrip("/"),
        token,
    )


@router.post(
    "/password/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def reset_password(
    payload: ResetPasswordIn,
    request: Request,
    db: SessionDep,
) -> None:
    reset = await db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_digest(payload.token)
        )
    )
    if reset is None or reset.used_at is not None or reset.expires_at <= utcnow():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="invalid_reset_token"
        )

    user = await db.get(User, reset.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="invalid_reset_token"
        )

    reset.used_at = utcnow()
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = utcnow()
    await db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.id != reset.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=utcnow())
    )
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    await audit.record(db, "auth.password.reset", actor=user, request=request)
    await db.commit()


@router.get("/sessions", response_model=SessionListOut)
async def list_sessions(auth: CurrentAuth, db: SessionDep) -> SessionListOut:
    now = utcnow()
    result = await db.execute(
        select(UserSession)
        .where(
            UserSession.user_id == auth.user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.created_at.desc())
    )
    rows = result.scalars().all()
    return SessionListOut(
        sessions=[SessionOut.model_validate(row) for row in rows],
        current_session_id=auth.session.id,
    )


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def revoke_session(
    session_id: uuid.UUID,
    request: Request,
    response: Response,
    auth: CurrentAuth,
    db: SessionDep,
) -> None:
    row = await db.get(UserSession, session_id)
    if row is None or row.user_id != auth.user.id or row.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="session_not_found")

    row.revoked_at = utcnow()
    await audit.record(
        db,
        "auth.session.revoked",
        actor=auth.user,
        target_type="session",
        target_id=row.id,
        request=request,
    )
    await db.commit()
    if row.id == auth.session.id:
        clear_session_cookies(response)


@router.post(
    "/sessions/revoke-others",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def revoke_other_sessions(
    request: Request,
    auth: CurrentAuth,
    db: SessionDep,
) -> None:
    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == auth.user.id,
            UserSession.id != auth.session.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
    )
    await audit.record(db, "auth.session.revoked_others", actor=auth.user, request=request)
    await db.commit()

