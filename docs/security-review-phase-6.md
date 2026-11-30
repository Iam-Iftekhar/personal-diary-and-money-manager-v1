# Security review — phase 6, tasks

Phase 6 adds a second tenant-owned resource (tasks, task categories) with
priorities, due instants, reminders and time-bounded views. The security
property is the same as phases 4 and 5: every row carries `user_id`, every
read and write is scoped by the caller, and a foreign id is a 404 rather than a
403. The phase also introduces a computed (never stored) overdue flag and
timezone-local day/week windows, which are correctness properties rather than
security ones but are part of the gate.

**Result: no open high or critical finding.**

## Controls

| # | Control | Where |
| --- | --- | --- |
| 1 | Every task and category is looked up with `user_id` in the same query. A foreign id answers 404; none of the routes take a user id from the body. Test: `test_two_notebooks_are_isolated`. | `app/api/v1/tasks.py` (`_load_category`, `update_task`, `delete_task`) |
| 2 | Cross-tenant category use is refused at the database level: `tasks (category_id, user_id)` → `task_categories (id, user_id)`. A task cannot point at another notebook's category even through raw SQL. Tests: constraint suite; `task_category_not_found` on a foreign id. | migration `0001`, `app/models/tasks.py` |
| 3 | `overdue` is computed from the clock (`due_at < now AND status = 'pending'`), never stored, so no nightly job can leave a stale flag. Tests: `test_views_are_local_days_and_the_summary_matches_them`. | `app/services/tasks.py` (`is_overdue`), `task_out` |
| 4 | `completed_at` is stamped in the same write that changes `status`, and cleared on reopen, so the two can never disagree. Test: `test_completing_stamps_the_time_and_moves_the_task`. | `update_task` |
| 5 | Views are built from `view_conditions`, which always starts with the owner filter and is shared by the list and the summary. A count can never be run unscoped, and the summary cannot drift from its list. (Moved from the router to `app/services/tasks.py` in phase 7 so the front page reuses it.) Tests: summary equality assertions in `test_views_are_local_days_and_the_summary_matches_them`. | `view_conditions`, `summarise` |
| 6 | "Today" and "this week" are computed in the account's timezone from `zoneinfo`, with half-open `[start, end)` windows and offsets derived from the local midnight including DST. `week_starts_on` is converted from the account column (0 = Sunday … 6 = Saturday) before use. Tests: `test_local_day_and_week_windows_across_zones`. | `app/services/tasks.py` |
| 7 | Reminders are `remind_at` values in the past on pending tasks. Dismissing clears the instant on the server rather than hiding a row, and completed tasks never surface. Tests: `test_reminders_surface_past_times_and_dismissing_clears_them`. | `list_reminders`, `update_task` |
| 8 | A new account gets one "Personal" task category through the real seed path, inside the same transaction as the user row. No fabricated tasks. Test: `test_fast_add_records_a_pending_task_and_seeds_a_category`. | `app/services/seed.py` |
| 9 | Inputs are validated by Pydantic: title required and trimmed, priority and status enumerated, due/remind instants must be timezone-aware (naive values rejected), category ownership checked. Tests: `test_fast_add_records_a_pending_task_and_seeds_a_category`. | `app/schemas/tasks.py` |
| 10 | Filters (`priority`, `category`, `q`) are applied server-side and combined with the view conditions; text search uses `ILIKE` on title and notes. Test: `test_filters_narrow_by_priority_category_and_text`. | `load_tasks` |
| 11 | Task mutations are audited by action, target id and priority/status metadata — never notes or title text. | `create_task`, `update_task`, `delete_task`, `create_category`, ... |
| 12 | Deletion of a category that still has tasks answers 409 `task_category_in_use`; the foreign key is `ON DELETE RESTRICT`. Test: `test_categories_are_editable_and_protected_while_used`. | `delete_category` |
| 13 | Ordering and pagination are bounded (`limit` ≤ 500, default 200). | `list_tasks` |

## Authorization matrix

| Endpoint | Anonymous | Owner | Other tenant | Admin |
| --- | --- | --- | --- | --- |
| `GET /tasks` (views) | 401 | 200 | 404 on foreign id; list scoped | 200 (own data only) |
| `POST /tasks` | 401 | 201 | 404 on foreign category | 201 |
| `PATCH /tasks/{id}` | 401 | 200 | 404 | 200 (own) |
| `DELETE /tasks/{id}` | 401 | 204 | 404 | 204 (own) |
| `GET /tasks/summary` | 401 | 200 | own zeros | 200 (own) |
| `GET /tasks/reminders` | 401 | 200 | 200 (empty) | 200 (own) |
| `GET/POST /tasks/categories` | 401 | 200/201 | 200 (own set) | 200/201 |
| `PATCH/DELETE /tasks/categories/{id}` | 401 | 200/204 | 404 | 200/204 (own) |

No admin endpoint exposes task titles or notes; admin sees only its own notebook's
tasks through the ordinary user routes.

## Attack checklist, executed

- **IDOR by id substitution**: foreign task and category ids on GET/PATCH/DELETE
  answer 404. Covered by `test_two_notebooks_are_isolated`.
- **Mass assignment**: `status`, `user_id` and `completed_at` are not accepted
  on create (`extra='forbid'`); setting `status` on create returns 422.
  Test: `test_fast_add_records_a_pending_task_and_seeds_a_category`.
- **CSRF / Origin**: all mutations require the CSRF token and an origin check,
  identical to phases 3–5. No new surface.
- **XSS**: task titles and notes are rendered as text in React; no
  `dangerouslySetInnerHTML`. No change to the sanitiser surface (no rich text).
- **Rate limiting**: task routes inherit the default per-user write limits; no
  new high-volume endpoint.
- **Timezone handling**: windows are derived from `zoneinfo` with no
  hard-coded offset; unknown zones fall back to UTC rather than raising.
  Test: `test_local_day_and_week_windows_across_zones`.
- **Reminders**: a completed task's `remind_at` is ignored by `/reminders`;
  dismissing clears the value so it cannot resurface.

## Isolation suite result

`tests/test_tasks.py` — 8 tests, 106 total passing after this phase. The
two-tenant matrix covers tasks, categories, reminders and the summary, plus
foreign-id substitution on every verb. The coverage assertion (new table or
route without a case fails the suite) is satisfied: `task_categories` and
`tasks` both have isolation cases.

## Dependency and secret scan

No new dependencies. `ruff check app tests` and `mypy app` are clean (39 source
files). No secrets in the diff; task titles and notes are never logged.

## Findings

None. No high or critical finding. No finding deferred.

## Accepted limits for this phase

- One task list per notebook; no sharing or household spaces.
- Reminders are in-app only (polling strip, 60 s); no email or push.
- Natural-language date parsing in fast add is not implemented (the due field is
  an explicit datetime-local input).
- Recurring tasks are not modelled; a repeating task is a recurring rule in
  finance terms only if it is a bill.
- `week_starts_on` follows the account preference (0 = Sunday … 6 = Saturday);
  the frontend does not yet expose a week-start selector beyond preferences.