"""API — tasks: fast add, views, timezones, reminders, categories, isolation.

The assertions the phase gate names: "today" and "this week" are the account's
local days rather than the server's, overdue comes from the clock, every list is
filtered by the caller, the summary equals the lists it summarises, and a second
notebook can neither read nor write the first one's tasks.
"""

from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from api_helpers import csrf_headers, open_client, register
from app.services.tasks import day_window, local_date, week_window, zone_for

DHAKA = ZoneInfo("Asia/Dhaka")


@pytest.fixture(autouse=True)
async def signed_in(client):
    await register(client)
    return client


def now_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def today_in(zone: ZoneInfo = DHAKA) -> datetime.date:
    return local_date(now_utc(), zone)


def at_local(day: datetime.date, hour: int, zone: ZoneInfo = DHAKA) -> str:
    return datetime.datetime.combine(day, datetime.time(hour), tzinfo=zone).isoformat()


async def add_task(client, **overrides) -> dict:
    body = {"title": "Water the plants", **overrides}
    response = await client.post(
        "/api/v1/tasks", json=body, headers=csrf_headers(client)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def rows(client, view: str, **params) -> list[dict]:
    response = await client.get(
        "/api/v1/tasks", params={"view": view, **params}
    )
    assert response.status_code == 200, response.text
    return response.json()


async def titles(client, view: str, **params) -> list[str]:
    return [row["title"] for row in await rows(client, view, **params)]


async def summary(client) -> dict:
    response = await client.get("/api/v1/tasks/summary")
    assert response.status_code == 200, response.text
    return response.json()


async def test_fast_add_records_a_pending_task_and_seeds_a_category(client) -> None:
    categories = (await client.get("/api/v1/tasks/categories")).json()
    assert [row["name"] for row in categories] == ["Personal"]

    task = await add_task(client, title="  Buy   milk  ")
    assert task["title"] == "Buy milk"  # whitespace folded, as elsewhere
    assert task["priority"] == "normal"
    assert task["status"] == "pending"
    assert task["due_at"] is None
    assert task["completed_at"] is None
    assert task["category_id"] is None
    assert task["overdue"] is False

    blank = await client.post(
        "/api/v1/tasks", json={"title": "   "}, headers=csrf_headers(client)
    )
    assert blank.status_code == 422

    naive = await client.post(
        "/api/v1/tasks",
        json={"title": "No zone", "due_at": "2026-11-28T09:00:00"},
        headers=csrf_headers(client),
    )
    assert naive.status_code == 422

    extra = await client.post(
        "/api/v1/tasks",
        json={"title": "Smuggled", "status": "completed"},
        headers=csrf_headers(client),
    )
    assert extra.status_code == 422


async def test_views_are_local_days_and_the_summary_matches_them(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    today = today_in()
    # "Overdue" is the clock's opinion: run at 23:30 and a task due today at
    # 23:00 is already late, which would make the literal counts below depend
    # on the hour the suite happened to run. Freeze the clock the routes read.
    frozen = datetime.datetime.combine(today, datetime.time(12), tzinfo=DHAKA)
    monkeypatch.setattr("app.api.v1.tasks._now", lambda: frozen)
    week_start, week_end = week_window(today, DHAKA, 0)
    before_week = week_start.date() - datetime.timedelta(days=3)
    after_week = week_end.date()

    overdue = await add_task(
        client, title="Overdue thing", due_at=at_local(before_week, 9)
    )
    await add_task(client, title="Today's thing", due_at=at_local(today, 23))
    await add_task(client, title="Beyond this week", due_at=at_local(after_week, 9))
    await add_task(client, title="Someday")

    assert overdue["overdue"] is True
    assert set(await titles(client, "overdue")) == {"Overdue thing"}
    assert set(await titles(client, "today")) == {"Today's thing"}
    # Only today's task falls inside the local week; the rest sit on either side
    # of its half-open boundaries.
    assert set(await titles(client, "week")) == {"Today's thing"}
    assert set(await titles(client, "all")) == {
        "Overdue thing",
        "Today's thing",
        "Beyond this week",
        "Someday",
    }

    counts = await summary(client)
    assert counts == {
        "overdue": 1,
        "today": 1,
        "week": 1,
        "pending": 4,
        "completed_today": 0,
    }
    for view, key in (
        ("overdue", "overdue"),
        ("today", "today"),
        ("week", "week"),
        ("all", "pending"),
    ):
        assert counts[key] == len(await rows(client, view))


async def test_completing_stamps_the_time_and_moves_the_task(client) -> None:
    task = await add_task(client, title="Send the letter")
    done = await client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"status": "completed"},
        headers=csrf_headers(client),
    )
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed"
    assert done.json()["completed_at"] is not None

    assert (await summary(client))["completed_today"] == 1
    assert await titles(client, "all") == []
    assert await titles(client, "completed") == ["Send the letter"]

    reopened = await client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"status": "pending"},
        headers=csrf_headers(client),
    )
    assert reopened.json()["completed_at"] is None
    assert (await summary(client))["completed_today"] == 0
    assert await titles(client, "all") == ["Send the letter"]


async def test_filters_narrow_by_priority_category_and_text(client) -> None:
    categories = (await client.get("/api/v1/tasks/categories")).json()
    personal = categories[0]["id"]
    await add_task(client, title="Call the dentist", priority="high", category_id=personal)
    await add_task(client, title="Read a chapter", priority="low")
    await add_task(
        client,
        title="Dentist follow-up",
        priority="high",
        category_id=personal,
        notes="Ask about the x-ray",
    )

    assert set(await titles(client, "all", priority="high", category=personal)) == {
        "Call the dentist",
        "Dentist follow-up",
    }
    assert await titles(client, "all", priority="low") == ["Read a chapter"]
    assert set(await titles(client, "all", category=personal)) == {
        "Call the dentist",
        "Dentist follow-up",
    }
    assert set(await titles(client, "all", q="dentist")) == {
        "Call the dentist",
        "Dentist follow-up",
    }
    assert await titles(client, "all", q="x-ray") == ["Dentist follow-up"]


async def test_reminders_surface_past_times_and_dismissing_clears_them(client) -> None:
    past = (now_utc() - datetime.timedelta(minutes=5)).isoformat()
    future = (now_utc() + datetime.timedelta(days=1)).isoformat()
    due = await add_task(client, title="Take the bins out", remind_at=past)
    await add_task(client, title="Later reminder", remind_at=future)

    reminders = (await client.get("/api/v1/tasks/reminders")).json()
    assert [row["title"] for row in reminders] == ["Take the bins out"]

    cleared = await client.patch(
        f"/api/v1/tasks/{due['id']}",
        json={"remind_at": None},
        headers=csrf_headers(client),
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["remind_at"] is None
    assert (await client.get("/api/v1/tasks/reminders")).json() == []

    again = await add_task(client, title="Take the bins out", remind_at=past)
    await client.patch(
        f"/api/v1/tasks/{again['id']}",
        json={"status": "completed"},
        headers=csrf_headers(client),
    )
    assert (await client.get("/api/v1/tasks/reminders")).json() == []


async def test_categories_are_editable_and_protected_while_used(client) -> None:
    created = await client.post(
        "/api/v1/tasks/categories",
        json={"name": "Errands", "color": "#A4663A"},
        headers=csrf_headers(client),
    )
    assert created.status_code == 201, created.text
    category = created.json()

    duplicate = await client.post(
        "/api/v1/tasks/categories",
        json={"name": "errands"},
        headers=csrf_headers(client),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "task_category_exists"

    renamed = await client.patch(
        f"/api/v1/tasks/categories/{category['id']}",
        json={"name": "Town errands"},
        headers=csrf_headers(client),
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Town errands"

    task = await add_task(client, title="Post the parcel", category_id=category["id"])
    assert task["category_name"] == "Town errands"
    refused = await client.delete(
        f"/api/v1/tasks/categories/{category['id']}", headers=csrf_headers(client)
    )
    assert refused.status_code == 409
    assert refused.json()["detail"] == "task_category_in_use"

    await client.delete(f"/api/v1/tasks/{task['id']}", headers=csrf_headers(client))
    removed = await client.delete(
        f"/api/v1/tasks/categories/{category['id']}", headers=csrf_headers(client)
    )
    assert removed.status_code == 204


async def test_two_notebooks_are_isolated(client) -> None:
    categories = (await client.get("/api/v1/tasks/categories")).json()
    mine = await add_task(
        client,
        title="Ada's private task",
        priority="urgent",
        category_id=categories[0]["id"],
        remind_at=(now_utc() - datetime.timedelta(minutes=1)).isoformat(),
    )

    other = await open_client()
    try:
        await register(other, email="grace@example.com", display_name="Grace")
        assert (await other.get("/api/v1/tasks")).json() == []
        assert (await other.get("/api/v1/tasks/reminders")).json() == []
        theirs = (await other.get("/api/v1/tasks/summary")).json()
        assert theirs == {
            "overdue": 0,
            "today": 0,
            "week": 0,
            "pending": 0,
            "completed_today": 0,
        }
        their_categories = (await other.get("/api/v1/tasks/categories")).json()
        assert [row["name"] for row in their_categories] == ["Personal"]
        assert categories[0]["id"] not in {row["id"] for row in their_categories}

        stolen = await other.post(
            "/api/v1/tasks",
            json={"title": "Borrowed", "category_id": categories[0]["id"]},
            headers=csrf_headers(other),
        )
        assert stolen.status_code == 404
        assert stolen.json()["detail"] == "task_category_not_found"

        for method, path, body in (
            ("patch", f"/api/v1/tasks/{mine['id']}", {"title": "Stolen"}),
            ("delete", f"/api/v1/tasks/{mine['id']}", None),
            ("patch", f"/api/v1/tasks/categories/{categories[0]['id']}", {"name": "Stolen"}),
            ("delete", f"/api/v1/tasks/categories/{categories[0]['id']}", None),
        ):
            kwargs = {"headers": csrf_headers(other)}
            if body is not None:
                kwargs["json"] = body
            response = await getattr(other, method)(path, **kwargs)
            assert response.status_code == 404, (method, path, response.text)

        assert await titles(client, "all") == ["Ada's private task"]
    finally:
        await other.aclose()


def test_local_day_and_week_windows_across_zones() -> None:
    instant = datetime.datetime(2026, 11, 28, 20, 0, tzinfo=datetime.UTC)

    dhaka = zone_for("Asia/Dhaka")
    assert local_date(instant, dhaka) == datetime.date(2026, 11, 29)
    start, end = day_window(datetime.date(2026, 11, 29), dhaka)
    assert start == datetime.datetime(2026, 11, 28, 18, 0, tzinfo=datetime.UTC)
    assert end == datetime.datetime(2026, 11, 29, 18, 0, tzinfo=datetime.UTC)

    # The same instant is still the 28th eleven hours behind UTC…
    assert local_date(instant, zone_for("Pacific/Midway")) == datetime.date(2026, 11, 28)
    # …and already the 29th fourteen hours ahead.
    assert local_date(
        datetime.datetime(2026, 11, 28, 12, 0, tzinfo=datetime.UTC),
        zone_for("Pacific/Kiritimati"),
    ) == datetime.date(2026, 11, 29)

    # A DST offset changes the UTC boundary, not the local day.
    london = zone_for("Europe/London")
    assert local_date(
        datetime.datetime(2026, 7, 1, 23, 30, tzinfo=datetime.UTC), london
    ) == datetime.date(2026, 7, 2)
    summer_start, _ = day_window(datetime.date(2026, 7, 2), london)
    assert summer_start == datetime.datetime(2026, 7, 1, 23, 0, tzinfo=datetime.UTC)

    # A Sunday-first week is seven local days, ending exactly seven days later.
    kiritimati = zone_for("Pacific/Kiritimati")
    week_start, week_end = week_window(datetime.date(2026, 11, 29), kiritimati, 0)
    assert week_start == datetime.datetime(2026, 11, 28, 10, 0, tzinfo=datetime.UTC)
    assert week_end == datetime.datetime(2026, 12, 5, 10, 0, tzinfo=datetime.UTC)

    # Saturday 28 November belongs to the week beginning Monday 23 November.
    monday_start, _ = week_window(datetime.date(2026, 11, 28), kiritimati, 1)
    assert monday_start == datetime.datetime(2026, 11, 22, 10, 0, tzinfo=datetime.UTC)

    assert zone_for("Not/AZone") == ZoneInfo("UTC")


async def test_a_patch_that_changes_nothing_writes_no_audit_row(
    client, engine: AsyncEngine
) -> None:
    """A no-op PATCH is not an update: no write, and no audit row claiming one."""

    task = await add_task(client, title="Sharpen the knives", priority="high")

    async def updated_rows() -> int:
        async with engine.begin() as conn:
            result = await conn.execute(
                text(
                    "SELECT count(*) FROM audit_events "
                    "WHERE action = 'tasks.task.updated'"
                )
            )
        return int(result.scalar_one())

    before = await updated_rows()
    same = await client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"title": "Sharpen the knives", "priority": "high"},
        headers=csrf_headers(client),
    )
    assert same.status_code == 200, same.text
    assert same.json()["title"] == "Sharpen the knives"
    assert await updated_rows() == before

    changed = await client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"title": "Sharpen the knives twice"},
        headers=csrf_headers(client),
    )
    assert changed.status_code == 200, changed.text
    assert await updated_rows() == before + 1
