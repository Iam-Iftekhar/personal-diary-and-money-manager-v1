"""API — the dashboard: one request, and every figure traceable to its module.

The phase gate is specific: the front page's money figures must equal the
finance module's for the same month, its counts must equal the tasks module's,
and a brand-new notebook must get a useful first page rather than a blank one or
a 500. These tests compare the aggregate against the routes it summarises rather
than against literals, so a change in either would fail here.
"""

from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

import pytest

from api_helpers import csrf_headers, open_client, register
from app.services.tasks import local_date

DHAKA = ZoneInfo("Asia/Dhaka")


@pytest.fixture(autouse=True)
async def signed_in(client):
    await register(client)
    return client


def today_in(zone: ZoneInfo = DHAKA) -> datetime.date:
    return local_date(datetime.datetime.now(datetime.UTC), zone)


def at_local(day: datetime.date, hour: int, zone: ZoneInfo = DHAKA) -> str:
    return datetime.datetime.combine(day, datetime.time(hour), tzinfo=zone).isoformat()


def doc(message: str) -> dict:
    return {
        "type": "doc",
        "schemaVersion": 1,
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": message}]}],
    }


async def dashboard(client) -> dict:
    response = await client.get("/api/v1/dashboard")
    assert response.status_code == 200, response.text
    return response.json()


async def add_task(client, **overrides) -> dict:
    response = await client.post(
        "/api/v1/tasks", json={"title": "A task", **overrides}, headers=csrf_headers(client)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def add_entry(client, **overrides) -> dict:
    response = await client.post(
        "/api/v1/diary/entries",
        json={
            "title": "A day",
            "entry_date": today_in().isoformat(),
            "document": doc("Something worth keeping."),
            **overrides,
        },
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def add_bill(client, **overrides) -> dict:
    response = await client.post(
        "/api/v1/finance/bills",
        json={
            "name": "A bill",
            "amount": "100.00",
            "due_on": (today_in() + datetime.timedelta(days=1)).isoformat(),
            **overrides,
        },
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def add_transaction(client, *, amount: str, kind: str, day: datetime.date) -> None:
    accounts = {row["name"]: row for row in (await client.get("/api/v1/finance/accounts")).json()}
    categories = {
        row["name"]: row for row in (await client.get("/api/v1/finance/categories")).json()
    }
    response = await client.post(
        "/api/v1/finance/transactions",
        json={
            "account_id": accounts["Cash"]["id"],
            "category_id": categories["Salary" if kind == "income" else "Groceries"]["id"],
            "kind": kind,
            "amount": amount,
            "occurred_on": day.isoformat(),
            "description": "A ledger row",
        },
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text


async def test_month_figures_equal_the_finance_module(client) -> None:
    today = today_in()
    month = today.strftime("%Y-%m")
    await add_transaction(client, kind="income", amount="10000.00", day=today)
    await add_transaction(client, kind="expense", amount="2500.00", day=today)

    figures = (await client.get("/api/v1/finance/overview", params={"month": month})).json()
    page = await dashboard(client)

    assert figures["month"] == month
    assert page["currency"] == figures["currency"]
    assert page["money"]["income"] == figures["current"]["income"] == "10000.00"
    assert page["money"]["expense"] == figures["current"]["expense"] == "2500.00"
    assert page["money"]["savings"] == figures["current"]["savings"] == "7500.00"
    assert page["money"]["balance"] == figures["balance"]


async def test_task_counts_and_the_today_strip_match_the_tasks_module(client) -> None:
    today = today_in()
    await add_task(
        client, title="Yesterday's leftover", due_at=at_local(today - datetime.timedelta(days=1), 9)
    )
    for index in range(6):
        await add_task(client, title=f"Today {index}", due_at=at_local(today, 8 + index))
    await add_task(client, title="Someday")

    counts = (await client.get("/api/v1/tasks/summary")).json()
    today_view = (await client.get("/api/v1/tasks", params={"view": "today"})).json()
    overdue_view = (await client.get("/api/v1/tasks", params={"view": "overdue"})).json()
    page = await dashboard(client)

    assert page["tasks"]["today"] == counts["today"] == 6
    # "Overdue" depends on the clock, so compare the two routes rather than a
    # literal, and prove the block is not simply empty.
    assert page["tasks"]["overdue"] == counts["overdue"]
    assert "Yesterday's leftover" in {row["title"] for row in overdue_view}
    assert page["tasks"]["completed_today"] == counts["completed_today"] == 0
    # The hero strip is a short list, so it stops at five while the count is six.
    assert len(page["tasks"]["due_today"]) == 5
    assert [row["id"] for row in page["tasks"]["due_today"]] == [
        row["id"] for row in today_view[:5]
    ]

    await client.patch(
        f"/api/v1/tasks/{today_view[0]['id']}",
        json={"status": "completed"},
        headers=csrf_headers(client),
    )
    after = await dashboard(client)
    assert after["tasks"]["today"] == 5
    assert after["tasks"]["completed_today"] == 1
    assert today_view[0]["id"] not in {row["id"] for row in after["tasks"]["due_today"]}


async def test_entries_are_the_three_most_recent_with_their_excerpts(client) -> None:
    today = today_in()
    await add_entry(
        client, title="Oldest", entry_date=(today - datetime.timedelta(days=3)).isoformat()
    )
    await add_entry(
        client, title="Newest", entry_date=(today - datetime.timedelta(days=1)).isoformat()
    )
    await add_entry(
        client, title="Middle", entry_date=(today - datetime.timedelta(days=2)).isoformat()
    )
    archived = await add_entry(client, title="Hidden", entry_date=today.isoformat())
    await client.patch(
        f"/api/v1/diary/entries/{archived['id']}",
        json={"is_archived": True},
        headers=csrf_headers(client),
    )

    page = await dashboard(client)
    assert [entry["title"] for entry in page["entries"]] == ["Newest", "Middle", "Oldest"]
    assert page["entries"][0]["excerpt"] == "Something worth keeping."
    # The list shape is the diary's own, so the front page can link straight in.
    assert page["entries"][0]["entry_date"] == (today - datetime.timedelta(days=1)).isoformat()


async def test_budgets_and_bills_are_short_unpaid_lists(client) -> None:
    categories = [
        row
        for row in (await client.get("/api/v1/finance/categories")).json()
        if row["kind"] == "expense"
    ]
    assert len(categories) >= 4
    month_start = today_in().replace(day=1).isoformat()
    for row in categories[:4]:
        created = await client.post(
            "/api/v1/finance/budgets",
            json={
                "period_month": month_start,
                "category_id": row["id"],
                "amount_limit": "1000.00",
            },
            headers=csrf_headers(client),
        )
        assert created.status_code == 201, created.text

    today = today_in()
    for offset in range(1, 7):
        await add_bill(
            client,
            name=f"Bill {offset}",
            due_on=(today + datetime.timedelta(days=offset)).isoformat(),
        )
    await add_bill(
        client, name="Far away", due_on=(today + datetime.timedelta(days=120)).isoformat()
    )

    page = await dashboard(client)
    assert len(page["budgets"]) == 3
    assert all(row["period_month"] == month_start for row in page["budgets"])
    assert [row["name"] for row in page["bills"]] == [
        "Bill 1",
        "Bill 2",
        "Bill 3",
        "Bill 4",
        "Bill 5",
    ]
    assert all(row["is_paid"] is False for row in page["bills"])
    assert page["bills"][0]["due_in_days"] == 1


async def test_a_paid_bill_leaves_the_front_page(client) -> None:
    bill = await add_bill(client, name="Internet")
    accounts = (await client.get("/api/v1/finance/accounts")).json()
    categories = {
        row["name"]: row for row in (await client.get("/api/v1/finance/categories")).json()
    }
    paid = await client.post(
        f"/api/v1/finance/bills/{bill['id']}/pay",
        json={"account_id": accounts[0]["id"], "category_id": categories["Bills"]["id"]},
        headers=csrf_headers(client),
    )
    assert paid.status_code == 200, paid.text

    page = await dashboard(client)
    assert page["bills"] == []
    # Paying a bill writes the expense, so the dashboard's month moves with it.
    assert page["money"]["expense"] == "100.00"


async def test_a_new_notebook_gets_a_useful_first_page(client) -> None:
    page = await dashboard(client)

    assert page["timezone"] == "Asia/Dhaka"
    assert page["local_date"] == today_in().isoformat()
    assert 0 <= page["local_hour"] <= 23
    assert page["currency"] == "BDT"
    assert page["tasks"] == {
        "today": 0,
        "overdue": 0,
        "completed_today": 0,
        "due_today": [],
    }
    assert page["entries"] == []
    assert page["budgets"] == []
    assert page["bills"] == []
    assert page["money"] == {
        "income": "0.00",
        "expense": "0.00",
        "savings": "0.00",
        "balance": "0.00",
    }


async def test_a_second_notebook_sees_none_of_the_first(client) -> None:
    tasks = [await add_task(client, title="Ada's task", due_at=at_local(today_in(), 9))]
    entries = [await add_entry(client, title="Ada's page")]
    bills = [await add_bill(client, name="Ada's bill")]
    await add_transaction(client, kind="income", amount="500.00", day=today_in())

    other = await open_client()
    try:
        await register(other, email="grace@example.com", display_name="Grace")
        page = await dashboard(other)

        assert page["tasks"] == {
            "today": 0,
            "overdue": 0,
            "completed_today": 0,
            "due_today": [],
        }
        assert page["entries"] == []
        assert page["bills"] == []
        assert page["money"]["income"] == "0.00"
        assert page["money"]["balance"] == "0.00"
        seen = {row["id"] for row in page["tasks"]["due_today"]}
        seen |= {row["id"] for row in page["entries"]}
        seen |= {row["id"] for row in page["bills"]}
        assert seen.isdisjoint({tasks[0]["id"], entries[0]["id"], bills[0]["id"]})
    finally:
        await other.aclose()


async def test_the_front_page_needs_a_session(client) -> None:
    anonymous = await open_client()
    try:
        assert (await anonymous.get("/api/v1/dashboard")).status_code == 401
    finally:
        await anonymous.aclose()
