"""Helpers for the HTTP-level tests."""

from __future__ import annotations

import time
from typing import Any

import httpx
import pyotp
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import get_settings

PASSWORD = "correct horse battery staple"
OTHER_PASSWORD = "a different long password"


async def open_client() -> httpx.AsyncClient:
    """A second browser-like client sharing the same database."""
    from app.main import create_app

    transport = httpx.ASGITransport(app=create_app())
    client = httpx.AsyncClient(transport=transport, base_url="http://testserver")
    await client.get("/api/v1/auth/csrf")
    return client


def csrf_headers(client: httpx.AsyncClient) -> dict[str, str]:
    settings = get_settings()
    token = client.cookies.get(settings.csrf_cookie)
    assert token, "the CSRF cookie must be present before a mutation"
    return {"X-CSRF-Token": token}


async def register(
    client: httpx.AsyncClient,
    *,
    email: str = "ada@example.com",
    password: str = PASSWORD,
    display_name: str = "Ada",
) -> Any:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    return response


async def login(client: httpx.AsyncClient, *, email: str, password: str = PASSWORD) -> Any:
    return await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers=csrf_headers(client),
    )


async def set_user_fields(
    engine: AsyncEngine, email: str, **fields: Any
) -> None:
    assignments = ", ".join(f"{name} = :{name}" for name in fields)
    async with engine.begin() as conn:
        await conn.execute(
            text(f"UPDATE users SET {assignments} WHERE email = :email"),
            {**fields, "email": email},
        )


async def fetch_user(engine: AsyncEngine, email: str) -> Any:
    async with engine.begin() as conn:
        result = await conn.execute(
            text("SELECT * FROM users WHERE email = :email"), {"email": email}
        )
        return result.mappings().one_or_none()


async def count_rows(engine: AsyncEngine, table: str, email: str) -> int:
    async with engine.begin() as conn:
        result = await conn.execute(
            text(
                f"SELECT count(*) FROM {table} t JOIN users u ON u.id = t.user_id "
                "WHERE u.email = :email"
            ),
            {"email": email},
        )
        return int(result.scalar_one())


def code_for(secret: str, offset: int = 0) -> str:
    """A TOTP code for the current step, or a neighbouring one."""
    step = int(time.time()) // 30
    return pyotp.TOTP(secret).at((step + offset) * 30)


async def enable_mfa(client: httpx.AsyncClient) -> str:
    """Enrol and confirm, returning the secret for later codes."""
    enrolment = await client.post("/api/v1/me/mfa/enrol", headers=csrf_headers(client))
    assert enrolment.status_code == 200, enrolment.text
    secret = str(enrolment.json()["secret"])
    confirm = await client.post(
        "/api/v1/me/mfa/confirm",
        json={"code": code_for(secret)},
        headers=csrf_headers(client),
    )
    assert confirm.status_code == 200, confirm.text
    return secret


async def make_admin(client: httpx.AsyncClient, engine: AsyncEngine, email: str) -> str:
    """Enrol a factor, then promote the account; returns the TOTP secret."""
    secret = await enable_mfa(client)
    await set_user_fields(engine, email, role="admin")
    return secret
