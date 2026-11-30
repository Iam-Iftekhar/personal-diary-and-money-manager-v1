# Phase 8 security review — the operator panel

Scope: `GET /admin/stats`, `/admin/users`, `/admin/users/{id}`, `/admin/audit`,
`/admin/health`, the four guarded mutations (status, role, session revoke, MFA
reset), and the `create-admin` / `reset-mfa` CLI. Phase gate §11.1 asks for a
threat-model delta, the controls, an attack checklist and the accepted limits.

## Threat-model delta

Phase 8 adds the first code path that acts on **another person's account**. Until
now every route was scoped to the caller's own `user_id`; the panel deliberately
crosses that boundary for metadata. So the phase adds two questions that did not
exist before:

1. *Who is an operator?* — a role plus a factor that was actually presented on
   this session, never a role alone.
2. *What does crossing the boundary expose?* — counts and account state only.
   No diary text, no amounts, no notes, no media bytes.

It also adds a second way to remove an account's protection (an MFA reset) and a
way to end someone's access immediately (suspension, session revoke).

## Controls

| # | Control | Where |
| --- | --- | --- |
| 1 | Admin routes require `role='admin'` **and** `sessions.second_factor_at` set | `deps.require_admin` |
| 2 | Mutations additionally require a step-up within `STEP_UP_WINDOW_SECONDS` (300 s) | `deps.require_admin_step_up` → `FreshAuth` |
| 3 | Every mutation is CSRF-checked and Origin-checked like any other write | `deps.verify_csrf` per route |
| 4 | A non-admin gets 403 `admin_required` before any freshness question | guard order |
| 5 | An admin without a presented factor gets 403 `mfa_required`, not a step-up prompt | guard order |
| 6 | Granting `admin` to an account with `mfa_state='disabled'` is refused (`409 mfa_required_for_role`), matching the DB check constraint | `change_role` |
| 7 | An admin cannot change their own role or status | `ensure_not_self` |
| 8 | The last active administrator cannot be removed | `ensure_not_last_active_admin` |
| 9 | Resetting an administrator's factor lands in `pending`, never `disabled` | `reset_mfa` |
| 10 | Suspension, revocation and MFA reset end the target's live sessions in the same transaction | `change_status`, `revoke_sessions`, `reset_mfa` |
| 11 | Every mutation and both CLI commands write an audit row; CLI rows carry `actor_role='cli'` and no actor id | `services.audit` |
| 12 | No admin response model has a field for content; a test fails if one is added | `tests/test_admin.py::test_no_admin_schema_has_a_content_field` |
| 13 | Search text is escaped before `ILIKE`, so `%` or `_` cannot widen a query | `services.admin._escape_like` |
| 14 | Cursors are validated offsets; a malformed one is `422 invalid_cursor`, not a 500 or a full scan | `api/v1/admin._offset` |
| 15 | The password never reaches stdout, logs or audit metadata | `app/cli.py` (getpass) |

## Attack checklist

| Attempt | Result |
| --- | --- |
| Ordinary user calls any `/admin/*` route | 403 `admin_required` (every route tested) |
| Admin promoted in the database, session never presented a factor | 403 `mfa_required` |
| Admin session with `reauthenticated_at` six minutes old | 401 `reauth_required`, nothing written |
| Re-auth with password but a replayed TOTP step | 401 `invalid_credentials` (existing replay guard) |
| Admin demotes or suspends themselves | 409 `self_role_change` / `self_suspend` |
| Promote an account with no factor | 409 `mfa_required_for_role` |
| Reset an admin's factor hoping to leave them unprotected | lands in `pending`; panel stays shut until re-enrolment |
| Suspend a user and keep using their cookie | 401 on the next request; sessions revoked in the same transaction |
| Read a diary title or amount through the panel | field is absent from every schema; response text asserted free of the entry's title and body |
| Search `%` to list every account | escaped; returns no rows |
| `cursor=abc` | 422 `invalid_cursor` |
| Reuse a session after the operator signs out everywhere | 401 |
| Force the last-admin removal | refused (see limit below) |
| Non-admin opens `/admin` in the browser | client redirect to settings; server still refuses every call |

## Accepted limits, stated plainly

1. **The last-admin guard is currently reachable only through self-targeting.**
   The actor is always an active admin, so any other target implies at least two
   active admins. The guard stays as the invariant it must be — a future route
   that lets one admin act while another demotes them would need it — and is
   tested directly against the service function.
2. **An operator with shell access is equivalent to an administrator** and more:
   `create-admin` can mint an admin, `reset-mfa` can clear any factor. That is
   the deliberate root of trust for a single-operator install, and both commands
   are audited. It is not a defence against someone who already owns the machine.
3. **Audit metadata is free-form JSON** written by our own code; nothing in it is
   secret, but it is not schema-validated beyond the models that write it.
4. **The backup panel is honestly empty.** Until the backup scripts write a restore-point
   manifest (path configured by `BACKUP_MANIFEST_PATH`), `GET /admin/health`
   returns `backup.recorded_at: null` and the note "No backup recorded yet." A
   configured but unreadable or timestamp-less marker is reported as such rather
   than shown as a date; a test covers both.
5. **Suspension is checked on every request, but a request already in flight
   completes.** Termination is at the transaction boundary, like any revocation.
6. **The panel is not paginated by keyset.** Offsets are stable enough for an
   admin list ordered by creation or email; a large user table would want a
   keyset cursor, as the diary has.
7. **Admin actions are not rate-limited** beyond the step-up window. The step-up
   endpoint itself is rate-limited with the same per-account limiter as sign-in.

## Checks run

- `pytest -q` — 138 passed, including 23 new admin/CLI tests: guard matrix,
  step-up expiry, self-change refusals, last-admin guard, role-needs-factor,
  session revoke and MFA reset semantics, listing/search/filter/pagination,
  cursor validation, audit contents, health backup states, the no-content
  schema assertion, and the CLI paths.
- `ruff check app tests`, `mypy app` (46 files) — clean.
- `npm run build` — typecheck and production build pass (chunk-size warning
  pre-existing).
- The panel was exercised in the browser against the running API: overview,
  people list, one account's detail, suspend → reactivate of a second account,
  and the audit page showing both actions; the dashboard was confirmed to refetch
  when the tab regains focus.

## Update after Phase 9

The backup panel now reads `backend/var/backups/restore-point.json` and the
sibling `restore-drill.json` written by `scripts/restore-drill.sh`; it shows the
backup time, dump name and size, and the drill's time and result, never row
counts or totals. See `docs/security-review-phase-9.md`.
