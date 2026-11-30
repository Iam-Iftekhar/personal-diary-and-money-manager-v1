# Security review — Phase 9 (backup, recovery, export)

Scope: `scripts/backup.sh`, `scripts/restore.sh`, `scripts/restore-drill.sh`,
`scripts/lib.sh`, the export service and routes, the Data settings page's export
block, and the operator panel's backup/drill block.

## What the phase adds

- A restore point: `pg_dump -Fc`, a tar of `MEDIA_ROOT`, and a per-backup
  manifest with checksums, row counts, finance totals as exact decimal strings,
  the Alembic revision and the app version. The newest manifest is also copied to
  `restore-point.json` for the panel; weekly and monthly copies carry their own
  manifest so archives stay verifiable.
- A drill that restores the newest dump into a scratch database and compares
  all of the above, failing non-zero on drift.
- A personal data export: a zip built from owner-scoped queries, delivered by a
  signed, one-hour, single-use link, purged on download, deletion or expiry.
- The operator panel showing the last backup time and the last drill result,
  read from files rather than inferred.

## Threats considered

### Another person's data leaking through an export

Every query in `services/export.py` filters on `user_id` from the session; the
archive builder never receives another user's id, category names are resolved
from the caller's own rows, and media files are only read when the asset row is
the caller's and the resolved path stays inside `MEDIA_ROOT`. Reading, deleting
or downloading a job always matches **both** the job id and the session user, so
a foreign id is a `404`, not a `403` that would confirm it exists. Tests:
`test_export_contains_only_the_callers_rows`,
`test_another_persons_export_is_invisible`.

### A leaked download link

The download needs the session cookie *and* an HMAC-SHA256 token bound to the
job id and the expiry, compared in constant time. The link lives one hour
(`EXPORT_LINK_TTL_SECONDS`), not the job's 24-hour retention. The first
successful response deletes the archive and expires the job in a background
task, so a second request is `410` even with the same token. `Cache-Control:
no-store`. Tests: `test_a_wrong_or_missing_token_is_refused`,
`test_export_contains_only_the_callers_rows` (second download),
`test_expired_link_is_not_advertised`.

### Export as a step-up bypass

Creating an export needs a ready session **and** a re-authentication within five
minutes (`ReadyFreshAuth`), the same bar as account deletion; a stale session
gets `401 reauth_required`. Deletion of an export needs the same. The rate limit
is one export per rolling 24 hours per account (`429` with `Retry-After`), so a
stolen session cannot be used to repeatedly exfiltrate. Tests:
`test_export_needs_a_fresh_step_up`, `test_one_export_per_day`.

### Archive left behind

Archives are written under `EXPORT_ROOT` (never inside `MEDIA_ROOT`, so the media
pipeline cannot serve them), in a per-user directory, and the path resolver
refuses anything that escapes that root. `purge_expired` removes archives whose
retention has passed on the next export; a successful download removes its own;
`DELETE /me/export/{id}` removes it; account deletion removes the person's whole
export directory after the rows cascade. Tests:
`test_deleting_an_export_removes_the_archive`,
`test_deleting_the_account_removes_export_archives`.

### Backup files readable by others, or half-written

The dump is written to a hidden `.tmp` name and renamed only after it is non-empty
and hashed; the manifest is written last, so `restore-point.json` never describes
a partial pair. Dump, media archive and manifest are `chmod 600`. The scripts
honour the operator's umask for directories and refuse to start below
`MIN_FREE_MB` free, which is the failure mode that historically produces
truncated dumps.

### Restoring over live data by mistake

`restore.sh` targets a database the operator names, refuses the live database
unless `ALLOW_LIVE_RESTORE=yes`, refuses an existing target without `--replace`,
verifies the sha256 before touching anything, and runs `alembic upgrade head`
after the restore. The drill uses its own scratch database and drops it unless
`KEEP=1`.

### A manifest that lies

The drill does not trust the manifest's word: it re-hashes the dump, restores it,
counts every table and compares finance totals as decimals (never floats). A
missing file is a failed drill with a `failed` report and exit code 2 — the
"backup exists" claim cannot be satisfied by a filename. This is what makes the
operator panel's line meaningful: it shows a drill result, not just a timestamp.

### The operator panel leaking backup contents

`GET /api/v1/admin/health` returns only the marker's timestamp, dump name, size
and a sentence, plus the drill's time, status and note. Row counts, totals and
checksums stay in the files. A test asserts the response contains neither
`row_counts` nor `finance_totals` and that the backup object has exactly the four
expected fields.

## Checks run

- `pytest -q`: 148 passed, including the export scoping, step-up, rate-limit,
  single-use, signature, expiry, deletion and drill-report tests.
- `ruff check app tests`, `mypy app` (50 files), `npm run build`.
- Real run against the development database: `backup.sh` (0.6 s), then
  `restore-drill.sh` (2.1 s, 20 tables, finance totals, 4 media files, passed),
  then the drill again with the dump moved away (exit 2, `status: failed`), then
  `restore.sh` into `ifty_restore_check` with media unpacked (1.3 s, counts and
  totals matched).
- After the decimal-string and per-backup-manifest changes: a new restore point
  written and drilled (manifest totals `"49000.00"`, `"20000.00"`, `"0"`), an
  older retained point (`restore-point-20261130T164559Z.json`) drilled into the
  scratch database (20 tables, totals, 4 media files, passed, its own report),
  and a weekly/monthly copy produced and drilled from
  `weekly/restore-point-20261101T030000Z.json` (passed). The canonical
  `restore-drill.json` still names the newest dump after the older drills.
- Operator wiring checked by calling the admin service with the real settings: it
  reads `backend/var/backups/restore-point.json` and its sibling
  `restore-drill.json`.
- The script paths are covered by `tests/test_backup_scripts.py`: a migrated,
  seeded scratch database is backed up, drilled, and drilled again with the dump
  missing. The installed systemd user timer completed its first backup and drill
  (`Result=success`), and the panel now marks a drill older than the newest
  backup marker as stale.

## Limits, honestly

- **The schedule is external.** `install-backup-schedule.sh` installs a systemd
  user timer that runs the backup and drill daily; the application itself never
  runs either. A host without systemd uses the cron entries in the runbook, and
  an offline machine still has whatever the last run wrote.
- **No offsite upload.** Copying the directory elsewhere is the operator's job;
  the runbook says so.
- **Encryption is opt-in and needs `age`.** Without `BACKUP_AGE_RECIPIENT` the
  dump is plain on disk, protected by file mode only.
- **The drill restores into the same Postgres instance.** It proves the dump and
  media are sound, not that the machine's disk would survive; an offsite copy is
  still required for that.
- **Export is inline.** A personal notebook's export is small; it is built in the
  request rather than queued, so a very large account would keep the request open
  longer. `export_jobs` carries the status for the interface but there is no
  worker.
- **The export is a copy, not an import.** There is no import path in v1; a
  restored database is the only way back, and the README's known limits say so.
- **Rate-limit state is in-process**, as elsewhere in this build; a multi-worker
  deployment would need a shared store for the 24-hour export limit too.
- **Freshness is shown, not repaired.** The panel marks a drill stale when it
  predates the newest backup marker, but only the installed timer (or the
  operator) can run a fresh drill; the API never starts one.
