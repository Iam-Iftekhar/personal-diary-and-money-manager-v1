"""API — diary: documents, media links, search, calendar, versions, isolation."""

from __future__ import annotations

import datetime
import struct
import uuid
import zlib

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from api_helpers import csrf_headers, open_client, register
from app.core.config import get_settings


def make_png(width: int = 8, height: int = 6, rgb: tuple[int, int, int] = (164, 102, 58)) -> bytes:
    row = b"\x00" + bytes(rgb) * width

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(row * height))
        + chunk(b"IEND", b"")
    )


def doc(*blocks: dict) -> dict:
    return {"type": "doc", "schemaVersion": 1, "content": list(blocks)}


def para(message: str) -> dict:
    return {"type": "paragraph", "content": [{"type": "text", "text": message}]}


def image(asset_id: str, caption: str = "", width: int = 100, align: str = "center") -> dict:
    return {
        "type": "imageBlock",
        "attrs": {
            "assetId": asset_id,
            "widthPct": width,
            "align": align,
            "caption": caption,
            "description": "",
        },
    }


@pytest.fixture(autouse=True)
def media_root(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "media_root", tmp_path)
    return tmp_path


@pytest.fixture(autouse=True)
async def signed_in(client):
    await register(client)
    return client


async def create_entry(client, **overrides):
    body = {
        "title": "A slow morning",
        "entry_date": "2026-11-01",
        "document": doc(para("Rained all night.")),
        **overrides,
    }
    return await client.post(
        "/api/v1/diary/entries", json=body, headers=csrf_headers(client)
    )


async def upload_png(client, width: int = 8, height: int = 6) -> dict:
    response = await client.post(
        "/api/v1/media/images",
        files=[("files", ("photo.png", make_png(width, height), "image/png"))],
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    return response.json()["assets"][0]


async def test_create_entry_sanitises_and_summarises(client) -> None:
    response = await create_entry(client)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["version"] == 1
    assert body["status"] == "draft"
    assert body["word_count"] == 3
    assert body["excerpt"] == "Rained all night."
    assert body["document"]["content"][0]["type"] == "paragraph"


async def test_unknown_nodes_marks_and_foreign_assets_are_stripped(client) -> None:
    foreign = str(uuid.uuid4())
    document = doc(
        {"type": "script", "content": [{"type": "text", "text": "alert(1)"}]},
        {
            "type": "paragraph",
            "content": [
                {
                    "type": "text",
                    "text": "A safe sentence.",
                    "marks": [{"type": "link", "attrs": {"href": "javascript:alert(1)"}}],
                }
            ],
        },
        image(foreign, caption="Not mine"),
    )

    response = await create_entry(client, document=document)
    assert response.status_code == 201, response.text
    stored = response.json()["document"]["content"]

    kinds = [node["type"] for node in stored]
    assert "script" not in kinds
    assert "imageBlock" not in kinds
    assert "marks" not in stored[0]["content"][0]


async def test_images_keep_order_captions_and_media_links(client, engine: AsyncEngine) -> None:
    first = await upload_png(client)
    second = await upload_png(client)
    assert first["width"] == 8 and first["height"] == 6

    original = doc(
        para("Before."),
        image(first["id"], caption="The balcony, 7:40am"),
        para("Between."),
        image(second["id"], caption="The kettle"),
        para("After."),
    )
    created = await create_entry(client, document=original)
    assert created.status_code == 201, created.text
    entry = created.json()

    reordered = doc(
        image(second["id"], caption="The kettle", width=60, align="left"),
        para("Before."),
        image(first["id"], caption="The balcony, 7:40am", width=100, align="full"),
        para("Between."),
        para("After."),
    )
    patched = await client.patch(
        f"/api/v1/diary/entries/{entry['id']}",
        json={"document": reordered, "version": entry["version"]},
        headers=csrf_headers(client),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["version"] == 2

    reloaded = await client.get(f"/api/v1/diary/entries/{entry['id']}")
    content = reloaded.json()["document"]["content"]
    assert content[0]["attrs"]["assetId"] == second["id"]
    assert content[0]["attrs"]["widthPct"] == 60
    assert content[0]["attrs"]["align"] == "left"
    assert content[0]["attrs"]["caption"] == "The kettle"
    assert content[2]["attrs"]["assetId"] == first["id"]
    assert content[2]["attrs"]["align"] == "full"

    async with engine.begin() as conn:
        rows = await conn.execute(
            text("SELECT asset_id FROM diary_entry_media WHERE entry_id = :id"),
            {"id": entry["id"]},
        )
        assert {str(row[0]) for row in rows.all()} == {first["id"], second["id"]}


async def test_search_date_filter_and_calendar_agree(client) -> None:
    await create_entry(client, title="Rain", document=doc(para("Rained all night.")))
    await create_entry(
        client,
        title="Hidden",
        entry_date="2026-11-02",
        document=doc(para("Rained again.")),
        is_archived=True,
    )
    await create_entry(
        client,
        title="Later",
        entry_date="2026-12-01",
        document=doc(para("Sun.")),
    )

    found = await client.get("/api/v1/diary/entries", params={"q": "rained"})
    titles = [row["title"] for row in found.json()["items"]]
    assert titles == ["Rain"]

    window = await client.get(
        "/api/v1/diary/entries", params={"from": "2026-11-01", "to": "2026-11-30"}
    )
    assert [row["title"] for row in window.json()["items"]] == ["Rain"]

    calendar = await client.get("/api/v1/diary/calendar", params={"month": "2026-11"})
    assert calendar.status_code == 200
    assert calendar.json()["days"] == [{"date": "2026-11-01", "count": 1}]

    archived = await client.get("/api/v1/diary/entries", params={"archived": True})
    assert [row["title"] for row in archived.json()["items"]] == ["Hidden"]


async def test_optimistic_concurrency_and_version_history(client) -> None:
    created = (await create_entry(client)).json()
    entry_id = created["id"]

    stale = await client.patch(
        f"/api/v1/diary/entries/{entry_id}",
        json={"document": doc(para("Changed.")), "version": 99},
        headers=csrf_headers(client),
    )
    assert stale.status_code == 409
    assert stale.json()["detail"] == "version_conflict"

    missing = await client.patch(
        f"/api/v1/diary/entries/{entry_id}",
        json={"document": doc(para("Changed."))},
        headers=csrf_headers(client),
    )
    assert missing.status_code == 409
    assert missing.json()["detail"] == "version_required"

    second = await client.patch(
        f"/api/v1/diary/entries/{entry_id}",
        json={"document": doc(para("Changed.")), "version": 1},
        headers=csrf_headers(client),
    )
    assert second.status_code == 200
    assert second.json()["version"] == 2

    versions = await client.get(f"/api/v1/diary/entries/{entry_id}/versions")
    assert [row["version"] for row in versions.json()["versions"]] == [1]

    restored = await client.post(
        f"/api/v1/diary/entries/{entry_id}/versions/1/restore",
        headers=csrf_headers(client),
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["version"] == 3
    assert restored.json()["document"]["content"][0]["content"][0]["text"] == "Rained all night."


async def test_version_history_is_capped_at_twenty(client, monkeypatch) -> None:
    # The interval is what keeps autosave out of the history; the cap is the
    # other half, so test it with snapshots taken on every save.
    monkeypatch.setattr("app.api.v1.diary.SNAPSHOT_INTERVAL", datetime.timedelta(0))
    created = (await create_entry(client)).json()
    entry_id = created["id"]
    version = created["version"]

    for index in range(25):
        response = await client.patch(
            f"/api/v1/diary/entries/{entry_id}",
            json={"document": doc(para(f"Revision {index}")), "version": version},
            headers=csrf_headers(client),
        )
        assert response.status_code == 200, response.text
        version = response.json()["version"]

    versions = await client.get(f"/api/v1/diary/entries/{entry_id}/versions")
    listed = versions.json()["versions"]
    assert len(listed) == 20
    assert listed[0]["version"] == version - 1


async def test_two_tenants_are_isolated(client) -> None:
    asset = await upload_png(client)
    created = (await create_entry(client, document=doc(image(asset["id"])))).json()

    other = await open_client()
    try:
        await register(other, email="grace@example.com", display_name="Grace")

        assert (
            await other.get(f"/api/v1/diary/entries/{created['id']}")
        ).status_code == 404
        assert (
            await other.patch(
                f"/api/v1/diary/entries/{created['id']}",
                json={"title": "Stolen", "version": created["version"]},
                headers=csrf_headers(other),
            )
        ).status_code == 404
        assert (
            await other.delete(
                f"/api/v1/diary/entries/{created['id']}", headers=csrf_headers(other)
            )
        ).status_code == 404

        foreign_asset = await create_entry(
            other, document=doc(image(asset["id"], caption="Someone else's photo"))
        )
        assert foreign_asset.status_code == 201
        assert foreign_asset.json()["document"]["content"] == [{"type": "paragraph"}]

        assert (await other.get(f"/api/v1/media/{asset['id']}")).status_code == 404
    finally:
        await other.aclose()


async def test_media_upload_serves_bytes_and_refuses_in_use_deletion(client) -> None:
    asset = await upload_png(client, width=12, height=4)
    created = (await create_entry(client, document=doc(image(asset["id"])))).json()

    fetched = await client.get(f"/api/v1/media/{asset['id']}")
    assert fetched.status_code == 200
    assert fetched.headers["content-type"] == "image/png"
    assert fetched.headers["etag"].startswith('"')
    assert "immutable" in fetched.headers["cache-control"]
    assert fetched.content.startswith(b"\x89PNG")

    blocked = await client.delete(
        f"/api/v1/media/{asset['id']}", headers=csrf_headers(client)
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "asset_in_use"

    await client.patch(
        f"/api/v1/diary/entries/{created['id']}",
        json={"document": doc(para("A caption only.")), "version": created["version"]},
        headers=csrf_headers(client),
    )
    removed = await client.delete(
        f"/api/v1/media/{asset['id']}", headers=csrf_headers(client)
    )
    assert removed.status_code == 204
    assert (await client.get(f"/api/v1/media/{asset['id']}")).status_code == 404


async def test_bad_upload_is_refused(client) -> None:
    response = await client.post(
        "/api/v1/media/images",
        files=[("files", ("notes.txt", b"not an image", "text/plain"))],
        headers=csrf_headers(client),
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "unsupported_image"


async def test_a_rejected_file_in_a_batch_writes_neither_bytes_nor_rows(
    client, engine: AsyncEngine, media_root
) -> None:
    """The good file comes first: validation must cover the batch before writing."""
    async with engine.begin() as conn:
        before = await conn.scalar(text("SELECT count(*) FROM media_assets"))

    response = await client.post(
        "/api/v1/media/images",
        files=[
            ("files", ("photo.png", make_png(), "image/png")),
            ("files", ("notes.txt", b"not an image", "text/plain")),
        ],
        headers=csrf_headers(client),
    )
    assert response.status_code == 422, response.text
    assert response.json()["detail"] == "unsupported_image"

    assert list(media_root.rglob("*")) == []
    async with engine.begin() as conn:
        after = await conn.scalar(text("SELECT count(*) FROM media_assets"))
    assert after == before

    usable = await upload_png(client)
    assert usable["width"] == 8


async def test_tags_can_be_created_listed_attached_and_deleted(client) -> None:
    created = await client.post(
        "/api/v1/diary/tags",
        json={"name": "morning", "color": "#A4663A"},
        headers=csrf_headers(client),
    )
    assert created.status_code == 201, created.text
    tag = created.json()

    duplicate = await client.post(
        "/api/v1/diary/tags",
        json={"name": "MORNING"},
        headers=csrf_headers(client),
    )
    assert duplicate.status_code == 409

    entry = (await create_entry(client, tag_ids=[tag["id"]])).json()
    assert [row["name"] for row in entry["tags"]] == ["morning"]

    listing = await client.get("/api/v1/diary/tags")
    assert listing.json() == [
        {"id": tag["id"], "name": "morning", "color": "#A4663A", "entry_count": 1}
    ]

    renamed = await client.patch(
        f"/api/v1/diary/tags/{tag['id']}",
        json={"name": "dawn"},
        headers=csrf_headers(client),
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "dawn"

    deleted = await client.delete(
        f"/api/v1/diary/tags/{tag['id']}", headers=csrf_headers(client)
    )
    assert deleted.status_code == 204
    assert (await client.get(f"/api/v1/diary/entries/{entry['id']}")).json()["tags"] == []


async def test_autosave_keeps_one_draft_instead_of_one_per_save(client) -> None:
    created = (await create_entry(client)).json()
    entry_id = created["id"]
    version = created["version"]

    for index in range(6):
        response = await client.patch(
            f"/api/v1/diary/entries/{entry_id}",
            json={"document": doc(para(f"Typed line {index}")), "version": version},
            headers=csrf_headers(client),
        )
        assert response.status_code == 200, response.text
        version = response.json()["version"]

    assert version == 7
    versions = await client.get(f"/api/v1/diary/entries/{entry_id}/versions")
    assert [row["version"] for row in versions.json()["versions"]] == [1]

    first = await client.get(f"/api/v1/diary/entries/{entry_id}/versions/1")
    assert first.json()["document"]["content"][0]["content"][0]["text"] == "Rained all night."


async def test_an_empty_draft_is_never_kept(client) -> None:
    created = (await create_entry(client, document=doc())).json()

    saved = await client.patch(
        f"/api/v1/diary/entries/{created['id']}",
        json={"document": doc(para("The first real words")), "version": created["version"]},
        headers=csrf_headers(client),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 2

    versions = await client.get(f"/api/v1/diary/entries/{created['id']}/versions")
    assert versions.json()["versions"] == []


async def test_a_new_draft_is_kept_once_the_interval_passes(
    client, engine: AsyncEngine
) -> None:
    created = (await create_entry(client)).json()
    entry_id = created["id"]

    first = await client.patch(
        f"/api/v1/diary/entries/{entry_id}",
        json={"document": doc(para("The first draft")), "version": 1},
        headers=csrf_headers(client),
    )
    assert first.status_code == 200, first.text

    async with engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE diary_entry_versions "
                "SET created_at = created_at - interval '6 minutes' "
                "WHERE entry_id = :id"
            ),
            {"id": entry_id},
        )

    second = await client.patch(
        f"/api/v1/diary/entries/{entry_id}",
        json={"document": doc(para("The second draft")), "version": 2},
        headers=csrf_headers(client),
    )
    assert second.status_code == 200, second.text
    assert second.json()["version"] == 3

    versions = await client.get(f"/api/v1/diary/entries/{entry_id}/versions")
    assert [row["version"] for row in versions.json()["versions"]] == [2, 1]

    kept = await client.get(f"/api/v1/diary/entries/{entry_id}/versions/2")
    assert kept.json()["document"]["content"][0]["content"][0]["text"] == "The first draft"


async def test_restoring_keeps_the_draft_it_replaces(client) -> None:
    """A restore is not an autosave: the state it overwrites must be recoverable."""
    created = (await create_entry(client)).json()
    entry_id = created["id"]

    edited = await client.patch(
        f"/api/v1/diary/entries/{entry_id}",
        json={"document": doc(para("A worse draft")), "version": 1},
        headers=csrf_headers(client),
    )
    assert edited.status_code == 200, edited.text

    restored = await client.post(
        f"/api/v1/diary/entries/{entry_id}/versions/1/restore",
        headers=csrf_headers(client),
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["version"] == 3

    versions = await client.get(f"/api/v1/diary/entries/{entry_id}/versions")
    assert [row["version"] for row in versions.json()["versions"]] == [2, 1]

    replaced = await client.get(f"/api/v1/diary/entries/{entry_id}/versions/2")
    assert replaced.json()["document"]["content"][0]["content"][0]["text"] == "A worse draft"


async def test_a_save_that_only_resends_tags_writes_nothing(
    client, engine: AsyncEngine
) -> None:
    """Autosave resends every field; an unchanged tag set must stay untouched."""
    tag = (
        await client.post(
            "/api/v1/diary/tags", json={"name": "morning"}, headers=csrf_headers(client)
        )
    ).json()
    created = (await create_entry(client, tag_ids=[tag["id"]])).json()

    async def link_rows() -> tuple[list[str], int]:
        async with engine.begin() as conn:
            rows = await conn.execute(
                text("SELECT xmin::text FROM diary_entry_tags WHERE entry_id = :id"),
                {"id": created["id"]},
            )
            audits = await conn.scalar(
                text(
                    "SELECT count(*) FROM audit_events "
                    "WHERE action = 'diary.entry.updated' AND target_id = :id"
                ),
                {"id": created["id"]},
            )
        return sorted(row[0] for row in rows.all()), audits or 0

    before = await link_rows()
    resent = await client.patch(
        f"/api/v1/diary/entries/{created['id']}",
        json={
            "title": created["title"],
            "entry_date": created["entry_date"],
            "status": created["status"],
            "is_pinned": created["is_pinned"],
            "is_archived": created["is_archived"],
            "tag_ids": [tag["id"]],
            "document": created["document"],
            "version": created["version"],
        },
        headers=csrf_headers(client),
    )
    assert resent.status_code == 200, resent.text
    assert resent.json()["version"] == created["version"]
    assert await link_rows() == before

    second = (
        await client.post(
            "/api/v1/diary/tags", json={"name": "dawn"}, headers=csrf_headers(client)
        )
    ).json()
    changed = await client.patch(
        f"/api/v1/diary/entries/{created['id']}",
        json={
            "tag_ids": [second["id"]],
            "document": created["document"],
            "version": created["version"],
        },
        headers=csrf_headers(client),
    )
    assert changed.status_code == 200, changed.text
    assert [row["name"] for row in changed.json()["tags"]] == ["dawn"]
    assert changed.json()["version"] == created["version"]

    after = await link_rows()
    assert after[0] != before[0]
    assert after[1] == before[1] + 1
