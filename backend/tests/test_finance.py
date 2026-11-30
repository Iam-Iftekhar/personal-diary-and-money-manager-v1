"""API — finance: derived figures, transfers, cards, budgets, bills, recurrence.

The tests assert the properties the phase gate names: every figure comes from
the ledger, a transfer moves balances without touching income or expense, a card
purchase and its repayment are counted once, a cross-currency row is refused by
the database, and two ticks cannot generate a scheduled transaction twice.
"""

from __future__ import annotations

import asyncio
import datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from api_helpers import csrf_headers, fetch_user, open_client, register
from app.db.session import SessionLocal
from app.services.recurrence import generate_due

NOVEMBER = "2026-11"


@pytest.fixture(autouse=True)
async def signed_in(client):
    await register(client)
    return client


async def accounts_by_name(client) -> dict[str, dict]:
    rows = (await client.get("/api/v1/finance/accounts")).json()
    return {row["name"]: row for row in rows}


async def categories_by_name(client) -> dict[str, dict]:
    rows = (await client.get("/api/v1/finance/categories")).json()
    return {row["name"]: row for row in rows}


async def add_account(client, **overrides) -> dict:
    body = {"name": "Pocket", "kind": "cash", **overrides}
    response = await client.post(
        "/api/v1/finance/accounts", json=body, headers=csrf_headers(client)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def add_transaction(
    client,
    *,
    account_id: str,
    category_id: str,
    kind: str,
    amount: str,
    day: str = "2026-11-10",
    description: str = "Something",
) -> dict:
    response = await client.post(
        "/api/v1/finance/transactions",
        json={
            "account_id": account_id,
            "category_id": category_id,
            "kind": kind,
            "amount": amount,
            "occurred_on": day,
            "description": description,
        },
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def add_rule(client, *, account_id: str, category_id: str, **overrides) -> dict:
    body = {
        "kind": "expense",
        "frequency": "monthly",
        "starts_on": "2026-01-31",
        "account_id": account_id,
        "category_id": category_id,
        "amount": "500.00",
        "description": "Rent",
        **overrides,
    }
    response = await client.post(
        "/api/v1/finance/recurring", json=body, headers=csrf_headers(client)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def overview(client, month: str = NOVEMBER) -> dict:
    response = await client.get("/api/v1/finance/overview", params={"month": month})
    assert response.status_code == 200, response.text
    return response.json()


async def test_figures_are_derived_from_the_ledger(client) -> None:
    seeded = await accounts_by_name(client)
    assert seeded["Cash"]["balance"] == "0.00"
    assert seeded["Bank"]["balance"] == "0.00"
    empty = await overview(client)
    assert empty["current"] == {"income": "0.00", "expense": "0.00", "savings": "0.00"}
    assert empty["balance"] == "0.00"

    card = await add_account(
        client,
        name="Visa",
        kind="card",
        opening_balance="-5000.00",
        credit_limit="20000.00",
    )
    assert card["balance"] == "-5000.00"
    assert card["available_credit"] == "15000.00"

    categories = await categories_by_name(client)
    await add_transaction(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=categories["Salary"]["id"],
        kind="income",
        amount="10000.00",
    )
    await add_transaction(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=categories["Groceries"]["id"],
        kind="expense",
        amount="2500.00",
    )

    after = await accounts_by_name(client)
    assert after["Cash"]["balance"] == "7500.00"
    figures = await overview(client)
    assert figures["current"] == {
        "income": "10000.00",
        "expense": "2500.00",
        "savings": "7500.00",
    }
    # 7500 cash − 5000 card debt; net worth includes the liability.
    assert figures["balance"] == "2500.00"


async def test_a_transfer_moves_balances_without_touching_totals(client) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)
    await add_transaction(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=categories["Salary"]["id"],
        kind="income",
        amount="10000.00",
    )
    created = await client.post(
        "/api/v1/finance/transfers",
        json={
            "from_account_id": seeded["Cash"]["id"],
            "to_account_id": seeded["Bank"]["id"],
            "amount": "4000.00",
            "occurred_on": "2026-11-11",
            "note": "Savings",
        },
        headers=csrf_headers(client),
    )
    assert created.status_code == 201, created.text
    transfer = created.json()

    after = await accounts_by_name(client)
    assert after["Cash"]["balance"] == "6000.00"
    assert after["Bank"]["balance"] == "4000.00"
    figures = await overview(client)
    assert figures["current"]["income"] == "10000.00"
    assert figures["current"]["expense"] == "0.00"

    listing = (await client.get("/api/v1/finance/transfers")).json()
    assert [(row["from_account_name"], row["to_account_name"]) for row in listing] == [
        ("Cash", "Bank")
    ]

    restored = await client.delete(
        f"/api/v1/finance/transfers/{transfer['id']}", headers=csrf_headers(client)
    )
    assert restored.status_code == 204
    back = await accounts_by_name(client)
    assert back["Cash"]["balance"] == "10000.00"
    assert back["Bank"]["balance"] == "0.00"


async def test_a_card_purchase_and_its_repayment_are_counted_once(client) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)
    card = await add_account(
        client,
        name="Visa",
        kind="card",
        opening_balance="-1000.00",
        credit_limit="5000.00",
    )
    purchased = await add_transaction(
        client,
        account_id=card["id"],
        category_id=categories["Eating out"]["id"],
        kind="expense",
        amount="500.00",
        description="Lunch",
    )
    assert purchased["amount"] == "500.00"

    repaid = await client.post(
        "/api/v1/finance/transfers",
        json={
            "from_account_id": seeded["Bank"]["id"],
            "to_account_id": card["id"],
            "amount": "500.00",
            "occurred_on": "2026-11-12",
        },
        headers=csrf_headers(client),
    )
    assert repaid.status_code == 201, repaid.text

    figures = await overview(client)
    assert figures["current"]["expense"] == "500.00"  # once, at purchase
    assert figures["current"]["income"] == "0.00"  # a repayment is not income

    after = await accounts_by_name(client)
    assert after["Visa"]["balance"] == "-1000.00"
    assert after["Visa"]["available_credit"] == "4000.00"
    assert after["Bank"]["balance"] == "-500.00"
    assert figures["balance"] == "-1500.00"


async def test_kind_mismatch_is_refused_and_cross_currency_is_impossible(
    client, engine: AsyncEngine
) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)

    mismatch = await client.post(
        "/api/v1/finance/transactions",
        json={
            "account_id": seeded["Cash"]["id"],
            "category_id": categories["Groceries"]["id"],
            "kind": "income",
            "amount": "10.00",
            "occurred_on": "2026-11-10",
            "description": "Wrong way round",
        },
        headers=csrf_headers(client),
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["detail"] == "category_kind_mismatch"

    user = await fetch_user(engine, "ada@example.com")
    with pytest.raises(IntegrityError):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO transactions (user_id, account_id, category_id, kind, "
                    "currency, amount, occurred_on, description) VALUES "
                    "(:user, :account, :category, 'expense', 'USD', 10, '2026-11-01', 'Smuggled')"
                ),
                {
                    "user": user["id"],
                    "account": seeded["Cash"]["id"],
                    "category": categories["Groceries"]["id"],
                },
            )

    with pytest.raises(IntegrityError):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO transfers (user_id, from_account_id, to_account_id, "
                    "currency, amount, occurred_on) VALUES "
                    "(:user, :from_account, :to_account, 'USD', 10, '2026-11-01')"
                ),
                {
                    "user": user["id"],
                    "from_account": seeded["Cash"]["id"],
                    "to_account": seeded["Bank"]["id"],
                },
            )


async def test_budgets_track_spending_and_change_state(client) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)
    groceries = categories["Groceries"]["id"]

    created = await client.post(
        "/api/v1/finance/budgets",
        json={
            "period_month": "2026-11-01",
            "category_id": groceries,
            "amount_limit": "1000.00",
        },
        headers=csrf_headers(client),
    )
    assert created.status_code == 201, created.text
    assert created.json()["spent"] == "0.00"
    assert created.json()["state"] == "under"

    duplicate = await client.post(
        "/api/v1/finance/budgets",
        json={
            "period_month": "2026-11-01",
            "category_id": groceries,
            "amount_limit": "500.00",
        },
        headers=csrf_headers(client),
    )
    assert duplicate.status_code == 409

    await add_transaction(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=groceries,
        kind="expense",
        amount="800.00",
        description="Weekly shop",
    )
    near = (await client.get("/api/v1/finance/budgets", params={"month": NOVEMBER})).json()
    assert near[0]["spent"] == "800.00"
    assert near[0]["remaining"] == "200.00"
    assert near[0]["state"] == "near"

    await add_transaction(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=groceries,
        kind="expense",
        amount="300.00",
        description="Second shop",
    )
    over = (await client.get("/api/v1/finance/budgets", params={"month": NOVEMBER})).json()
    assert over[0]["state"] == "over"
    assert over[0]["remaining"] == "-100.00"

    figures = await overview(client)
    assert figures["budget_total"] == "1000.00"
    assert figures["budget_spent"] == "1100.00"


async def test_paying_a_bill_writes_the_expense_once(client) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)
    created = await client.post(
        "/api/v1/finance/bills",
        json={
            "name": "Internet",
            "amount": "1200.00",
            "due_on": "2026-11-20",
            "category_id": categories["Bills"]["id"],
        },
        headers=csrf_headers(client),
    )
    assert created.status_code == 201, created.text
    bill = created.json()
    assert bill["is_paid"] is False
    assert bill["overdue"] is True  # due before "today" in the test's clock

    paid = await client.post(
        f"/api/v1/finance/bills/{bill['id']}/pay",
        json={"account_id": seeded["Cash"]["id"]},
        headers=csrf_headers(client),
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["is_paid"] is True
    assert paid.json()["paid_transaction_id"]

    ledger = (
        await client.get("/api/v1/finance/transactions", params={"q": "Internet"})
    ).json()["items"]
    assert len(ledger) == 1
    assert ledger[0]["amount"] == "1200.00"

    again = await client.post(
        f"/api/v1/finance/bills/{bill['id']}/pay",
        json={"account_id": seeded["Cash"]["id"]},
        headers=csrf_headers(client),
    )
    assert again.status_code == 409

    catless = await client.post(
        "/api/v1/finance/bills",
        json={"name": "Rent", "amount": "5000.00", "due_on": "2026-11-25"},
        headers=csrf_headers(client),
    )
    assert catless.status_code == 201, catless.text
    before = (await client.get("/api/v1/finance/transactions")).json()["items"]
    refused = await client.post(
        f"/api/v1/finance/bills/{catless.json()['id']}/pay",
        json={"account_id": seeded["Cash"]["id"]},
        headers=csrf_headers(client),
    )
    assert refused.status_code == 422
    assert refused.json()["detail"] == "bill_category_required"
    after = (await client.get("/api/v1/finance/transactions")).json()["items"]
    assert len(after) == len(before)


async def test_recurring_dates_clamp_and_a_second_run_generates_nothing(
    client, engine: AsyncEngine
) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)
    rule = await add_rule(
        client, account_id=seeded["Cash"]["id"], category_id=categories["Home"]["id"]
    )
    user = await fetch_user(engine, "ada@example.com")

    async with SessionLocal() as db:
        first = await generate_due(db, user_id=user["id"], today=datetime.date(2026, 4, 2))
        await db.commit()
    assert first.generated == 3  # 31 Jan, 28 Feb (clamped), 31 Mar

    async with SessionLocal() as db:
        second = await generate_due(db, user_id=user["id"], today=datetime.date(2026, 4, 2))
        await db.commit()
    assert second.generated == 0

    rows = (
        await client.get(
            "/api/v1/finance/transactions",
            params={"from": "2026-01-01", "to": "2026-04-30", "q": "Rent"},
        )
    ).json()["items"]
    assert [row["occurred_on"] for row in rows] == [
        "2026-03-31",
        "2026-02-28",
        "2026-01-31",
    ]
    assert all(row["recurring_rule_id"] == rule["id"] for row in rows)


async def test_two_ticks_racing_produce_one_occurrence(
    client, engine: AsyncEngine
) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)
    await add_rule(
        client, account_id=seeded["Cash"]["id"], category_id=categories["Home"]["id"]
    )
    user = await fetch_user(engine, "ada@example.com")

    async def run() -> int:
        async with SessionLocal() as db:
            result = await generate_due(
                db, user_id=user["id"], today=datetime.date(2026, 3, 2)
            )
            await db.commit()
            return result.generated

    first, second = await asyncio.gather(run(), run())
    assert first + second == 2  # 31 Jan and 28 Feb only

    async with engine.begin() as conn:
        occurrences = await conn.scalar(
            text("SELECT count(*) FROM recurring_occurrences WHERE user_id = :user"),
            {"user": user["id"]},
        )
        transactions = await conn.scalar(
            text(
                "SELECT count(*) FROM transactions "
                "WHERE user_id = :user AND recurring_rule_id IS NOT NULL"
            ),
            {"user": user["id"]},
        )
    assert (occurrences, transactions) == (2, 2)


async def test_catch_up_is_bounded_and_late_rows_are_flagged(
    client, engine: AsyncEngine
) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)
    await add_rule(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=categories["Home"]["id"],
        frequency="daily",
        starts_on="2026-11-01",
    )
    user = await fetch_user(engine, "ada@example.com")
    async with SessionLocal() as db:
        result = await generate_due(
            db, user_id=user["id"], today=datetime.date(2026, 11, 5), limit=3
        )
        await db.commit()
    assert result.generated == 3  # capped, the rest carries to the next tick

    async with SessionLocal() as db:
        rest = await generate_due(db, user_id=user["id"], today=datetime.date(2026, 11, 5))
        await db.commit()
    assert rest.generated == 2
    assert rest.late == 0  # 4 Nov and 5 Nov are at most one day late

    async with engine.begin() as conn:
        late = await conn.scalar(
            text(
                "SELECT count(*) FROM recurring_occurrences "
                "WHERE user_id = :user AND generated_late"
            ),
            {"user": user["id"]},
        )
    assert late == 3  # 1, 2 and 3 November were generated late


async def test_a_rule_whose_account_is_archived_surfaces_an_error(
    client, engine: AsyncEngine
) -> None:
    categories = await categories_by_name(client)
    pocket = await add_account(client, name="Pocket")
    await add_rule(client, account_id=pocket["id"], category_id=categories["Home"]["id"])

    archived = await client.patch(
        f"/api/v1/finance/accounts/{pocket['id']}",
        json={"is_archived": True},
        headers=csrf_headers(client),
    )
    assert archived.status_code == 200, archived.text

    user = await fetch_user(engine, "ada@example.com")
    async with SessionLocal() as db:
        result = await generate_due(db, user_id=user["id"], today=datetime.date(2026, 2, 1))
        await db.commit()
    assert result.generated == 0
    assert [error["reason"] for error in result.errors] == ["account_archived"]

    listing = (await client.get("/api/v1/finance/recurring")).json()
    assert listing[0]["last_error"] == "account_archived"
    assert listing[0]["next_due_on"] is not None  # the schedule still reads forwards

    # Nothing was written: the rule waits for repair instead of half-generating.
    ledger = (await client.get("/api/v1/finance/transactions")).json()["items"]
    assert ledger == []


async def test_deletes_are_restricted_where_history_exists(
    client, engine: AsyncEngine
) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)
    await add_transaction(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=categories["Groceries"]["id"],
        kind="expense",
        amount="10.00",
    )

    account = await client.delete(
        f"/api/v1/finance/accounts/{seeded['Cash']['id']}", headers=csrf_headers(client)
    )
    assert account.status_code == 409
    assert account.json()["detail"] == "account_in_use"

    category = await client.delete(
        f"/api/v1/finance/categories/{categories['Groceries']['id']}",
        headers=csrf_headers(client),
    )
    assert category.status_code == 409
    assert category.json()["detail"] == "category_in_use"

    rule = await add_rule(
        client, account_id=seeded["Bank"]["id"], category_id=categories["Home"]["id"]
    )
    user = await fetch_user(engine, "ada@example.com")
    async with SessionLocal() as db:
        await generate_due(db, user_id=user["id"], today=datetime.date(2026, 2, 1))
        await db.commit()
    removed = await client.delete(
        f"/api/v1/finance/recurring/{rule['id']}", headers=csrf_headers(client)
    )
    assert removed.status_code == 204
    assert (await client.get("/api/v1/finance/recurring")).json() == []


async def test_two_tenants_are_isolated_and_the_export_is_own_rows_only(
    client, engine: AsyncEngine
) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)
    mine = await add_transaction(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=categories["Groceries"]["id"],
        kind="expense",
        amount="42.00",
        description="Ada's private ledger row",
    )
    bill = (
        await client.post(
            "/api/v1/finance/bills",
            json={"name": "Ada's bill", "amount": "10.00", "due_on": "2026-11-30"},
            headers=csrf_headers(client),
        )
    ).json()
    rule = await add_rule(
        client, account_id=seeded["Bank"]["id"], category_id=categories["Home"]["id"]
    )

    other = await open_client()
    try:
        await register(other, email="grace@example.com", display_name="Grace")
        assert (await other.get("/api/v1/finance/transactions")).json()["items"] == []
        theirs = (await other.get("/api/v1/finance/accounts")).json()
        assert {row["name"] for row in theirs} == {"Cash", "Bank"}
        assert all(row["balance"] == "0.00" for row in theirs)
        assert seeded["Cash"]["id"] not in {row["id"] for row in theirs}

        assert (
            await other.delete(
                f"/api/v1/finance/transactions/{mine['id']}", headers=csrf_headers(other)
            )
        ).status_code == 404
        assert (
            await other.patch(
                f"/api/v1/finance/accounts/{seeded['Cash']['id']}",
                json={"name": "Stolen"},
                headers=csrf_headers(other),
            )
        ).status_code == 404
        assert (
            await other.delete(
                f"/api/v1/finance/categories/{categories['Groceries']['id']}",
                headers=csrf_headers(other),
            )
        ).status_code == 404
        assert (
            await other.post(
                f"/api/v1/finance/bills/{bill['id']}/pay",
                json={"account_id": seeded["Cash"]["id"]},
                headers=csrf_headers(other),
            )
        ).status_code == 404
        assert (
            await other.patch(
                f"/api/v1/finance/recurring/{rule['id']}",
                json={"amount": "1.00"},
                headers=csrf_headers(other),
            )
        ).status_code == 404

        export = await other.get(
            "/api/v1/finance/transactions/export.csv", params={"from": "2026-01-01"}
        )
        assert export.status_code == 200
        assert "Ada's private ledger row" not in export.text
        assert export.text.splitlines()[0].startswith("date,kind,description")

        mine_export = await client.get(
            "/api/v1/finance/transactions/export.csv",
            params={"from": "2026-11-01", "to": "2026-11-30"},
        )
        assert "Ada's private ledger row" in mine_export.text
        assert "42.00" in mine_export.text
    finally:
        await other.aclose()


async def test_analytics_agree_with_the_ledger(client) -> None:
    seeded = await accounts_by_name(client)
    categories = await categories_by_name(client)
    await add_transaction(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=categories["Salary"]["id"],
        kind="income",
        amount="12000.00",
        day="2026-11-01",
    )
    await add_transaction(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=categories["Groceries"]["id"],
        kind="expense",
        amount="3000.00",
        day="2026-11-05",
    )
    await add_transaction(
        client,
        account_id=seeded["Cash"]["id"],
        category_id=categories["Groceries"]["id"],
        kind="expense",
        amount="1000.00",
        day="2026-10-05",
    )

    year = (await client.get("/api/v1/analytics/monthly", params={"year": 2026})).json()
    october = year["months"][9]
    november = year["months"][10]
    assert october == {
        "month": "2026-10",
        "income": "0.00",
        "expense": "1000.00",
        "savings": "-1000.00",
    }
    assert november["income"] == "12000.00"
    assert november["expense"] == "3000.00"
    assert november["savings"] == "9000.00"

    by_category = (
        await client.get(
            "/api/v1/analytics/categories",
            params={"from": "2026-11-01", "to": "2026-11-30"},
        )
    ).json()
    assert by_category["total"] == "3000.00"
    assert [(row["name"], row["total"], row["share"]) for row in by_category["items"]] == [
        ("Groceries", "3000.00", 1.0)
    ]

    trend = (await client.get("/api/v1/analytics/trend", params={"months": 3})).json()
    assert len(trend) == 3
    assert trend[-1]["month"] == NOVEMBER
    assert trend[-1]["savings"] == "9000.00"
