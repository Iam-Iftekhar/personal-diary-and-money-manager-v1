# Phase 7 review — the dashboard

A fresh-eyes pass over the Phase 7 code after it was working: cut what the page does
not draw, make the states explicit, and confirm the front page and the modules
cannot disagree about a figure.

## What changed

**The payload now carries only what the page draws.** Four fields were returned and
never rendered, so they are gone from `schemas/dashboard.py`, the service, the
frontend type and the tests:

| Removed | Why it was dead |
| --- | --- |
| `tasks.open` | the strip shows today / overdue / finished, never the open total |
| `money.month` | the page already knows the month from `local_date` |
| `money.currency` | the response already has a top-level `currency` |
| `money.available_credit` | credit belongs to the accounts screen; the front page shows balance only |

Two smaller things fell out of that: `page.currency` replaces `user.currency` (one
source for the symbol), and the budget list is sorted and sliced in one expression
instead of sorting into `pressed` and slicing it again later.

**The page has three states, not a loading flag and scattered guards.** It renders
`page`, or an error with a working **Try again** (an `attempt` counter), or a
skeleton that mirrors the real blocks. Previously a failed request left every block
silently absent behind a masthead, with no way back; and each block needed its own
`page?.x` guard, which hid the day the shape changed. Greeting and date now come
from `local_date` / `local_hour` only — the old local-browser-hour fallback could
disagree with the account's zone inside one masthead.

**Duplication removed.** One `SectionLink` instead of five copies of the same
classes, one `formatDay` call for the masthead, one `billWhen`, one `money` helper.
Copy fix: the bills empty state said "Nothing due in the next six weeks" for a
45-day window it does not compute; it now says "No bill is due soon."

**Kept deliberately.** Recent entries are ordered `entry_date desc, id desc` — not
the diary index's pinned-first order. A page pinned a month ago is not "recently
written"; the service now says so in a comment so the difference reads as a
decision.

## A test that asserted the clock

`test_views_are_local_days_and_the_summary_matches_them` created a task due today
at 23:00 and expected the overdue view to contain only the older task. Run after
23:00 Asia/Dhaka it failed, and would have failed every evening — found because
this review ran at 23:05. The test now freezes the clock the routes read
(`app.api.v1.tasks._now`) at noon, which keeps its literal counts honest at any
hour.

## Findings left open

1. **Budgets are computed twice per front-page load.** `finance.overview()` calls
   `budget_progress()` for its own savings figures, and the dashboard calls it again
   for the budget list. The finance overview *page* has the same duplication client-
   side: it fetches `overview` and `budgets` in parallel. The clean fix is to return
   the month's budgets inside `overview` and drop the second request on both pages —
   a Phase 5 contract change, so it is a follow-up rather than part of this review.
2. **The front page is read once, on mount.** Come back to the tab after midnight and
   the date, greeting and counts are yesterday's until a reload. Nothing is wrong
   with the figures; they are simply not refreshed. A refetch on focus (or when the
   tab becomes visible after a few minutes) is the smallest fix.
3. **The list ceiling is silent** in every module (`limit` capped at 200 with no
   next-cursor in the UI) — pre-existing, not dashboard code.
4. **`q` is interpolated into `ILIKE '%…%'`** in the diary and finance searches
   without escaping `%`/`_` — pre-existing, noted in the Phase 6 review.
5. **One 902 kB chunk.** The dashboard is in the initial payload along with the
   editor; route-level `import()` would cut the first paint.

## Checks run

- `pytest -q` — 115 passed (including the two dashboard consistency tests that
  compare the front page with the modules' own endpoints).
- `ruff check app tests`, `mypy app` — clean, 42 source files.
- `npm run build` — `tsc --noEmit` plus Vite build; only the pre-existing chunk-size
  warning.
- The running front page renders the demo account after the cuts: masthead, today
  strip (1 due today, 2 overdue, 1 finished), three recent entries, the month block,
  budgets and bills empty states; anonymous `GET /api/v1/dashboard` still 401.
