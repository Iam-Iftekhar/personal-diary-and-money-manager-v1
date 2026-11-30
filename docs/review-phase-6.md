# Fresh-eyes review — phase 6, tasks

A read of the phase 6 code after living with it for a phase, looking for the
things a passing test suite does not catch: wrong assumptions at the edges,
places where two modules disagree, and audit or error paths that say something
untrue. Nothing here is a security hole; the tenant gate was re-read and holds.

**Result: one low-severity correctness bug, fixed. Three smaller observations,
one fixed, two left as noted work.**

## 1. Task times followed the browser's zone while claiming the account's — fixed

`toLocalInput` and `toInstant` in `frontend/src/lib/tasks.ts` used
`getFullYear()`/`getHours()` and `new Date(value)`, which read the *browser's*
timezone. The edit sheet is labelled "Times are read in {account timezone}", and
every row beside it renders its due time with `Intl.DateTimeFormat(timeZone:
timezone)`. On a laptop set to another zone — travelling, or a shared machine —
opening a task showed a different wall clock from the list, and saving it moved
the due instant by the difference. On this machine browser and account agree, so
no test or manual pass could have caught it.

Both functions now take the zone and convert explicitly: the wall clock comes
from `formatToParts` with `hourCycle: 'h23'`, and the reverse conversion solves
for the instant in two passes so a DST edge cannot land an hour off. The edit
sheet and the tasks quick-add form pass `timezone` from the session. This is the
only behavioural change to phase 6 code.

## 2. `q` is interpolated into `ILIKE '%…%'` unescaped — noted, not fixed

`load_tasks` builds `title ILIKE '%' || :q || '%'` (and notes likewise), so a
search for `50%` matches any title containing `50`, and `_` matches any single
character. It is not a leak — the owner filter is always applied — but it is a
filter that quietly does something other than what it says. The finance ledger
has the same habit, so fixing one module would leave the app inconsistent.
Suggested fix, when the two are next touched together: escape `\`, `%` and `_` in
one shared helper and pass `escape='\\'`.

## 3. The list ceiling is silent — noted, not fixed

`limit` is bounded at 500 with a default of 200 and there is no cursor, so a
notebook with more than 200 tasks in a view gets a prefix with no indication that
it was cut. The diary solved this with a cursor; tasks did not, on the assumption
that "all tasks" stays small for one person. That assumption is fine until it is
not, and the failure is invisible rather than loud. Suggested fix if it ever
matters: the diary's `(sort_key, id)` cursor, or a `total` alongside the rows so
the interface can say "showing 200 of 340".

## 4. A no-op PATCH still writes an audit row — fixed

`update_task` records `tasks.task.updated` unconditionally, so `PATCH {}` — or a
patch whose fields all equal the current values — leaves an audit row claiming an
update that changed nothing. The diary service compares before auditing; tasks
now does too, by collecting the fields that actually differ and skipping both the
flush and the audit record when the set is empty. The response is unchanged.

## What holds up

- Composite tenant foreign keys (`tasks (category_id, user_id)` →
  `task_categories (id, user_id)`) make a cross-notebook category impossible in
  raw SQL, not just in the router.
- `overdue` is computed from the clock instead of stored, so no scheduler can
  leave it stale.
- `completed_at` is stamped in the same write as `status`, and cleared on
  reopen, so the pair cannot disagree.
- View windows are half-open `[start, end)` in the account's zone, with the
  week start converted from the account column and DST handled by `zoneinfo`
  rather than by a fixed offset.
- Dismissing a reminder clears `remind_at` on the server rather than hiding it
  in the client, so it cannot reappear on the next device.
- Audit metadata carries ids, priority and status only — never a title or a
  note.
