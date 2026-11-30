"""The personal export: scoped to the caller, fresh-auth gated, served once."""

from __future__ import annotations

import datetime
import hashlib
import io
import json
import zipfile

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from api_helpers import PASSWORD, csrf_headers, fetch_user, open_client, register
from app.core.config import get_settings


@pytest.fixture(autouse=True)
def export_dirs(tmp_path):
    """Keep archives and media inside the test's own directory."""
    settings = get_settings()
    old_export, old_media = settings.export_root, settings.media_root
    settings.export_root = tmp_path / "exports"
    settings.media_root = tmp_path / "media"
    settings.export_root.mkdir()
    settings.media_root.mkdir()
    try:
        yield settings
    finally:
        settings.export_root, settings.media_root = old_export, old_media


async def reauth(client) -> None:
    response = await client.post(
        "/api/v1/auth/reauth",
        json={"password": PASSWORD},
        headers=csrf_headers(client),
    )
    assert response.status_code == 204, response.text


async def make_export(client):
    return await client.post("/api/v1/me/export", headers=csrf_headers(client))


async def seed_person(engine: AsyncEngine, email: str, *, label: str, amount: str) -> None:
    """One account, category, transaction, entry and media row for one person."""
    user = await fetch_user(engine, email)
    assert user is not None
    async with engine.begin() as conn:
        account_id = (
            await conn.execute(
                text(
                    "INSERT INTO accounts (user_id, name, kind) "
                    "VALUES (:user, :name, 'cash') RETURNING id"
                ),
                {"user": user["id"], "name": f"{label} cash"},
            )
        ).scalar_one()
        category_id = (
            await conn.execute(
                text(
                    "INSERT INTO categories (user_id, name, kind) "
                    "VALUES (:user, :name, 'expense') RETURNING id"
                ),
                {"user": user["id"], "name": f"{label} groceries"},
            )
        ).scalar_one()
        await conn.execute(
            text(
                "INSERT INTO transactions (user_id, account_id, category_id, kind, amount, "
                "occurred_on, description) VALUES (:user, :account, :category, 'expense', "
                ":amount, '2026-11-02', :description)"
            ),
            {
                "user": user["id"],
                "account": account_id,
                "category": category_id,
                "amount": amount,
                "description": f"{label} vegetables",
            },
        )
        await conn.execute(
            text(
                "INSERT INTO diary_entries (user_id, title, entry_date, document, content_text) "
                "VALUES (:user, :title, '2026-11-01', CAST(:document AS jsonb), :body)"
            ),
            {
                "user": user["id"],
                "title": f"{label} entry",
                "document": json.dumps({"type": "doc", "schemaVersion": 1, "content": []}),
                "body": f"{label} wrote this",
            },
        )


async def seed_media(engine: AsyncEngine, email: str, settings) -> str:
    user = await fetch_user(engine, email)
    assert user is not None
    key = f"{label_dir(user['id'])}/one.webp"
    payload = b"pretend this is a webp"
    path = settings.media_root / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO media_assets (user_id, storage_key, mime, byte_size, width, "
                "height, sha256) VALUES (:user, :key, 'image/webp', :size, 800, 600, :sha)"
            ),
            {
                "user": user["id"],
                "key": key,
                "size": len(payload),
                "sha": hashlib.sha256(payload).hexdigest(),
            },
        )
    return key


def label_dir(user_id) -> str:
    return str(user_id).replace("-", "")[:2]


async def test_export_contains_only_the_callers_rows(
    client, engine: AsyncEngine, export_dirs
) -> None:
    await register(client, email="ada@example.com", display_name="Ada")
    grace = await open_client()
    try:
        await register(grace, email="grace@example.com", display_name="Grace")
        await seed_person(engine, "ada@example.com", label="Ada", amount="12.50")
        await seed_person(engine, "grace@example.com", label="Grace", amount="99.99")
    finally:
        await grace.aclose()
    media_key = await seed_media(engine, "ada@example.com", export_dirs)

    await reauth(client)
    created = await make_export(client)
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["status"] == "ready"
    assert job["download_url"] and "token=" in job["download_url"]
    assert job["byte_size"] and job["sha256"]

    download = await client.get(job["download_url"])
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/zip"
    assert download.headers["cache-control"] == "no-store"

    content = download.content
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = archive.namelist()
        profile = json.loads(archive.read("profile.json"))
        manifest = json.loads(archive.read("manifest.json"))
        media = json.loads(archive.read("media/manifest.json"))
        transactions = archive.read("finance/transactions.csv").decode()
        entries = [name for name in names if name.startswith("entries/")]
        readme = archive.read("README.txt").decode()

    assert profile["email"] == "ada@example.com"
    assert "grace@example.com" not in json.dumps(profile)
    assert manifest["schema_version"] == 1
    assert manifest["counts"]["entries"] == 1
    assert "Ada vegetables" in transactions
    assert "12.50" in transactions
    assert "Grace" not in transactions
    assert len(entries) == 1
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        entry = json.loads(archive.read(entries[0]))
    assert entry["title"] == "Ada entry"
    assert media[0]["included"] is True
    assert media[0]["storage_key"] == media_key
    assert [name for name in names if name.startswith("media/") and name != "media/manifest.json"]
    assert "schema version" in readme.lower()

    # A download is single-use: the job expires and the archive is gone.
    again = await client.get(job["download_url"])
    assert again.status_code == 410
    assert again.json()["detail"] == "export_expired"
    state = (await client.get(f"/api/v1/me/export/{job['id']}")).json()
    assert state["status"] == "expired"
    assert state["download_url"] is None


async def test_export_needs_a_fresh_step_up(client, engine: AsyncEngine) -> None:
    await register(client)
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE sessions SET reauthenticated_at = now() - interval '10 minutes'")
        )

    refused = await make_export(client)
    assert refused.status_code == 401
    assert refused.json()["detail"] == "reauth_required"

    await reauth(client)
    assert (await make_export(client)).status_code == 201


async def test_one_export_per_day(client) -> None:
    await register(client)
    assert (await make_export(client)).status_code == 201

    limited = await make_export(client)
    assert limited.status_code == 429
    assert limited.json()["detail"] == "export_limit_reached"
    assert int(limited.headers["retry-after"]) > 0


async def test_another_persons_export_is_invisible(client, engine: AsyncEngine) -> None:
    await register(client, email="ada@example.com")
    grace = await open_client()
    try:
        await register(grace, email="grace@example.com")
        na = await make_export(client)
        assert na.status_code == 201, na.text
        job = na.json()

        assert (await grace.get(f"/api/v1/me/export/{job['id']}")).status_code == 404
        foreign_download = await grace.get(job["download_url"])
        assert foreign_download.status_code == 404
        assert foreign_download.json()["detail"] == "export_not_found"
        assert (await grace.delete(
            f"/api/v1/me/export/{job['id']}", headers=csrf_headers(grace)
        )).status_code == 404
    finally:
        await grace.aclose()


async def test_a_wrong_or_missing_token_is_refused(client) -> None:
    await register(client)
    job = (await make_export(client)).json()

    unsigned = await client.get(f"/api/v1/me/export/{job['id']}/download?token=123.nope")
    assert unsigned.status_code == 403
    assert unsigned.json()["detail"] == "invalid_download_token"

    no_token = await client.get(f"/api/v1/me/export/{job['id']}/download")
    assert no_token.status_code == 422
    assert (await client.get(f"/api/v1/me/export/{job['id']}")).json()["status"] == "ready"


async def test_deleting_an_export_removes_the_archive(client, export_dirs) -> None:
    await register(client)
    job = (await make_export(client)).json()
    files = list(export_dirs.export_root.rglob("*.zip"))
    assert len(files) == 1

    removed = await client.delete(
        f"/api/v1/me/export/{job['id']}", headers=csrf_headers(client)
    )
    assert removed.status_code == 204
    assert list(export_dirs.export_root.rglob("*.zip")) == []
    assert (await client.get(f"/api/v1/me/export/{job['id']}")).json()["status"] == "expired"


async def test_deleting_the_account_removes_export_archives(client, export_dirs) -> None:
    await register(client)
    job = (await make_export(client)).json()
    assert job["status"] == "ready"
    assert list(export_dirs.export_root.rglob("*.zip"))

    deleted = await client.request(
        "DELETE",
        "/api/v1/me",
        json={"password": PASSWORD},
        headers=csrf_headers(client),
    )
    assert deleted.status_code == 204, deleted.text
    assert list(export_dirs.export_root.iterdir()) == []


async def test_expired_link_is_not_advertised(client, engine: AsyncEngine) -> None:
    await register(client)
    job = (await make_export(client)).json()
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE export_jobs SET completed_at = completed_at - interval '2 hours'")
        )

    state = (await client.get(f"/api/v1/me/export/{job['id']}")).json()
    assert state["status"] == "ready"
    assert state["download_url"] is None
    assert (await client.get(job["download_url"])).status_code == 403


def test_link_expiry_is_completed_at_plus_one_hour() -> None:
    from app.models import ExportJob
    from app.services import export as export_service

    job = ExportJob(
        id="00000000-0000-0000-0000-000000000000",
        status="ready",
        completed_at=datetime.datetime(2026, 11, 30, 2, 0, tzinfo=datetime.UTC),
    )
    assert export_service.link_expiry(job) == datetime.datetime(
        2026, 11, 30, 3, 0, tzinfo=datetime.UTC
    )
