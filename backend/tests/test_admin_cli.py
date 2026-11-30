"""CLI — the operator bootstrap and the lost-device reset.

These run the real functions against the test database: the point is that the
shell path leaves exactly the state it claims to (a pending administrator, an
audit row marked ``cli``) and never prints the password.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from api_helpers import PASSWORD, enable_mfa, fetch_user, login, register
from app.cli import REFUSED, create_admin, reset_mfa


async def test_create_admin_makes_a_pending_administrator(
    client, engine: AsyncEngine
) -> None:
    lines: list[str] = []

    code = await create_admin(
        "root@example.com",
        password=PASSWORD,
        display_name="Root",
        out=lines.append,
    )

    assert code == 0
    row = await fetch_user(engine, "root@example.com")
    assert row["role"] == "admin"
    assert row["mfa_state"] == "pending"
    assert row["mfa_secret_enc"] is not None
    assert any("otpauth://totp/" in line for line in lines)
    assert not any(PASSWORD in line for line in lines)

    # The account can sign in, but the panel stays shut until a factor is
    # confirmed — the enrolment-forcing part of the exit criteria.
    signin = await login(client, email="root@example.com")
    assert signin.status_code == 200
    assert signin.json()["mfa_required"] is False
    assert (await client.get("/api/v1/me")).status_code == 200
    refused = await client.get("/api/v1/admin/stats")
    assert refused.status_code == 403
    assert refused.json()["detail"] == "mfa_required"

    async with engine.begin() as conn:
        result = await conn.execute(
            text(
                "SELECT action, actor_role FROM audit_events "
                "WHERE action LIKE 'admin.bootstrap%'"
            )
        )
        rows = result.all()
    assert rows == [("admin.bootstrap.created", "cli")]


async def test_an_existing_account_is_not_overwritten_without_promote(
    client, engine: AsyncEngine
) -> None:
    lines: list[str] = []
    await create_admin("root@example.com", password=PASSWORD, out=lines.append)
    lines.clear()

    code = await create_admin("root@example.com", password=PASSWORD, out=lines.append)

    assert code == REFUSED
    assert "already exists" in lines[0]


async def test_promote_gives_an_existing_account_the_role_and_a_factor(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    lines: list[str] = []

    code = await create_admin("ada@example.com", promote=True, out=lines.append)

    assert code == 0
    row = await fetch_user(engine, "ada@example.com")
    assert row["role"] == "admin"
    assert row["mfa_state"] == "pending"
    assert row["mfa_secret_enc"] is not None
    assert any("otpauth://totp/" in line for line in lines)


async def test_promote_keeps_a_factor_that_is_already_enrolled(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    await enable_mfa(client)
    lines: list[str] = []

    code = await create_admin("ada@example.com", promote=True, out=lines.append)

    assert code == 0
    row = await fetch_user(engine, "ada@example.com")
    assert row["role"] == "admin"
    assert row["mfa_state"] == "enabled"
    assert row["mfa_confirmed_at"] is not None
    assert not any("otpauth://" in line for line in lines)


async def test_reset_mfa_clears_the_factor_and_signs_the_account_out(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    await enable_mfa(client)
    assert (await client.get("/api/v1/me")).status_code == 200
    lines: list[str] = []

    code = await reset_mfa("ada@example.com", out=lines.append)

    assert code == 0
    row = await fetch_user(engine, "ada@example.com")
    assert row["mfa_state"] == "disabled"
    assert row["mfa_secret_enc"] is None
    assert row["mfa_confirmed_at"] is None
    assert (await client.get("/api/v1/me")).status_code == 401

    async with engine.begin() as conn:
        codes = await conn.execute(text("SELECT count(*) FROM mfa_recovery_codes"))
        assert codes.scalar_one() == 0
        audited = await conn.execute(
            text(
                "SELECT actor_role FROM audit_events "
                "WHERE action = 'admin.mfa.reset_via_cli'"
            )
        )
        assert audited.scalars().all() == ["cli"]


async def test_reset_mfa_for_an_unknown_account_changes_nothing(
    client, engine: AsyncEngine
) -> None:
    lines: list[str] = []

    code = await reset_mfa("nobody@example.com", out=lines.append)

    assert code == 3
    assert "No account" in lines[0]
