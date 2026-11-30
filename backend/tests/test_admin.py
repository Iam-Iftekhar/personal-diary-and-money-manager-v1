"""API — the operator panel: guards, metadata, counts, guarded mutations.

The tests are the phase's exit criteria: a non-admin is refused everywhere, an
admin without a presented factor is refused, step-up expires, an admin cannot
change their own standing, every mutation is audited, and no response carries
diary or money content.
"""

from __future__ import annotations

import json

import pydantic
import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from api_helpers import (
    PASSWORD,
    code_for,
    csrf_headers,
    fetch_user,
    login,
    make_admin,
    open_client,
    register,
    set_user_fields,
)
from app.db.session import SessionLocal
from app.models import User
from app.schemas import admin as admin_schemas
from app.services.admin import ensure_not_last_active_admin
from app.services.audit import record as audit_record

FORBIDDEN_FIELDS = {
    "title",
    "document",
    "content_text",
    "excerpt",
    "notes",
    "description",
    "amount",
    "caption",
    "body",
}


async def me_id(client) -> str:
    return str((await client.get("/api/v1/me")).json()["id"])


async def test_a_non_admin_is_refused_everywhere(client, engine: AsyncEngine) -> None:
    await register(client)
    target = await me_id(client)
    paths = [
        ("GET", "/api/v1/admin/stats"),
        ("GET", "/api/v1/admin/users"),
        ("GET", f"/api/v1/admin/users/{target}"),
        ("PATCH", f"/api/v1/admin/users/{target}/status"),
        ("PATCH", f"/api/v1/admin/users/{target}/role"),
        ("POST", f"/api/v1/admin/users/{target}/sessions/revoke"),
        ("POST", f"/api/v1/admin/users/{target}/mfa/reset"),
        ("GET", "/api/v1/admin/audit"),
        ("GET", "/api/v1/admin/health"),
    ]
    for method, path in paths:
        response = await client.request(
            method,
            path,
            headers=csrf_headers(client),
            json={} if method != "GET" else None,
        )
        assert response.status_code == 403, (path, response.text)
        assert response.json()["detail"] == "admin_required", path


async def test_an_admin_without_a_presented_factor_is_refused(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    # Enrol but do not confirm: the role change is allowed by the database
    # because the factor is pending, and the guard must still refuse.
    await client.post("/api/v1/me/mfa/enrol", headers=csrf_headers(client))
    await set_user_fields(engine, "ada@example.com", role="admin")

    response = await client.get("/api/v1/admin/stats")

    assert response.status_code == 403
    assert response.json()["detail"] == "mfa_required"


async def test_an_admin_cannot_change_their_own_standing(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    await make_admin(client, engine, "ada@example.com")
    target = await me_id(client)

    demote = await client.patch(
        f"/api/v1/admin/users/{target}/role",
        json={"role": "user"},
        headers=csrf_headers(client),
    )
    suspend = await client.patch(
        f"/api/v1/admin/users/{target}/status",
        json={"status": "suspended"},
        headers=csrf_headers(client),
    )

    assert demote.status_code == 409
    assert demote.json()["detail"] == "self_role_change"
    assert suspend.status_code == 409
    assert suspend.json()["detail"] == "self_suspend"
    me = (await client.get("/api/v1/me")).json()
    assert me["role"] == "admin" and me["status"] == "active"


async def test_the_last_active_admin_guard(client, engine: AsyncEngine) -> None:
    await register(client)
    await client.post("/api/v1/me/mfa/enrol", headers=csrf_headers(client))
    await set_user_fields(engine, "ada@example.com", role="admin")
    row = await fetch_user(engine, "ada@example.com")

    async with SessionLocal() as db:
        target = await db.get(User, row["id"])
        assert target is not None
        with pytest.raises(HTTPException) as caught:
            await ensure_not_last_active_admin(db, target)

    assert caught.value.status_code == 409
    assert caught.value.detail == "last_admin"


async def test_stats_count_users_sessions_and_mfa(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    grace = await open_client()
    await register(grace, email="grace@example.com", display_name="Grace")
    await make_admin(client, engine, "ada@example.com")

    stats = (await client.get("/api/v1/admin/stats")).json()

    assert stats["users_total"] == 2
    assert stats["users_active"] == 2
    assert stats["users_suspended"] == 0
    assert stats["admins"] == 1
    assert stats["mfa_enabled"] == 1
    assert stats["active_sessions"] == 2
    assert stats["failed_logins_24h"] == 0
    await grace.aclose()


async def test_user_list_searches_filters_and_pages(client, engine: AsyncEngine) -> None:
    await register(client)
    grace = await open_client()
    await register(grace, email="grace@example.com", display_name="Grace Hopper")
    await make_admin(client, engine, "ada@example.com")

    first = (
        await client.get("/api/v1/admin/users", params={"limit": 1})
    ).json()
    assert first["total"] == 2
    assert len(first["items"]) == 1
    assert first["next_cursor"] == "1"

    second = (
        await client.get("/api/v1/admin/users", params={"limit": 1, "cursor": "1"})
    ).json()
    assert len(second["items"]) == 1
    assert second["next_cursor"] is None
    assert second["items"][0]["id"] != first["items"][0]["id"]

    found = (await client.get("/api/v1/admin/users", params={"q": "hopper"})).json()
    assert [row["email"] for row in found["items"]] == ["grace@example.com"]

    # A wildcard is a literal character, not a way to list everything.
    literal = (await client.get("/api/v1/admin/users", params={"q": "%"})).json()
    assert literal["items"] == []

    admins = (await client.get("/api/v1/admin/users", params={"role": "admin"})).json()
    assert [row["email"] for row in admins["items"]] == ["ada@example.com"]

    bad = await client.get("/api/v1/admin/users", params={"cursor": "nope"})
    assert bad.status_code == 422
    assert bad.json()["detail"] == "invalid_cursor"
    await grace.aclose()


async def test_detail_counts_activity_but_never_content(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    grace = await open_client()
    await register(grace, email="grace@example.com", display_name="Grace")
    created = await grace.post(
        "/api/v1/diary/entries",
        json={
            "title": "A private title",
            "document": {
                "type": "doc",
                "schemaVersion": 1,
                "content": [
                    {
                        "type": "paragraph",
                        "content": [{"type": "text", "text": "a private body"}],
                    }
                ],
            },
        },
        headers=csrf_headers(grace),
    )
    assert created.status_code == 201, created.text
    grace_id = await me_id(grace)
    await make_admin(client, engine, "ada@example.com")

    response = await client.get(f"/api/v1/admin/users/{grace_id}")
    detail = response.json()

    assert detail["activity"]["diary_entries"] == 1
    assert detail["activity"]["accounts"] == 2  # the starter cash + bank accounts
    assert "A private title" not in response.text
    assert "a private body" not in response.text
    await grace.aclose()


async def test_a_status_change_needs_step_up_and_signs_the_account_out(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    grace = await open_client()
    await register(grace, email="grace@example.com")
    secret = await make_admin(client, engine, "ada@example.com")
    grace_id = await me_id(grace)

    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE sessions SET reauthenticated_at = now() - interval '6 minutes'")
        )

    stale = await client.patch(
        f"/api/v1/admin/users/{grace_id}/status",
        json={"status": "suspended"},
        headers=csrf_headers(client),
    )
    assert stale.status_code == 401
    assert stale.json()["detail"] == "reauth_required"

    reauthed = await client.post(
        "/api/v1/auth/reauth",
        json={"password": PASSWORD, "code": code_for(secret, 1)},
        headers=csrf_headers(client),
    )
    assert reauthed.status_code == 204, reauthed.text

    done = await client.patch(
        f"/api/v1/admin/users/{grace_id}/status",
        json={"status": "suspended"},
        headers=csrf_headers(client),
    )
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "suspended"
    assert done.json()["session_count"] == 0
    assert (await grace.get("/api/v1/me")).status_code == 401
    await grace.aclose()


async def test_role_changes_require_an_enrolled_factor(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    grace = await open_client()
    await register(grace, email="grace@example.com")
    await make_admin(client, engine, "ada@example.com")
    grace_id = await me_id(grace)

    too_early = await client.patch(
        f"/api/v1/admin/users/{grace_id}/role",
        json={"role": "admin"},
        headers=csrf_headers(client),
    )
    assert too_early.status_code == 409
    assert too_early.json()["detail"] == "mfa_required_for_role"

    from api_helpers import enable_mfa

    await enable_mfa(grace)
    promoted = await client.patch(
        f"/api/v1/admin/users/{grace_id}/role",
        json={"role": "admin"},
        headers=csrf_headers(client),
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["role"] == "admin"
    await grace.aclose()


async def test_revoking_sessions_and_resetting_mfa(client, engine: AsyncEngine) -> None:
    await register(client)
    grace = await open_client()
    await register(grace, email="grace@example.com")
    from api_helpers import enable_mfa

    await enable_mfa(grace)
    await make_admin(client, engine, "ada@example.com")
    grace_id = await me_id(grace)

    revoked = await client.post(
        f"/api/v1/admin/users/{grace_id}/sessions/revoke", headers=csrf_headers(client)
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["revoked"] == 1
    assert (await grace.get("/api/v1/me")).status_code == 401

    reset = await client.post(
        f"/api/v1/admin/users/{grace_id}/mfa/reset", headers=csrf_headers(client)
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["mfa_state"] == "disabled"

    # With the factor gone, the next sign-in is the password alone.
    signed_in = await login(grace, email="grace@example.com")
    assert signed_in.status_code == 200, signed_in.text
    assert signed_in.json()["mfa_required"] is False
    await grace.aclose()


async def test_resetting_an_administrators_factor_lands_in_pending(
    client, engine: AsyncEngine
) -> None:
    await register(client)
    grace = await open_client()
    await register(grace, email="grace@example.com")
    await make_admin(client, engine, "ada@example.com")
    from api_helpers import enable_mfa

    await enable_mfa(grace)
    grace_id = await me_id(grace)
    await client.patch(
        f"/api/v1/admin/users/{grace_id}/role",
        json={"role": "admin"},
        headers=csrf_headers(client),
    )

    reset = await client.post(
        f"/api/v1/admin/users/{grace_id}/mfa/reset", headers=csrf_headers(client)
    )

    assert reset.status_code == 200, reset.text
    # The database forbids an administrator with no factor; "pending" is the
    # state that forces enrolment rather than leaving the account unprotected.
    assert reset.json()["mfa_state"] == "pending"
    assert reset.json()["role"] == "admin"
    await grace.aclose()


async def test_unknown_users_are_404(client, engine: AsyncEngine) -> None:
    await register(client)
    await make_admin(client, engine, "ada@example.com")
    missing = "00000000-0000-0000-0000-000000000000"
    paths = [
        ("GET", f"/api/v1/admin/users/{missing}"),
        ("PATCH", f"/api/v1/admin/users/{missing}/status"),
        ("PATCH", f"/api/v1/admin/users/{missing}/role"),
        ("POST", f"/api/v1/admin/users/{missing}/sessions/revoke"),
        ("POST", f"/api/v1/admin/users/{missing}/mfa/reset"),
    ]
    for method, path in paths:
        response = await client.request(
            method,
            path,
            json={"status": "suspended", "role": "user"},
            headers=csrf_headers(client),
        )
        assert response.status_code == 404, (path, response.text)
        assert response.json()["detail"] == "user_not_found"


async def test_audit_lists_every_guarded_change(client, engine: AsyncEngine) -> None:
    await register(client)
    grace = await open_client()
    await register(grace, email="grace@example.com")
    await make_admin(client, engine, "ada@example.com")
    grace_id = await me_id(grace)
    await client.patch(
        f"/api/v1/admin/users/{grace_id}/status",
        json={"status": "suspended"},
        headers=csrf_headers(client),
    )
    await client.post(
        f"/api/v1/admin/users/{grace_id}/sessions/revoke", headers=csrf_headers(client)
    )

    page = (
        await client.get(
            "/api/v1/admin/audit", params={"action": "admin.user.status_changed"}
        )
    ).json()

    assert page["total"] == 1
    row = page["items"][0]
    assert row["action"] == "admin.user.status_changed"
    assert row["target_id"] == grace_id
    assert row["metadata"] == {"from": "active", "to": "suspended"}
    assert row["actor_role"] == "admin"

    everything = (await client.get("/api/v1/admin/audit")).json()
    actions = {item["action"] for item in everything["items"]}
    assert {"admin.user.status_changed", "admin.user.sessions_revoked"} <= actions
    await grace.aclose()


async def test_health_says_honestly_that_no_backup_is_recorded(
    client, engine: AsyncEngine, tmp_path
) -> None:
    from app.core.config import get_settings

    await register(client)
    await make_admin(client, engine, "ada@example.com")

    settings = get_settings()
    original = settings.backup_manifest_path
    settings.backup_manifest_path = tmp_path / "absent" / "restore-point.json"
    try:
        health = (await client.get("/api/v1/admin/health")).json()
    finally:
        settings.backup_manifest_path = original

    assert health["status"] == "ok"
    assert health["database"] == "up"
    assert health["active_sessions"] == 1
    assert health["audit_events"] >= 1
    assert health["backup"]["recorded_at"] is None
    assert health["backup"]["dump"] is None
    assert health["backup"]["note"] == "No backup recorded yet."
    assert health["drill"]["passed"] is None
    assert health["drill"]["note"] == "No restore drill recorded yet."


async def test_a_configured_marker_is_read_rather_than_invented(
    client, engine: AsyncEngine, tmp_path
) -> None:
    from app.core.config import get_settings

    await register(client)
    await make_admin(client, engine, "ada@example.com")
    marker = tmp_path / "restore-point.json"
    settings = get_settings()
    original = settings.backup_manifest_path
    settings.backup_manifest_path = marker
    try:
        before = (await client.get("/api/v1/admin/health")).json()
        assert before["backup"]["recorded_at"] is None

        marker.write_text('{"created_at": "2026-11-30T02:00:00+00:00"}', encoding="utf-8")
        after = (await client.get("/api/v1/admin/health")).json()
        assert after["backup"]["recorded_at"] == "2026-11-30T02:00:00Z"
        assert "marker" in after["backup"]["note"]
    finally:
        settings.backup_manifest_path = original


async def test_health_reports_the_drill_beside_the_manifest(
    client, engine: AsyncEngine, tmp_path
) -> None:
    from app.core.config import get_settings

    await register(client)
    await make_admin(client, engine, "ada@example.com")
    marker = tmp_path / "restore-point.json"
    marker.write_text(
        json.dumps(
            {
                "created_at": "2026-11-30T02:00:00+00:00",
                "dump": "db-20261130T020000Z.dump",
                "dump_bytes": 8192,
                "row_counts": {"users": 3},
                "finance_totals": {"income": "10.00"},
            }
        ),
        encoding="utf-8",
    )

    settings = get_settings()
    original = settings.backup_manifest_path
    settings.backup_manifest_path = marker
    try:
        before = (await client.get("/api/v1/admin/health")).json()
        assert before["backup"]["dump"] == "db-20261130T020000Z.dump"
        assert before["backup"]["byte_size"] == 8192
        assert before["drill"]["passed"] is None

        (tmp_path / "restore-drill.json").write_text(
            json.dumps(
                {
                    "run_at": "2026-11-30T03:00:00Z",
                    "status": "passed",
                    "backup": "db-20261130T020000Z.dump",
                    "tables_checked": 19,
                }
            ),
            encoding="utf-8",
        )
        after = (await client.get("/api/v1/admin/health")).json()
        assert after["drill"]["passed"] is True
        assert after["drill"]["run_at"] == "2026-11-30T03:00:00Z"
        assert after["drill"]["stale"] is False

        (tmp_path / "restore-drill.json").write_text(
            json.dumps(
                {
                    "run_at": "2026-11-30T04:00:00Z",
                    "status": "failed",
                    "backup": "db-20261130T020000Z.dump",
                    "reason": "missing dump file",
                }
            ),
            encoding="utf-8",
        )
        failed = (await client.get("/api/v1/admin/health")).json()
        assert failed["drill"]["passed"] is False
        assert "not proven" in failed["drill"]["note"]
    finally:
        settings.backup_manifest_path = original

    # The panel shows the marker and the drill, never what is inside them.
    blob = json.dumps(after)
    assert "row_counts" not in blob
    assert "finance_totals" not in blob
    assert set(after["backup"]) == {"recorded_at", "dump", "byte_size", "note"}


async def test_a_drill_older_than_the_newest_backup_is_stale(
    client, engine: AsyncEngine, tmp_path
) -> None:
    from app.core.config import get_settings

    await register(client)
    await make_admin(client, engine, "ada@example.com")
    marker = tmp_path / "restore-point.json"
    marker.write_text(
        json.dumps(
            {
                "created_at": "2026-11-30T02:00:00+00:00",
                "dump": "db-20261130T020000Z.dump",
            }
        ),
        encoding="utf-8",
    )
    report = tmp_path / "restore-drill.json"
    report.write_text(
        json.dumps(
            {
                "run_at": "2026-11-30T01:00:00Z",
                "status": "passed",
                "backup": "db-20261130T020000Z.dump",
            }
        ),
        encoding="utf-8",
    )

    settings = get_settings()
    original = settings.backup_manifest_path
    settings.backup_manifest_path = marker
    try:
        stale = (await client.get("/api/v1/admin/health")).json()
        assert stale["drill"]["passed"] is True
        assert stale["drill"]["stale"] is True
        assert "predates the newest backup" in stale["drill"]["note"]

        report.write_text(
            json.dumps(
                {
                    "run_at": "2026-11-30T03:00:00Z",
                    "status": "passed",
                    "backup": "db-20261130T020000Z.dump",
                }
            ),
            encoding="utf-8",
        )
        fresh = (await client.get("/api/v1/admin/health")).json()
        assert fresh["drill"]["stale"] is False
        assert "checks matched" in fresh["drill"]["note"]
    finally:
        settings.backup_manifest_path = original


async def test_no_admin_schema_has_a_content_field() -> None:
    offenders: list[str] = []
    for name in dir(admin_schemas):
        member = getattr(admin_schemas, name)
        if not (isinstance(member, type) and issubclass(member, pydantic.BaseModel)):
            continue
        fields = set(member.model_fields)
        leaked = fields & FORBIDDEN_FIELDS
        if leaked:
            offenders.append(f"{name}: {sorted(leaked)}")
    assert offenders == []


async def test_the_cli_audit_row_says_an_operator_did_it(
    client, engine: AsyncEngine
) -> None:
    """The audit trail must distinguish a shell action from a panel one."""
    await register(client)
    user = await fetch_user(engine, "ada@example.com")
    async with SessionLocal() as db:
        await audit_record(
            db,
            "admin.bootstrap.created",
            actor_role="cli",
            target_type="user",
            target_id=user["id"],
            metadata={"email": "ada@example.com"},
        )
        await db.commit()
    await make_admin(client, engine, "ada@example.com")
    page = (
        await client.get("/api/v1/admin/audit", params={"action": "admin.bootstrap"})
    ).json()

    assert page["total"] == 1
    assert page["items"][0]["actor_role"] == "cli"
    assert page["items"][0]["actor_user_id"] is None
