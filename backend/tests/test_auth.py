"""API — auth: registration, sign-in, CSRF, rate limits, passwords, sessions."""

from __future__ import annotations

import logging
import re

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from api_helpers import (
    OTHER_PASSWORD,
    PASSWORD,
    count_rows,
    csrf_headers,
    fetch_user,
    login,
    open_client,
    register,
    set_user_fields,
)


async def test_register_sets_httponly_session_cookie(client) -> None:
    response = await register(client)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email"] == "ada@example.com"
    assert body["role"] == "user"
    assert body["mfa_state"] == "disabled"
    assert body["currency"] == "BDT"

    cookie = response.headers["set-cookie"].lower()
    assert "ifty_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie


async def test_register_seeds_accounts_and_categories(client, engine: AsyncEngine) -> None:
    await register(client)

    assert await count_rows(engine, "accounts", "ada@example.com") == 2
    assert await count_rows(engine, "categories", "ada@example.com") == 9


async def test_register_rejects_duplicate_email(client) -> None:
    await register(client)
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "ada@example.com", "password": PASSWORD, "display_name": "Ada again"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "email_taken"


async def test_register_rejects_short_password(client) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "short@example.com", "password": "short", "display_name": "S"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 422


async def test_login_succeeds_and_returns_user(client) -> None:
    await register(client)
    response = await login(client, email="ada@example.com")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mfa_required"] is False
    assert body["user"]["display_name"] == "Ada"


async def test_login_with_wrong_password_is_generic(client) -> None:
    await register(client)
    response = await login(client, email="ada@example.com", password="not the password")

    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_credentials"


async def test_login_with_unknown_email_is_indistinguishable(client) -> None:
    response = await login(client, email="nobody@example.com")

    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_credentials"


async def test_login_rate_limit_returns_retry_after(client) -> None:
    await register(client)
    for _ in range(5):
        failed = await login(client, email="ada@example.com", password="wrong password")
        assert failed.status_code == 401

    blocked = await login(client, email="ada@example.com", password="wrong password")

    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "too_many_attempts"
    assert int(blocked.headers["retry-after"]) > 0


async def test_mutation_without_csrf_header_is_refused(client) -> None:
    await register(client)
    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 403
    assert response.json()["detail"] == "csrf_failed"


async def test_foreign_origin_is_refused(client) -> None:
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "ada@example.com", "password": PASSWORD},
        headers={**csrf_headers(client), "Origin": "https://evil.example"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "origin_not_allowed"


async def test_suspended_user_cannot_sign_in(client, engine: AsyncEngine) -> None:
    await register(client)
    await set_user_fields(engine, "ada@example.com", status="suspended")

    response = await login(client, email="ada@example.com")

    assert response.status_code == 403
    assert response.json()["detail"] == "account_inactive"


async def test_suspended_session_dies_immediately(client, engine: AsyncEngine) -> None:
    await register(client)
    assert (await client.get("/api/v1/me")).status_code == 200

    await set_user_fields(engine, "ada@example.com", status="suspended")

    response = await client.get("/api/v1/me")
    assert response.status_code == 403
    assert response.json()["detail"] == "account_inactive"


async def test_logout_revokes_the_session(client) -> None:
    await register(client)
    response = await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    assert response.status_code == 204
    assert (await client.get("/api/v1/me")).status_code == 401


async def test_password_change_revokes_other_sessions(client) -> None:
    await register(client)
    other = await open_client()
    try:
        assert (await login(other, email="ada@example.com")).status_code == 200

        changed = await client.post(
            "/api/v1/auth/password",
            json={"current_password": PASSWORD, "new_password": OTHER_PASSWORD},
            headers=csrf_headers(client),
        )
        assert changed.status_code == 204, changed.text

        assert (await client.get("/api/v1/me")).status_code == 200
        assert (await other.get("/api/v1/me")).status_code == 401
    finally:
        await other.aclose()


async def test_password_reset_token_is_single_use(client, caplog) -> None:
    await register(client)
    caplog.set_level(logging.INFO, logger="ifty.auth")

    forgot = await client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "ada@example.com"},
        headers=csrf_headers(client),
    )
    assert forgot.status_code == 204

    match = re.search(r"token=([A-Za-z0-9_\-]+)", caplog.text)
    assert match, "the reset link is written to the server log"
    token = match.group(1)

    first = await client.post(
        "/api/v1/auth/password/reset",
        json={"token": token, "new_password": OTHER_PASSWORD},
        headers=csrf_headers(client),
    )
    assert first.status_code == 204, first.text

    reused = await client.post(
        "/api/v1/auth/password/reset",
        json={"token": token, "new_password": PASSWORD},
        headers=csrf_headers(client),
    )
    assert reused.status_code == 400
    assert reused.json()["detail"] == "invalid_reset_token"

    # Every session is gone, and the new password is the one that works.
    assert (await client.get("/api/v1/me")).status_code == 401
    assert (
        await login(client, email="ada@example.com", password=OTHER_PASSWORD)
    ).status_code == 200


async def test_expired_reset_token_is_refused(client, caplog, engine: AsyncEngine) -> None:
    await register(client)
    caplog.set_level(logging.INFO, logger="ifty.auth")
    await client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "ada@example.com"},
        headers=csrf_headers(client),
    )
    match = re.search(r"token=([A-Za-z0-9_\-]+)", caplog.text)
    assert match

    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE password_reset_tokens SET expires_at = now() - interval '1 minute'")
        )

    response = await client.post(
        "/api/v1/auth/password/reset",
        json={"token": match.group(1), "new_password": OTHER_PASSWORD},
        headers=csrf_headers(client),
    )
    assert response.status_code == 400


async def test_requesting_a_new_reset_link_invalidates_the_old_one(client, caplog) -> None:
    await register(client)
    caplog.set_level(logging.INFO, logger="ifty.auth")

    for _ in range(2):
        asked = await client.post(
            "/api/v1/auth/password/forgot",
            json={"email": "ada@example.com"},
            headers=csrf_headers(client),
        )
        assert asked.status_code == 204

    tokens = re.findall(r"token=([A-Za-z0-9_\-]+)", caplog.text)
    assert len(tokens) == 2

    stale = await client.post(
        "/api/v1/auth/password/reset",
        json={"token": tokens[0], "new_password": OTHER_PASSWORD},
        headers=csrf_headers(client),
    )
    assert stale.status_code == 400
    assert stale.json()["detail"] == "invalid_reset_token"

    fresh = await client.post(
        "/api/v1/auth/password/reset",
        json={"token": tokens[1], "new_password": OTHER_PASSWORD},
        headers=csrf_headers(client),
    )
    assert fresh.status_code == 204, fresh.text


async def test_forgot_password_does_not_reveal_accounts(client) -> None:
    response = await client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "ghost@example.com"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 204
    assert response.content == b""


async def test_sessions_list_and_revoke(client) -> None:
    await register(client)
    other = await open_client()
    try:
        await login(other, email="ada@example.com")

        listing = await client.get("/api/v1/auth/sessions")
        assert listing.status_code == 200
        payload = listing.json()
        assert len(payload["sessions"]) == 2

        foreign_id = next(
            row["id"]
            for row in payload["sessions"]
            if row["id"] != payload["current_session_id"]
        )
        revoked = await client.delete(
            f"/api/v1/auth/sessions/{foreign_id}", headers=csrf_headers(client)
        )
        assert revoked.status_code == 204
        assert (await other.get("/api/v1/me")).status_code == 401

        missing = await client.delete(
            f"/api/v1/auth/sessions/{foreign_id}", headers=csrf_headers(client)
        )
        assert missing.status_code == 404
    finally:
        await other.aclose()


async def test_revoke_others_keeps_the_current_session(client) -> None:
    await register(client)
    other = await open_client()
    try:
        await login(other, email="ada@example.com")
        response = await client.post(
            "/api/v1/auth/sessions/revoke-others", headers=csrf_headers(client)
        )
        assert response.status_code == 204
        assert (await client.get("/api/v1/me")).status_code == 200
        assert (await other.get("/api/v1/me")).status_code == 401
    finally:
        await other.aclose()


async def test_unauthenticated_requests_are_401(client) -> None:
    assert (await client.get("/api/v1/me")).status_code == 401
    assert (await client.get("/api/v1/auth/sessions")).status_code == 401


async def test_passwords_are_hashed_with_argon2(client, engine: AsyncEngine) -> None:
    await register(client)
    row = await fetch_user(engine, "ada@example.com")

    assert row is not None
    assert row["password_hash"].startswith("$argon2id$")
    assert PASSWORD not in row["password_hash"]


@pytest.mark.parametrize("path", ["/api/v1/me"])
async def test_authenticated_profile_shape(client, path: str) -> None:
    await register(client)
    response = await client.get(path)

    assert response.status_code == 200
    assert set(response.json()) >= {
        "id",
        "email",
        "display_name",
        "role",
        "status",
        "mfa_state",
        "timezone",
        "currency",
        "week_starts_on",
    }
