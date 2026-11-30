# Restore runbook

What to do when the notebook's database or media needs to come back from a
backup. The scripts are the runbook: anything below that a script can do, the
script does, and the steps a script cannot take (stopping the app, pointing the
environment at the restored copy) are called out.

## What a restore point is

`scripts/backup.sh` writes three files into `BACKUP_DIR`
(default `backend/var/backups`):

| File | What it holds |
| --- | --- |
| `db-<stamp>.dump` | `pg_dump -Fc` of the whole database |
| `media-<stamp>.tar.gz` | a tar of `MEDIA_ROOT` (uploads) |
| `restore-point-<stamp>.json` | that backup's own manifest: dump and media names, sizes and sha256 sums, per-table row counts, finance totals as exact decimal strings (`"49000.00"`), the media manifest hash, the Alembic revision, the app version and the time |
| `restore-point.json` | a copy of the newest manifest, so the operator panel and the default drill have one stable name |

The manifest is written to a temporary name and renamed last, so a file called
`restore-point.json` always describes a complete pair. Each backup keeps its own
`restore-point-<stamp>.json`; those are copied into `weekly/` and `monthly/`
beside the dump and media archive, so an archived restore point can still be
verified after the daily it came from has been pruned. The dump and archive are
`chmod 600`.

`restore-drill.sh` writes `restore-drill.json` beside the manifest. That is the
only thing the operator panel shows about backups — the timestamp, the dump name,
whether the last drill passed, and whether it predates the newest backup (shown
as **stale**). Row counts and totals stay in the file.

## Taking a backup

```bash
./scripts/backup.sh
```

It refuses to start when the target filesystem has less than `MIN_FREE_MB`
(default 256) free, dumps into a hidden `.tmp` file, checks the dump is not
empty, hashes it, then renames it into place. It fails loudly if `pg_dump` is
missing and no container is reachable. It also takes a non-blocking `flock` on
`$BACKUP_DIR/.ifty-backup.lock`, shared with `restore-drill.sh`: a run that
overlaps another backup or drill stops with "another backup or restore drill is
already running" instead of racing it.

Run it daily. `scripts/install-backup-schedule.sh` installs a systemd **user**
timer for this checkout: a oneshot service runs `backup.sh` and then
`restore-drill.sh`, daily at 02:15 with a randomised delay and `Persistent=true`
so a missed run happens after boot. It enables the timer and runs the service
once immediately so the unit is proven, not just written:

```bash
./scripts/install-backup-schedule.sh              # install, enable, run once
./scripts/install-backup-schedule.sh --no-start    # install and enable only
./scripts/install-backup-schedule.sh --uninstall   # remove the units
```

```bash
systemctl --user list-timers ifty-backup.timer
journalctl --user -u ifty-backup.service --since today
```

The timer does not start the database, so the Postgres container must be running
when it fires. Overrides the unit needs (`APP_DB`, `BACKUP_DIR`, `PGPASSWORD`,
`BACKUP_AGE_RECIPIENT`, `AGE_IDENTITY`) go in
`systemctl --user edit ifty-backup.service`; otherwise it uses the same defaults
as a manual run.

The installer also enables lingering (`loginctl enable-linger`), so the timer
keeps running after logout; where that needs administrator approval it prints
the command instead. Without systemd, the equivalent cron entries are:

```cron
15 2 * * * cd /path/to/ifty && ./scripts/backup.sh >> var/backup.log 2>&1
40 2 * * * cd /path/to/ifty && ./scripts/restore-drill.sh >> var/backup.log 2>&1
```

Both scripts take the same lock, so the cron pair and a manual run still cannot
overlap even though they are separate commands.

Retention is applied by the script: **7 daily**, **4 weekly** (Sundays, copied
into `weekly/`) and **12 monthly** (the 1st, copied into `monthly/`). Weekly and
monthly copies are separate files, so pruning dailies cannot remove them; the
per-backup manifest is copied and pruned with its dump and media archive.

### Offsite copy

The scripts do not upload anything. Copy `BACKUP_DIR` somewhere else with
whatever the operator already trusts (`restic`, `rclone`, a second disk), and
keep the copy outside the machine. Encryption is optional and requires `age`:

```bash
export BACKUP_AGE_RECIPIENT=age1...
./scripts/backup.sh
```

When the recipient is set, both the dump and the media archive are encrypted
(`*.age`). The identity (private key) belongs outside `BACKUP_DIR` and outside the
offsite copy; the restore scripts read it from `AGE_IDENTITY`.

## The drill

```bash
./scripts/restore-drill.sh
```

It restores the dump named by the manifest into `DRILL_DB`
(`ifty_restore_drill`), then compares against that manifest:

1. the dump's sha256 against the manifest;
2. every table's row count (20 tables, including `audit_events` and
   `export_jobs`);
3. finance totals: income, expense and transfers, compared as decimals;
4. every media file's sha256 against `media_assets`, and the media manifest hash
   of the restored database.

It writes a report with `status: passed|failed` and exits non-zero on any drift.
The canonical manifest `restore-point.json` writes `restore-drill.json` (the
report the operator panel reads). A per-backup manifest writes
`restore-drill-<stamp>.json` beside itself, so drilling an older point does not
overwrite the newest drill's result:

```bash
./scripts/restore-drill.sh                                        # newest
./scripts/restore-drill.sh backend/var/backups/restore-point-20261130T164559Z.json
./scripts/restore-drill.sh backend/var/backups/weekly/restore-point-20261101T030000Z.json
``` **A missing dump file fails the drill** — a filename in a manifest is
not evidence of a backup. `KEEP=1` leaves the scratch database in place.

Run the drill after every backup that matters, and always after changing the
schema. The panel marks a drill **stale** when its `run_at` is older than the
newest manifest's `created_at`: a green result from before the latest backup
says nothing about that backup.

## Restoring for real

1. **Stop the application.** `docker`/`podman`: stop the API container; local:
   stop `uvicorn`. Nothing should be writing while the database is replaced.
2. Restore into a fresh database and check it:

   ```bash
   ./scripts/restore.sh backend/var/backups/restore-point.json ifty_restored
   ```

   The script verifies the checksum, creates `ifty_restored`, runs
   `pg_restore`, applies `alembic upgrade head` against it, unpacks media into
   `--media-dir` (default `MEDIA_ROOT`), and compares row
   counts and finance totals with the manifest. It refuses to target the live
   database unless `ALLOW_LIVE_RESTORE=yes` is set, so the ordinary path cannot
   overwrite production by accident.
3. Point the environment at the restored copies:

   ```bash
   DATABASE_URL=postgresql+psycopg://ifty:…@127.0.0.1:5433/ifty_restored
   MEDIA_ROOT=/path/to/restored/media
   ```

   `RESTORE_DATABASE_URL` overrides the URL used for the `alembic` step if the
   database is not reachable at the `.env` address.
4. Start the application and sign in. Check the dashboard totals against the
   manifest's `finance_totals`; they were compared during the restore, so a
   mismatch means something changed after the dump was taken.

If the restored database is good and should become the live one, rename the
databases during the same maintenance window (`ALTER DATABASE ifty RENAME TO
ifty_old; ALTER DATABASE ifty_restored RENAME TO ifty;`) or point
`DATABASE_URL` at the restored name permanently. Keep `ifty_old` until the site
has been used successfully for a day.

## Recovering only media

The media archive is a plain tar relative to `MEDIA_ROOT`:

```bash
tar -xzf backend/var/backups/media-<stamp>.tar.gz -C /path/to/media
```

Every file's sha256 is in `media_assets`, and in the export's
`media/manifest.json`; the drill checks both. If the database is intact and only
files are missing, extract the archive and compare with:

```sql
SELECT storage_key, sha256 FROM media_assets ORDER BY storage_key;
```

## RPO and RTO, measured

On the development machine (podman Postgres, 5 accounts, 6 entries, 4 images,
about 100 kB of dump):

| Measure | Value |
| --- | --- |
| Backup (`backup.sh`, dump + media + manifest) | **0.6 s** |
| Drill (`restore-drill.sh`, restore + 20 table counts + totals + 4 media hashes) | **2.1 s** |
| Full runbook (`restore.sh`: checksum, restore, `alembic upgrade head`, media, comparisons) | **1.3 s** |

RPO is the schedule, not the machine: with the cron entries above, at most 24
hours of writing are lost; run the backup more often if that is too much. RTO is
dominated by the time to notice, stop the app and point the environment at the
restored copy — the scripts themselves are seconds at this size.

## When it goes wrong

- **`pg_dump: command not found` on the host** — the scripts fall back to
  `podman exec <PG_CONTAINER>`, which is the tested path here. Set
  `PG_CONTAINER` if the container has another name; `APP_DB_USER`, `APP_DB`,
  `PG_HOST`, `PG_PORT` cover the rest.
- **Disk full pre-flight** — free space or set `BACKUP_DIR` to a larger
  filesystem; the script will not start below `MIN_FREE_MB`.
- **Checksum mismatch** — do not restore that file. The manifest records the
  intended hash; a mismatch means the dump was truncated or changed after it was
  written. Fall back to the previous day's restore point.
- **Drill fails on row counts** — the dump is from a different schema version or
  the database changed during the dump. Take a fresh backup (the app should be
  quiet), run the drill again.
- **Encrypted archive without the key** — `AGE_IDENTITY` must point at the
  private key file; without it the scripts stop rather than write a partial
  restore.
