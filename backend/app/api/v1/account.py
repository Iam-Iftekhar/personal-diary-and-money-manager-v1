"""The signed-in person's own account: profile, preferences and second factor."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete

from app.api.deps import (
    CurrentAuth,
    FreshAuth,
    ReadyAuth,
    SessionDep,
    clear_session_cookies,
    utcnow,
    verify_csrf,
)
from app.core.security import (
    decrypt_secret,
    encrypt_secret,
    generate_recovery_codes,
    hash_recovery_code,
    new_totp_secret,
    qr_svg_data_uri,
    totp_step,
    totp_uri,
    verify_password,
)
from app.models import MfaRecoveryCode, User
from app.schemas.auth import (
    EnrolmentOut,
    MfaConfirmIn,
    PasswordOnlyIn,
    ProfileUpdateIn,
    RecoveryCodesOut,
    UserOut,
)
from app.services import audit
from app.services import export as export_service

router = APIRouter(prefix="/api/v1/me", tags=["account"])


async def _replace_recovery_codes(db: SessionDep, user: User) -> list[str]:
    await db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user.id))
    codes = generate_recovery_codes()
    for code in codes:
        db.add(MfaRecoveryCode(user_id=user.id, code_hash=hash_recovery_code(code)))
    return codes


@router.get("", response_model=UserOut)
async def read_me(auth: CurrentAuth) -> User:
    return auth.user


@router.patch("", response_model=UserOut, dependencies=[Depends(verify_csrf)])
async def update_me(
    payload: ProfileUpdateIn,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> User:
    changed: dict[str, object] = {}
    if payload.display_name is not None and payload.display_name != auth.user.display_name:
        auth.user.display_name = payload.display_name
        changed["display_name"] = payload.display_name
    if payload.timezone is not None and payload.timezone != auth.user.timezone:
        auth.user.timezone = payload.timezone
        changed["timezone"] = payload.timezone
    if payload.week_starts_on is not None and payload.week_starts_on != auth.user.week_starts_on:
        auth.user.week_starts_on = payload.week_starts_on
        changed["week_starts_on"] = payload.week_starts_on

    if changed:
        await audit.record(
            db, "account.profile.updated", actor=auth.user, request=request, metadata=changed
        )
        await db.commit()
    return auth.user


@router.post(
    "/mfa/enrol",
    response_model=EnrolmentOut,
    dependencies=[Depends(verify_csrf)],
)
async def enrol_mfa(
    request: Request,
    auth: CurrentAuth,
    db: SessionDep,
) -> EnrolmentOut:
    if auth.user.mfa_state == "enabled":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="mfa_already_enabled"
        )

    secret = new_totp_secret()
    auth.user.mfa_secret_enc = encrypt_secret(secret.encode("utf-8"))
    auth.user.mfa_state = "pending"
    auth.user.mfa_confirmed_at = None
    await audit.record(db, "auth.mfa.enrolment_started", actor=auth.user, request=request)
    await db.commit()

    uri = totp_uri(secret, auth.user.email)
    return EnrolmentOut(
        secret=secret,
        otpauth_uri=uri,
        qr_data_uri=qr_svg_data_uri(uri),
    )


@router.delete(
    "/mfa/enrolment",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def cancel_enrolment(
    request: Request,
    auth: CurrentAuth,
    db: SessionDep,
) -> None:
    """Abandon a half-finished enrolment instead of leaving the account stuck."""
    if auth.user.mfa_state != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="no_pending_enrolment"
        )

    auth.user.mfa_state = "disabled"
    auth.user.mfa_secret_enc = None
    auth.user.mfa_confirmed_at = None
    auth.user.last_totp_step = None
    await audit.record(db, "auth.mfa.enrolment_cancelled", actor=auth.user, request=request)
    await db.commit()


@router.post(
    "/mfa/confirm",
    response_model=RecoveryCodesOut,
    dependencies=[Depends(verify_csrf)],
)
async def confirm_mfa(
    payload: MfaConfirmIn,
    request: Request,
    auth: CurrentAuth,
    db: SessionDep,
) -> RecoveryCodesOut:
    if auth.user.mfa_state != "pending" or auth.user.mfa_secret_enc is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="no_pending_enrolment"
        )

    secret = decrypt_secret(auth.user.mfa_secret_enc).decode("ascii")
    step = totp_step(secret, payload.code)
    if step is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid_code")
    if auth.user.last_totp_step is not None and step <= auth.user.last_totp_step:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid_code")

    now = utcnow()
    auth.user.mfa_state = "enabled"
    auth.user.mfa_confirmed_at = now
    auth.user.last_totp_step = step
    # The code just proved possession of the factor, so this session is fresh.
    auth.session.second_factor_at = now
    auth.session.reauthenticated_at = now

    codes = await _replace_recovery_codes(db, auth.user)
    await audit.record(db, "auth.mfa.enabled", actor=auth.user, request=request)
    await db.commit()
    return RecoveryCodesOut(recovery_codes=codes)


@router.post(
    "/mfa/disable",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def disable_mfa(
    payload: PasswordOnlyIn,
    request: Request,
    auth: FreshAuth,
    db: SessionDep,
) -> None:
    if auth.user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="admin_mfa_required"
        )
    if auth.user.mfa_state != "enabled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="mfa_not_enabled"
        )
    if not verify_password(auth.user.password_hash, payload.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_credentials"
        )

    auth.user.mfa_state = "disabled"
    auth.user.mfa_secret_enc = None
    auth.user.mfa_confirmed_at = None
    auth.user.last_totp_step = None
    await db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == auth.user.id))
    await audit.record(db, "auth.mfa.disabled", actor=auth.user, request=request)
    await db.commit()


@router.post(
    "/mfa/recovery-codes",
    response_model=RecoveryCodesOut,
    dependencies=[Depends(verify_csrf)],
)
async def regenerate_recovery_codes(
    payload: PasswordOnlyIn,
    request: Request,
    auth: FreshAuth,
    db: SessionDep,
) -> RecoveryCodesOut:
    if auth.user.mfa_state != "enabled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="mfa_not_enabled"
        )
    if not verify_password(auth.user.password_hash, payload.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_credentials"
        )

    codes = await _replace_recovery_codes(db, auth.user)
    await audit.record(db, "auth.mfa.recovery_codes_regenerated", actor=auth.user, request=request)
    await db.commit()
    return RecoveryCodesOut(recovery_codes=codes)


@router.delete(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_account(
    payload: PasswordOnlyIn,
    request: Request,
    response: Response,
    auth: FreshAuth,
    db: SessionDep,
) -> None:
    if not verify_password(auth.user.password_hash, payload.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_credentials"
        )

    # Keep the record of the deletion; the actor reference is set to NULL by the
    # foreign key once the user row is gone.
    await audit.record(
        db,
        "account.deleted",
        actor_role=auth.user.role,
        target_type="user",
        target_id=auth.user.id,
        request=request,
        metadata={"email": auth.user.email},
    )
    await db.delete(auth.user)
    await db.commit()
    # Rows cascade with the account; the archives on disk do not, so they are
    # removed explicitly rather than left behind.
    export_service.purge_user(auth.user.id)
    clear_session_cookies(response)
