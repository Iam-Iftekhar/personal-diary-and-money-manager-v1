# Security review — phase 7, the front page

Phase 7 adds one read-only endpoint, `GET /api/v1/dashboard`, which returns the
whole front page in a single response: greeting context, the day's tasks, three
recent entries, the month's money figures, three budgets and five upcoming
bills. It introduces no new table, no new write path and no new client-supplied
identifier, so the security property is narrower than phases 4–6: the endpoint
must not widen what a caller can see, and each block must be the module's own
figure rather than a second computation of it.

**Result: no open high or critical finding.**

## Controls

| # | Control | Where |
| --- | --- | --- |
| 1 | The route takes no parameters at all — no user id, no month, no entry id — so there is no identifier to substitute. The owner is `auth.user` from the session. Test: `test_the_front_page_needs_a_session`. | `app/api/v1/dashboard.py` |
| 2 | Every block is read through the owner-scoped service that already serves the module: `tasks.summarise` and `tasks.load_tasks` (both start from `view_conditions`), `finance.overview`, `finance.budget_progress`, `finance.upcoming_bills`, and a `DiaryEntry` query filtered by `user_id`. No query in the dashboard service omits the owner filter. Tests: `test_a_second_notebook_sees_none_of_the_first`. | `app/services/dashboard.py` |
| 3 | Nothing is re-derived: figures are the finance module's `overview` rows, counts are the tasks module's `summarise` row, entries are the diary module's `EntrySummaryOut`, bills and budgets are the finance module's `BillOut`/`BudgetOut`. A dashboard that disagreed with its module would be a data-integrity bug, so the equality is asserted rather than assumed. Tests: `test_month_figures_equal_the_finance_module`, `test_task_counts_and_the_today_strip_match_the_tasks_module`. | `app/services/dashboard.py` |
| 4 | Amounts keep the money rule: `NUMERIC` in the database, `Decimal` in Python, decimal strings on the wire through the shared `Money` schema. The dashboard adds no arithmetic of its own. | `app/schemas/dashboard.py` |
| 5 | Only non-archived entries are summarised, newest by `entry_date` then id, and the excerpt is the diary list's own plain-text excerpt — including image captions, which the diary list already shows. No document body, no tags beyond the summary's own list. Test: `test_entries_are_the_three_most_recent_with_their_excerpts`. | `_recent_entries`, `DiaryEntry.is_archived` |
| 6 | Bills are unpaid only and inside a 45-day window, capped at five; budgets are capped at three, ordered by how much of the limit is used. Both caps are applied in SQL or on the already-scoped list, never as a client-side filter. Tests: `test_budgets_and_bills_are_short_unpaid_lists`, `test_a_paid_bill_leaves_the_front_page`. | `upcoming_bills`, `pressed[:TOP_BUDGETS]` |
| 7 | The response is `Cache-Control: no-store` because it lives under `/api/`, set by the existing response middleware, so a shared browser or a back button cannot serve one account's figures to another. | `app/main.py` (middleware) |
| 8 | Read-only: GET only, no CSRF token required, and the route writes no audit row — the same posture as every other GET in the app. | `app/api/v1/dashboard.py` |
| 9 | The timezone string returned is the account's own setting, already exposed by `GET /me`; `local_hour` is derived with `zoneinfo` and the same fallback as the tasks module. No offset or IP geolocation is involved. | `dashboard.build` |
| 10 | A first-run notebook gets zeros and empty lists from the same code path as a full one — no seeded or demo rows. Test: `test_a_new_notebook_gets_a_useful_first_page`. | `app/services/dashboard.py` |

## Authorization matrix

| Endpoint | Anonymous | Owner | Other tenant | Admin |
| --- | --- | --- | --- | --- |
| `GET /dashboard` | 401 | 200 (own notebook) | n/a — no ids accepted; a second notebook sees only its own zeros | 200 (own data only) |

There is no admin variant of this endpoint, and the admin role reads no other
notebook's front page.

## Attack checklist, executed

- **IDOR**: the route has no path or query parameters, so there is nothing to
  swap. Confirmed by the two-tenant test, which signs in a second account and
  asserts its dashboard is empty while the first still reads its own rows.
- **Data widening**: the payload adds no field the modules do not already
  return, and carries only what the page draws — the month name, available
  credit and the open-task count stay on the modules' own responses rather than
  being repeated here.
- **Cross-tenant aggregation**: budgets and bills are keyed by `user_id` in the
  database, so a shared category or account cannot leak an amount into another
  notebook's totals.
- **Caching**: `no-store` under `/api/`; the media route's immutable caching does
  not apply to JSON.
- **XSS**: every value is rendered as text by React; entry titles and excerpts
  are plain text built server-side from the sanitised document, not HTML.
- **Timing side channels**: counts and money are aggregate rows; no per-row
  existence check answers 404 vs 403 here, because no foreign id is accepted.
- **Rate limiting**: one GET per front-page load, no writes; inherits the
  existing limits and adds no new high-volume surface.

## Isolation suite result

`tests/test_dashboard.py` — 8 tests; 115 total passing after this phase (the
eighth of the 115 is the no-op-patch audit case added to `tests/test_tasks.py`
while reviewing phase 6). The
suite asserts the two properties that matter more than the shape: figures equal
the finance module, and counts equal the tasks module, both for the same clock
instant and month, so the front page cannot drift from the page it summarises.
The two-tenant case covers the isolation gate; no new table needed a case.

## Dependency and secret scan

No new dependencies. `ruff check app tests` and `mypy app` are clean (42 source
files). No secrets in the diff; the front page logs nothing and never returns
another account's rows.

## Findings

None in this phase. One phase-6 finding was fixed while reviewing the tasks code
before starting here: the task editor's time fields followed the browser's
timezone while claiming the account's (see `docs/review-phase-6.md`).

## Accepted limits for this phase

- The front page is read on mount. Returning to Today refetches; a page left
  open does not update itself.
- Recent entries are three, budgets three, bills five, today's tasks five. A busier
  notebook reaches the module for the rest.
- The recent-entry excerpt is the diary list's excerpt, captions included.
- No greeting text is generated server-side; the API returns `local_hour` and
  the interface greets, so the copy stays in one place.
