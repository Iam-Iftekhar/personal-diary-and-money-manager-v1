# Ifty — Personal Life Notebook

A personal notebook for diary entries, money and tasks. The repository currently
holds **Phases 1–9**: the database, the design system and shell, the identity
layer (accounts, sessions, MFA), the diary, money, tasks, the front page that
summarises them, the operator panel, and backup, restore and personal export.

Delivered so far:

| Phase | What is in the repository |
| --- | --- |
| 1 — Foundation, schema, integrity | 23-table baseline migration, async session, health endpoints, constraint and FK introspection tests |
| 2 — Design system and shell | Tokens, Tailwind theme, primitives, icon rail and mobile bar, light and dark, self-hosted fonts |
| 3 — Auth, MFA, accounts | Register / sign in / sign out, sessions, CSRF, rate limits, password change and reset, TOTP enrolment with QR, recovery codes, profile, preferences, account deletion, starter data |
| 4 — Diary | Tiptap block editor, `imageBlock` with caption/description/width/align/drag reorder, autosave, version history, IndexedDB recovery, list/search/calendar/tags/pin/archive, reading view, image pipeline |
| 5 — Money | Accounts incl. cards, categories, ledger, transfers, budgets with thresholds, bills with one-step payment, recurring rules with idempotent catch-up, overview, analytics, CSV export |
| 6 — Tasks | CRUD, priorities, due dates, categories, today/week/all/overdue/completed views, in-app reminders, fast add |
| 7 — Dashboard | One aggregate `GET /dashboard`, editorial front page: greeting, quick compose, today's tasks, month money, top budgets, upcoming bills, empty states and skeletons |
| 8 — Admin | Operator panel behind role + presented factor + five-minute step-up: stats, account search/filter, metadata and activity counts, suspend/role/session/MFA actions, audit viewer, health panel, `create-admin` and `reset-mfa` CLI |
| 9 — Backup, recovery, export | `backup.sh` restore points (dump + media + checksummed manifest, 7/4/12 retention, optional `age`), `restore.sh` runbook, `restore-drill.sh` with row-count/total/media verification, personal export zip with a signed one-hour single-use link, backup and drill status in the health panel |

Architecture, schema, security model and the phase plan live in the artifact
*Ifty — Personal Life Notebook: Architecture & Delivery Plan*.

## Requirements

- Python 3.13+ (developed and tested on 3.15.2)
- Node 20+ for the frontend (developed on Node 22)
- PostgreSQL 17 — `podman` is used locally here; Docker works via `compose.yaml`

## Local quickstart (podman)

```bash
# 1. Database
podman volume create ifty_pgdata
podman run -d --name ifty-pg \
  -e POSTGRES_USER=ifty -e POSTGRES_PASSWORD=ifty_dev_password -e POSTGRES_DB=ifty \
  -p 127.0.0.1:5433:5432 -v ifty_pgdata:/var/lib/postgresql/data \
  docker.io/library/postgres:17-alpine

# 2. Environment
cp .env.example .env            # then set a real SECRET_KEY
python3 -c "import secrets; print(secrets.token_urlsafe(48))"

# 3. Python environment
python3 -m venv backend/.venv
backend/.venv/bin/pip install -e "backend[dev]"

# 4. Schema
cd backend && .venv/bin/alembic upgrade head

# 5. Frontend
cd ../frontend && npm install
```

Create the test databases once (the suite also creates them if missing):

```bash
podman exec ifty-pg createdb -U ifty ifty_test
podman exec ifty-pg createdb -U ifty ifty_migration_test
```

## Running it

Two processes, from the repository root:

```bash
# API on 127.0.0.1:8000
cd backend && .venv/bin/uvicorn app.main:app --port 8000

# Interface on 127.0.0.1:5173, proxying /api to the API
cd frontend && npm run dev
```

The Vite dev server proxies `/api` to port 8000, so the session cookie is
first-party and no CORS surface is opened. Open <http://127.0.0.1:5173>.

The API also starts the recurring scheduler in its own process: it ticks every
`RECURRING_TICK_SECONDS` (300 by default) and is off when `APP_ENV=test`. Set the
variable to `0` to run without it.

## Commands

Backend, from `backend/`:

| Task | Command |
| --- | --- |
| Apply migrations | `.venv/bin/alembic upgrade head` |
| Roll the baseline back | `.venv/bin/alembic downgrade base` |
| Start the API | `.venv/bin/uvicorn app.main:app --reload --port 8000` |
| Tests | `.venv/bin/pytest` |
| Lint | `.venv/bin/ruff check .` |
| Types | `.venv/bin/mypy` |

Frontend, from `frontend/`:

| Task | Command |
| --- | --- |
| Dev server | `npm run dev` |
| Typecheck + production build | `npm run build` |
| Contrast audit of the tokens | `npm run contrast` |

Backup and restore, from the repository root (see
[`docs/runbook/restore.md`](docs/runbook/restore.md)):

| Task | Command |
| --- | --- |
| Write a restore point | `./scripts/backup.sh` |
| Prove it restores, and write the drill report | `./scripts/restore-drill.sh` |
| Restore into a scratch database | `./scripts/restore.sh backend/var/backups/restore-point.json ifty_restored` |
| Install the daily systemd user timer | `./scripts/install-backup-schedule.sh` |

The scripts write `backend/var/backups/` by default (`BACKUP_DIR`), use the host's
`pg_dump` when it exists and otherwise `podman exec ifty-pg`, and keep 7 daily,
4 weekly and 12 monthly restore points. Each backup has its own
`restore-point-<stamp>.json` (copied with the weekly and monthly archives), with
finance totals as exact decimal strings; `restore-point.json` is the newest and
what the panel reads. `BACKUP_AGE_RECIPIENT` turns on `age`
encryption for the dump and the media archive; `AGE_IDENTITY` is the key the
restore scripts need. `MIN_FREE_MB` (default 256) is the pre-flight disk check.
`install-backup-schedule.sh` installs a systemd user timer that runs the backup
and then the drill daily at 02:15 and enables lingering so it runs after logout;
the panel marks a drill older than the newest backup as stale. `backup.sh` and
`restore-drill.sh` share a `flock`, so a scheduled run cannot race a manual one.
The script paths are exercised by `pytest` (`tests/test_backup_scripts.py`)
against scratch databases.

## Identity endpoints

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/v1/auth/csrf` | Issues the CSRF cookie; call before the first mutation |
| POST | `/api/v1/auth/register` | Seeds two accounts and nine categories |
| POST | `/api/v1/auth/login` | Password step; answers `{mfa_required: true, challenge}` when a factor is enrolled |
| POST | `/api/v1/auth/mfa/verify` | Exchanges the challenge for a session |
| POST | `/api/v1/auth/logout` | Revokes the current session |
| POST | `/api/v1/auth/reauth` | Step-up, valid for five minutes |
| POST | `/api/v1/auth/password` | Change password; signs out other sessions |
| POST | `/api/v1/auth/password/forgot` | Always 204; writes the link to the API log |
| POST | `/api/v1/auth/password/reset` | Single-use, one-hour token |
| GET | `/api/v1/auth/sessions` | Live sessions for the caller |
| DELETE | `/api/v1/auth/sessions/{id}` | Revoke one; foreign ids answer 404 |
| POST | `/api/v1/auth/sessions/revoke-others` | Keep only this session |
| GET/PATCH | `/api/v1/me` | Profile: name, timezone, week start |
| POST | `/api/v1/me/mfa/enrol` | Secret, `otpauth://` URI and a QR as a data URI |
| DELETE | `/api/v1/me/mfa/enrolment` | Abandon a half-finished enrolment |
| POST | `/api/v1/me/mfa/confirm` | Enables the factor; returns ten recovery codes once |
| POST | `/api/v1/me/mfa/disable` | Refused for administrators |
| POST | `/api/v1/me/mfa/recovery-codes` | Replace all codes |
| DELETE | `/api/v1/me` | Deletes the account and everything cascading from it |

## Diary endpoints

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/v1/diary/entries` | `q`, `from`, `to`, `tag`, `pinned`, `archived`, `status`, `cursor` |
| POST | `/api/v1/diary/entries` | Sanitises the block document and rebuilds image links |
| GET | `/api/v1/diary/entries/{id}` | Full document with tags |
| PATCH | `/api/v1/diary/entries/{id}` | Title, date, document, flags, tags; document saves need the current `version` |
| DELETE | `/api/v1/diary/entries/{id}` | Cascades tags, versions and image links |
| GET | `/api/v1/diary/entries/{id}/versions` | Replaced drafts, at most one per five minutes |
| GET | `/api/v1/diary/entries/{id}/versions/{version}` | One stored draft |
| POST | `/api/v1/diary/entries/{id}/versions/{version}/restore` | Restores and bumps the version |
| GET | `/api/v1/diary/calendar?month=YYYY-MM` | Entry counts per day, archived excluded |
| GET/POST | `/api/v1/diary/tags` | Lists with counts; creates |
| PATCH/DELETE | `/api/v1/diary/tags/{id}` | Rename/recolour; delete detaches only |
| POST | `/api/v1/media/images` | Multipart, at most eight files of 10 MB |
| GET | `/api/v1/media/{id}` | Bytes with `ETag`, `private, max-age=31536000, immutable` |
| DELETE | `/api/v1/media/{id}` | Refused while an entry still references the image |

Every state-changing request needs the CSRF cookie echoed in `X-CSRF-Token`;
requests carrying a foreign `Origin` are refused.

## Task endpoints

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/v1/tasks` | `view=today\|week\|all\|overdue\|completed`, `priority`, `category`, `q` |
| POST | `/api/v1/tasks` | Fast add; title trimmed; due instants must carry a zone |
| PATCH | `/api/v1/tasks/{id}` | Status toggle stamps `completed_at`; clearing status clears it |
| DELETE | `/api/v1/tasks/{id}` | |
| GET | `/api/v1/tasks/summary` | Counts match the views above, tenant-scoped |
| GET | `/api/v1/tasks/reminders` | Pending tasks with a past `remind_at` |
| GET/POST | `/api/v1/tasks/categories` | Seeded with "Personal" on registration |
| PATCH/DELETE | `/api/v1/tasks/categories/{id}` | Delete refused (409) while a task uses it |

## Finance endpoints

| Method | Path | Notes |
| --- | --- | --- |
| GET/POST | `/api/v1/finance/accounts` | Balances are derived; cards take an opening debt and a credit limit |
| PATCH/DELETE | `/api/v1/finance/accounts/{id}` | Archive or rename; delete answers 409 once the ledger references it |
| GET/POST | `/api/v1/finance/categories` | `kind` is `income` or `expense` and cannot be changed |
| PATCH/DELETE | `/api/v1/finance/categories/{id}` | Archive, rename, recolour |
| GET | `/api/v1/finance/transactions` | `kind`, `category`, `account`, `from`, `to`, `q`, `cursor` |
| POST/DELETE | `/api/v1/finance/transactions[/{id}]` | Currency comes from the account; kind must match the category |
| GET | `/api/v1/finance/transactions/export.csv` | Same filters, own rows only, 20 000 rows, `no-store` |
| GET/POST | `/api/v1/finance/transfers` | Two accounts of one currency; never income or expense |
| DELETE | `/api/v1/finance/transfers/{id}` | Balances follow immediately |
| GET | `/api/v1/finance/budgets?month=YYYY-MM` | `state` is `under`, `near` or `over` |
| POST/DELETE | `/api/v1/finance/budgets[/{id}]` | One per month per category, or one overall |
| GET/POST | `/api/v1/finance/bills` | `upcoming_days`, `include_paid` |
| POST | `/api/v1/finance/bills/{id}/pay` | Writes the expense and marks the bill paid together |
| GET/POST | `/api/v1/finance/recurring` | Rules with next due date, last error and late count |
| PATCH/DELETE | `/api/v1/finance/recurring/{id}` | Pause or resume; delete archives a rule that already generated |
| GET | `/api/v1/finance/overview?month=YYYY-MM` | Month figures, previous month, balance, credit, budgets |
| GET | `/api/v1/analytics/monthly?year=` | Twelve months of income, expense and savings |
| GET | `/api/v1/analytics/categories?from=&to=` | Totals and share per category |
| GET | `/api/v1/analytics/trend?months=` | The last N months |
| GET | `/api/v1/analytics/savings?months=` | Monthly and cumulative savings |

## Operator panel

The panel exists for one operator on one machine. It is reachable only with
`role='admin'` **and** a second factor presented on the current session, and every
change additionally needs a re-authentication within five minutes (`401
reauth_required` otherwise, which the interface answers with a step-up sheet).

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/v1/admin/stats` | Accounts, active/suspended, admins, factors, sessions, failed sign-ins |
| GET | `/api/v1/admin/users` | `q`, `status`, `role`, `sort`, `cursor`, `limit` (max 100); counts only |
| GET | `/api/v1/admin/users/{id}` | Metadata plus activity **counts** — no titles, amounts or notes |
| PATCH | `/api/v1/admin/users/{id}/status` | Suspend or reactivate; suspension revokes sessions. Step-up required |
| PATCH | `/api/v1/admin/users/{id}/role` | Promote or demote; promotion needs an enrolled factor. Step-up required |
| POST | `/api/v1/admin/users/{id}/sessions/revoke` | Sign the account out everywhere. Step-up required |
| POST | `/api/v1/admin/users/{id}/mfa/reset` | Clear the factor; an admin lands in `pending`. Step-up required |
| GET | `/api/v1/admin/audit` | `action` (prefix), `target_type`, cursor |
| GET | `/api/v1/admin/health` | Database, version, sessions, audit rows, last backup marker |

Two commands create the first operator and recover a lost device:

```bash
cd backend
.venv/bin/python -m app.cli create-admin --email you@example.com   # prints the otpauth URI once
.venv/bin/python -m app.cli reset-mfa --email you@example.com      # clears the factor, signs the account out
```

`create-admin` refuses an existing address unless `--promote` is passed, sets the
account to `mfa_state='pending'` with a fresh TOTP secret, and leaves the panel
shut until the code is confirmed. The password is read with `getpass` and never
printed. The account stays an administrator until another administrator demotes
it; the CLI cannot demote.

The health panel reads `BACKUP_MANIFEST_PATH` (default
`backend/var/backups/restore-point.json`). It shows the last backup's timestamp,
dump name and size from `restore-point.json`, and the time, result and sentence
from the sibling `restore-drill.json` that `restore-drill.sh` writes. Row counts,
totals and checksums stay in the files. With no manifest the panel says **"No
backup recorded yet."**; with no drill report it says **"No restore drill recorded
yet."** — it never invents either.

## Export

A person can download a portable copy of their own data.

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/api/v1/me/export` | Builds the zip inline; one per 24 h per account (`429 export_limit_reached`); needs a fresh step-up (`401 reauth_required`) |
| GET | `/api/v1/me/export/{id}` | Own job only; `download_url` is present only while the one-hour link is open |
| GET | `/api/v1/me/export/{id}/download?token=…` | Session **and** HMAC token; single use, then `410 export_expired`; a bad token is `403` |
| DELETE | `/api/v1/me/export/{id}` | Deletes the archive and expires the job |

The archive contains `profile.json`, `entries/*.json` (with the block document
and tags), `media/` plus `media/manifest.json`, `finance/accounts.json`,
`categories.json`, `transactions.csv`, `transfers.csv`, `budgets.json`,
`bills.json`, `recurring.json`, `tasks.json`, `manifest.json` with schema version
and counts, and a `README.txt` that explains the layout. Money is written as
decimal strings, never floats. Archives are written under `EXPORT_ROOT` (default
`backend/var/exports`, outside `MEDIA_ROOT`), purged after
`EXPORT_RETENTION_HOURS` (24) or on account deletion, and importing an archive is
not supported in this version.

## The front page

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/v1/dashboard` | The whole front page in one response: `local_date`/`local_hour`/`timezone`, today's tasks and counts, three recent entries, the month's figures, three budgets, five unpaid bills inside 45 days |

Nothing on the front page is computed a second time: the money figures are
`finance.overview`'s rows for the first day of the local month, the counts are
the tasks module's summary, and the bills and budgets are the rows the finance
screens return. `tests/test_dashboard.py` asserts that equality rather than
trusting it, because a front page that disagreed with its module would be worse
than no front page.

**Password reset has no mail transport yet.** `POST /auth/password/forgot`
writes the link to the API log (`logging` name `ifty.auth`) so a single-operator
install can complete the flow. Mail delivery is not implemented; a real install
would wire a transport and stop logging the link.

## The diary document

The editor's ProseMirror schema is the storage format: a versioned `doc` with
paragraphs, headings 1–3, lists, quotes, code blocks, rules, marks and an
`imageBlock` atom carrying `assetId`, `widthPct`, `align`, `caption` and
`description`. The API mirrors that whitelist in `app/services/diary.py` —
unknown nodes, unsafe links and unowned asset ids are dropped before the
document reaches PostgreSQL. Every save also rewrites `diary_entry_media` from
the document's image nodes, so image ownership is a database fact.

Autosave waits 1.5 seconds, saves on blur and on leaving the page, and keeps an
IndexedDB snapshot per entry. A version row is written only when the document
actually changes, at most once every five minutes, and never for an empty
draft, so the history holds drafts rather than keystrokes. A restore always
keeps the draft it replaces. The last twenty rows are kept, and the History
sheet shows each one by its age rather than by its version number.

## How money is kept

Amounts are `NUMERIC(14,2)` in PostgreSQL, `Decimal` in Python and a decimal
**string** on the wire; the browser turns that string into integer minor units at
the edge. No amount is ever a JavaScript float, so `0.1 + 0.2` is not a question
this code has to answer.

No balance is stored. An account's balance is its opening figure plus its
incoming transactions, transfers in, minus its outgoing transactions and
transfers out — computed in SQL on every read, with a card's debt carried as a
negative opening balance. A transfer is a row of its own with two ends, which is
why moving money between accounts cannot appear as income or spending.

A transaction's currency is copied from its account, and the database enforces
it with a composite foreign key that includes the currency, so a cross-currency
row cannot exist. Recurring rules are the one place where money is written by
the system: a tick claims a scheduled date by inserting its occurrence row and
only then writes the transaction, so two ticks — or one tick and a crash —
produce at most one transaction per date. Dates are computed forwards from the
first one and clamp to the month, so 31 January monthly is 28/29 February and
then 31 March.

## Layout

```
backend/app/core/       configuration and cryptography (Argon2id, HKDF + AES-GCM, TOTP)
backend/app/api/        dependencies (session, CSRF, admin, step-up) and v1 routers
backend/app/models/     ORM mappings for the identity tables
backend/app/services/   audit trail, failure limiter, starter data, money arithmetic,
                        derived figures, recurrence
backend/app/workers/    the in-process recurring scheduler
backend/alembic/        baseline migration: 23 tables
backend/tests/          health, constraints, migration cycle, auth, MFA, account, money
frontend/src/app/       router, session provider, shell
frontend/src/design/    primitives (button, fields, overlay, toast, …)
frontend/src/features/  auth screens, settings, landing page, dashboard (front page)
frontend/src/features/diary/    index, writer, reading view, tags, document renderer
frontend/src/features/finance/  overview, ledger, plan, accounts, analytics
frontend/src/features/admin/    operator overview, people list, account detail, audit
frontend/src/api/       typed fetch client and endpoint wrappers
frontend/src/lib/       money (minor units), drafts, class names
```

The baseline migration is hand-written DDL on purpose: composite tenant foreign
keys, `NULLS NOT DISTINCT` uniqueness, partial indexes, the generated `tsv`
column and `updated_at` triggers are stated exactly as PostgreSQL runs them.

## Known limits at this point

- The failure limiter is in-process, so it covers the single-worker deployment
  used here and would need a shared store behind multiple workers.
- Session times in the settings list are rendered in the browser's locale, not
  in the account's timezone.
- Postgres is the only supported target; the settings reject non-Postgres URLs.
- `compose.yaml` has not been exercised on this machine (Docker is not
  installed); the podman path above is the tested one.
- Uploaded images live under `MEDIA_ROOT` (default `backend/var/media`) on the
  local filesystem and are served through the API. Removing an image from every
  entry leaves the asset stored until it is deleted explicitly; automatic
  orphan collection is still future work.
- The writer's route adds Tiptap to the bundle (about 826 kB minified); it is
  not code-split yet. Performance work is Phase 10.
- Autosave surfaces a version conflict instead of merging two tabs. IndexedDB
  recovery covers a crash, not a queue of offline writes.
- One currency per notebook (`BDT`). The constraints are currency-aware, but
  there is no conversion and no mixed-currency reporting.
- The recurring scheduler lives in the API process; a multi-worker deployment
  would want a single scheduler even though the occurrence key already prevents
  duplicates.
- Card statements, billing cycles and budget rollover are not modelled. A bill is
  a single occurrence; a repeating bill is a recurring rule.
- CSV export is capped at 20 000 rows and analytics read the ledger per request;
  both are Phase 10 work if they become slow.
- The finance pages are not code-split either; the bundle is about 900 kB
  minified (Phase 10).
- The front page refetches when the tab regains focus (or becomes visible), but a
  tab left visible across midnight keeps yesterday's date and counts until it is
  focused again. There is no polling.
- The operator panel lists accounts by offset, not a keyset cursor; fine for a
  personal install, worth changing for a large user table.
- The last-active-administrator guard cannot currently be reached through the
  routes, because an admin can never act on themselves and any other target
  implies a second active admin. It is kept and tested as the invariant it
  protects.
- Backup and restore are operator scripts, not a service: the application never
  runs them. `install-backup-schedule.sh` installs a systemd user timer (cron is
  the alternative where systemd is absent), and an offsite copy is still a
  manual step. Encryption is opt-in and requires `age`.
- The restore drill restores into the same Postgres instance, so it proves the
  dump and media are sound but not that the machine would survive.
- Exports are built in the request rather than by a worker; fine at personal
  scale, worth a queue if accounts grow. Import is not implemented.
- Automatic orphan-image collection is still future work; removing an image from
  every entry leaves the asset until it is deleted explicitly, and the export
  includes it while the row exists.
