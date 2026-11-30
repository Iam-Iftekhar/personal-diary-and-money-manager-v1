"""API — account: profile, preferences, isolation and deletion."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from api_helpers import (
    PASSWORD,
    count_rows,
    csrf_headers,
    fetch_user,
    login,
    open_client,
    register,
)


async def test_profile_can_be_updated(client) -> None:
    await register(client)

    response = await client.patch(
        "/api/v1/me",
        json={
            "display_name": "  Ada   Lovelace ",
            "timezone": "Europe/London",
            "week_starts_on": 1,
        },
        headers=csrf_headers(client),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["display_name"] == "Ada Lovelace"
    assert body["timezone"] == "Europe/London"
    assert body["week_starts_on"] == 1


async def test_unknown_timezone_is_rejected(client) -> None:
    await register(client)

    response = await client.patch(
        "/api/v1/me",
        json={"timezone": "Mars/Olympus_Mons"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 422


async def test_profile_update_is_audited(client, engine: AsyncEngine) -> None:
    await register(client)
    await client.patch(
        "/api/v1/me", json={"display_name": "Ada L"}, headers=csrf_headers(client)
    )

    async with engine.begin() as conn:
        result = await conn.execute(
            text("SELECT count(*) FROM audit_events WHERE action = 'account.profile.updated'")
        )
    assert result.scalar_one() == 1


async def test_seed_data_is_per_account(client, engine: AsyncEngine) -> None:
    await register(client, email="ada@example.com")
    second = await open_client()
    try:
        await register(second, email="grace@example.com", display_name="Grace")

        assert await count_rows(engine, "accounts", "ada@example.com") == 2
        assert await count_rows(engine, "accounts", "grace@example.com") == 2
        assert await count_rows(engine, "categories", "ada@example.com") == 9
        assert await count_rows(engine, "categories", "grace@example.com") == 9
    finally:
        await second.aclose()


async def test_one_account_cannot_revoke_another_accounts_session(
    client, engine: AsyncEngine
) -> None:
    await register(client, email="ada@example.com")
    second = await open_client()
    try:
        await register(second, email="grace@example.com", display_name="Grace")
        grace_login = await login(second, email="grace@example.com")
        assert grace_login.status_code == 200
        grace_sessions = (await second.get("/api/v1/auth/sessions")).json()

        foreign = next(
            row["id"]
            for row in grace_sessions["sessions"]
            if row["id"] != grace_sessions["current_session_id"]
        )

        response = await client.delete(
            f"/api/v1/auth/sessions/{foreign}", headers=csrf_headers(client)
        )
        assert response.status_code == 404
        assert (await second.get("/api/v1/me")).status_code == 200
    finally:
        await second.aclose()


async def test_me_does_not_serialise_secrets(client) -> None:
    await register(client)
    payload = (await client.get("/api/v1/me")).json()

    assert "password_hash" not in payload
    assert "mfa_secret_enc" not in payload
    assert "last_totp_step" not in payload


async def test_api_responses_are_not_cacheable(client) -> None:
    await register(client)
    response = await client.get("/api/v1/me")

    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_deleting_the_account_requires_the_password(client, engine: AsyncEngine) -> None:
    await register(client)

    wrong = await client.request(
        "DELETE", "/api/v1/me", json={"password": "nope nope nope"}, headers=csrf_headers(client)
    )
    assert wrong.status_code == 401
    assert await fetch_user(engine, "ada@example.com") is not None

    response = await client.request(
        "DELETE", "/api/v1/me", json={"password": PASSWORD}, headers=csrf_headers(client)
    )
    assert response.status_code == 204

    assert (await client.get("/api/v1/me")).status_code == 401
    assert await fetch_user(engine, "ada@example.com") is None

    async with engine.begin() as conn:
        rows = await conn.execute(
            text("SELECT count(*) FROM audit_events WHERE action = 'account.deleted'")
        )
    assert rows.scalar_one() == 1
