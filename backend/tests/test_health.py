"""Health endpoints."""

from __future__ import annotations

from typing import Any

from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError

from app.db.session import get_session
from app.main import app


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_healthz_reports_ok(migrated_database: None) -> None:
    async with _client() as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]


async def test_readyz_reports_database_up(migrated_database: None) -> None:
    async with _client() as client:
        response = await client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up"}


class _BrokenSession:
    async def execute(self, *_: Any, **__: Any) -> Any:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))


async def test_readyz_reports_503_when_the_database_does_not_answer(
    migrated_database: None,
) -> None:
    app.dependency_overrides[get_session] = _BrokenSession
    try:
        async with _client() as client:
            response = await client.get("/readyz")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "down"}
