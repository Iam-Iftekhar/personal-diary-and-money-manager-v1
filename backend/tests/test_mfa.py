"""API — MFA: enrolment, challenge semantics, replay, recovery codes, step-up."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pyotp
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from api_helpers import (
    PASSWORD,
    csrf_headers,
    login,
    register,
    set_user_fields,
)
from app.api.deps import AuthContext, require_admin
from app.core.config import get_settings


def code_for(secret: str, offset: int = 0) -> str:
    step = int(time.time()) // 30
    return pyotp.TOTP(secret).at((step + offset) * 30)


async def enrol(client) -> dict[str, str]:
    response = await client.post("/api/v1/me/mfa/enrol", headers=csrf_headers(client))
    assert response.status_code == 200, response.text
    return response.json()


async def confirm(client, secret: str, offset: int = 0):
    return await client.post(
        "/api/v1/me/mfa/confirm",
        json={"code": code_for(secret, offset)},
        headers=csrf_headers(client),
    )


async def start_challenge(client, email: str = "ada@example.com") -> str:
    response = await login(client, email=email)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mfa_required"] is True
    assert body.get("user") is None
    assert "ifty_session" not in response.headers.get("set-cookie", "")
    return str(body["challenge"])


async def verify(client, challenge: str, code: str):
    return await client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge": challenge, "code": code},
        headers=csrf_headers(client),
    )


async def enable_mfa(client) -> tuple[str, list[str]]:
    enrolment = await enrol(client)
    response = await confirm(client, enrolment["secret"])
    assert response.status_code == 200, response.text
    return enrolment["secret"], response.json()["recovery_codes"]


async def test_enrolment_returns_secret_uri_and_qr(client) -> None:
    await register(client)
    enrolment = await enrol(client)

    assert len(enrolment["secret"]) == 32
    assert enrolment["otpauth_uri"].startswith("otpauth://totp/")
    assert "issuer=Ifty" in enrolment["otpauth_uri"]
    assert enrolment["qr_data_uri"].startswith("data:image/svg+xml;base64,")

    me = await client.get("/api/v1/me")
    assert me.json()["mfa_state"] == "pending"


async def test_an_abandoned_enrolment_can_be_cancelled(client) -> None:
    await register(client)
    await enrol(client)

    cancelled = await client.delete(
        "/api/v1/me/mfa/enrolment", headers=csrf_headers(client)
    )
    assert cancelled.status_code == 204

    me = await client.get("/api/v1/me")
    assert me.json()["mfa_state"] == "disabled"
    assert (await client.get("/api/v1/auth/sessions")).status_code == 200


async def test_confirmation_rejects_a_wrong_code(client) -> None:
    await register(client)
    await enrol(client)

    response = await confirm(client, "JBSWY3DPEHPK3PXP")
    assert response.status_code == 400
    assert response.json()["detail"] == "invalid_code"
    assert (await client.get("/api/v1/me")).json()["mfa_state"] == "pending"


async def test_confirmation_returns_ten_recovery_codes(client) -> None:
    await register(client)
    _, codes = await enable_mfa(client)

    assert len(codes) == 10
    assert len(set(codes)) == 10
    assert (await client.get("/api/v1/me")).json()["mfa_state"] == "enabled"


async def test_second_enrolment_is_refused(client) -> None:
    await register(client)
    await enable_mfa(client)

    response = await client.post("/api/v1/me/mfa/enrol", headers=csrf_headers(client))
    assert response.status_code == 409
    assert response.json()["detail"] == "mfa_already_enabled"


async def test_login_requires_the_second_factor(client) -> None:
    await register(client)
    secret, _ = await enable_mfa(client)
    await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    challenge = await start_challenge(client)
    assert challenge

    verified = await verify(client, challenge, code_for(secret, 1))
    assert verified.status_code == 200, verified.text
    assert verified.json()["user"]["mfa_state"] == "enabled"
    assert (await client.get("/api/v1/me")).status_code == 200


async def test_a_code_cannot_be_replayed(client) -> None:
    await register(client)
    secret, _ = await enable_mfa(client)
    await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    used = code_for(secret, 1)
    challenge = await start_challenge(client)
    assert (await verify(client, challenge, used)).status_code == 200

    await client.post("/api/v1/auth/logout", headers=csrf_headers(client))
    replay_challenge = await start_challenge(client)
    replay = await verify(client, replay_challenge, used)

    assert replay.status_code == 401
    assert replay.json()["detail"] == "invalid_code"


async def test_a_challenge_is_single_use(client) -> None:
    await register(client)
    secret, _ = await enable_mfa(client)
    await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    challenge = await start_challenge(client)
    assert (await verify(client, challenge, code_for(secret, 1))).status_code == 200

    again = await verify(client, challenge, code_for(secret, 1))
    assert again.status_code == 401
    assert again.json()["detail"] == "challenge_expired"


async def test_a_suspended_account_cannot_finish_a_challenge(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    secret, _ = await enable_mfa(client)
    await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    challenge = await start_challenge(client)
    await set_user_fields(engine, "ada@example.com", status="suspended")

    response = await verify(client, challenge, code_for(secret, 1))

    assert response.status_code == 403
    assert response.json()["detail"] == "account_inactive"
    assert (await client.get("/api/v1/me")).status_code == 401


async def test_an_expired_challenge_is_refused(client, engine: AsyncEngine) -> None:
    await register(client)
    secret, _ = await enable_mfa(client)
    await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    challenge = await start_challenge(client)
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE mfa_challenges SET expires_at = now() - interval '1 second'")
        )

    response = await verify(client, challenge, code_for(secret, 1))
    assert response.status_code == 401
    assert response.json()["detail"] == "challenge_expired"


async def test_five_failures_exhaust_the_challenge(client, engine: AsyncEngine) -> None:
    await register(client)
    secret, _ = await enable_mfa(client)
    await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    challenge = await start_challenge(client)
    for _ in range(get_settings().mfa_attempt_limit):
        response = await verify(client, challenge, "000000")
        assert response.status_code == 401

    async with engine.begin() as conn:
        consumed = await conn.execute(
            text("SELECT consumed_at FROM mfa_challenges ORDER BY created_at DESC LIMIT 1")
        )
        assert consumed.scalar_one() is not None

    # The account is rate limited as well, so even a correct code waits.
    blocked = await verify(client, challenge, code_for(secret, 1))
    assert blocked.status_code in (401, 429)


async def test_recovery_code_works_once(client) -> None:
    await register(client)
    _, codes = await enable_mfa(client)
    await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    challenge = await start_challenge(client)
    first = await verify(client, challenge, codes[0])
    assert first.status_code == 200, first.text

    await client.post("/api/v1/auth/logout", headers=csrf_headers(client))
    second_challenge = await start_challenge(client)
    reused = await verify(client, second_challenge, codes[0])

    assert reused.status_code == 401
    assert reused.json()["detail"] == "invalid_code"


async def test_regenerating_recovery_codes_requires_the_password(client) -> None:
    await register(client)
    await enable_mfa(client)

    wrong = await client.post(
        "/api/v1/me/mfa/recovery-codes",
        json={"password": "not the password"},
        headers=csrf_headers(client),
    )
    assert wrong.status_code == 401

    fresh = await client.post(
        "/api/v1/me/mfa/recovery-codes",
        json={"password": PASSWORD},
        headers=csrf_headers(client),
    )
    assert fresh.status_code == 200
    assert len(fresh.json()["recovery_codes"]) == 10


async def test_admin_cannot_disable_mfa(client, engine: AsyncEngine) -> None:
    await register(client)
    await enable_mfa(client)
    await set_user_fields(engine, "ada@example.com", role="admin")

    response = await client.post(
        "/api/v1/me/mfa/disable",
        json={"password": PASSWORD},
        headers=csrf_headers(client),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "admin_mfa_required"


async def test_disable_requires_a_fresh_session(client, engine: AsyncEngine) -> None:
    await register(client)
    await enable_mfa(client)

    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE sessions SET reauthenticated_at = now() - interval '6 minutes'")
        )

    stale = await client.post(
        "/api/v1/me/mfa/disable",
        json={"password": PASSWORD},
        headers=csrf_headers(client),
    )
    assert stale.status_code == 401
    assert stale.json()["detail"] == "reauth_required"

    reauthed = await client.post(
        "/api/v1/auth/reauth",
        json={"password": PASSWORD, "code": code_for(await _secret(engine), 1)},
        headers=csrf_headers(client),
    )
    assert reauthed.status_code == 204, reauthed.text

    disabled = await client.post(
        "/api/v1/me/mfa/disable",
        json={"password": PASSWORD},
        headers=csrf_headers(client),
    )
    assert disabled.status_code == 204
    assert (await client.get("/api/v1/me")).json()["mfa_state"] == "disabled"


async def _secret(engine: AsyncEngine) -> str:
    from app.core.security import decrypt_secret

    async with engine.begin() as conn:
        blob = await conn.execute(text("SELECT mfa_secret_enc FROM users LIMIT 1"))
        raw = blob.scalar_one()
    return decrypt_secret(bytes(raw)).decode("ascii")


async def test_admin_guard_requires_a_second_factor() -> None:
    auth = AuthContext(
        user=SimpleNamespace(is_admin=True),  # type: ignore[arg-type]
        session=SimpleNamespace(second_factor_at=None),  # type: ignore[arg-type]
    )
    with pytest.raises(Exception) as caught:
        await require_admin(auth)  # type: ignore[arg-type]

    assert getattr(caught.value, "detail", None) == "mfa_required"
