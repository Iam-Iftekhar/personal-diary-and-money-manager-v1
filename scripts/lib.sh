#!/usr/bin/env bash
# Shared by backup.sh, restore.sh and restore-drill.sh. Sourced, never run.
#
# Two modes: with the PostgreSQL client tools on PATH the scripts talk to the
# database directly ("host"); otherwise they run the same commands through
# `podman exec` in the container that hosts Postgres ("container").
set -euo pipefail

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

APP_DB=${APP_DB:-ifty}
APP_DB_USER=${APP_DB_USER:-ifty}
PG_CONTAINER=${PG_CONTAINER:-ifty-pg}
PG_HOST=${PG_HOST:-127.0.0.1}
PG_PORT=${PG_PORT:-5433}
BACKUP_DIR=${BACKUP_DIR:-$ROOT_DIR/backend/var/backups}
MEDIA_ROOT=${MEDIA_ROOT:-$ROOT_DIR/backend/var/media}
MIN_FREE_MB=${MIN_FREE_MB:-256}
DRILL_DB=${DRILL_DB:-ifty_restore_drill}

# Every tenant table, for the row-count comparison.
TABLES="users sessions audit_events tags diary_entries diary_entry_tags \
diary_entry_media diary_entry_versions media_assets accounts categories \
transactions transfers recurring_rules recurring_occurrences budgets bills \
task_categories tasks export_jobs"

log() { printf '[%s] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }

# One restore point at a time: a scheduled run must not race a manual backup or
# drill. The lock lives with the restore points and is released when the script
# that took it exits.
LOCK_FILE=${LOCK_FILE:-$BACKUP_DIR/.ifty-backup.lock}

take_lock() {
  command -v flock >/dev/null 2>&1 ||
    die "flock is required to keep backup runs from overlapping"
  mkdir -p "$BACKUP_DIR"
  exec 9>>"$LOCK_FILE"
  flock -n 9 || die "another backup or restore drill is already running (lock: $LOCK_FILE)"
}

db_mode() {
  if command -v pg_dump >/dev/null 2>&1; then echo host; else echo container; fi
}

require_db_tools() {
  if [ "$(db_mode)" = host ]; then
    command -v psql >/dev/null 2>&1 || die "psql is required when pg_dump is on PATH"
  else
    command -v podman >/dev/null 2>&1 ||
      die "install postgresql-client, or make podman available for '$PG_CONTAINER'"
    podman exec "$PG_CONTAINER" pg_isready -U "$APP_DB_USER" >/dev/null 2>&1 ||
      die "container '$PG_CONTAINER' is not accepting connections"
  fi
}

host_conn() { printf 'host=%s port=%s user=%s dbname=%s' "$PG_HOST" "$PG_PORT" "$APP_DB_USER" "$1"; }

psql_run() { # $1 database, then psql flags; SQL arrives through -c
  local database=$1
  shift
  if [ "$(db_mode)" = host ]; then
    PGPASSWORD=${PGPASSWORD:-} psql "$(host_conn "$database")" -v ON_ERROR_STOP=1 "$@"
  else
    podman exec "$PG_CONTAINER" psql -U "$APP_DB_USER" -d "$database" \
      -v ON_ERROR_STOP=1 "$@"
  fi
}

psql_value() { psql_run "$1" -At -c "$2"; }          # rows only, unaligned
psql_do() { psql_run "$1" -q -c "$2" >/dev/null; }   # quiet, no result

dump_db() { # $1 output file
  if [ "$(db_mode)" = host ]; then
    PGPASSWORD=${PGPASSWORD:-} pg_dump "$(host_conn "$APP_DB")" -Fc >"$1"
  else
    podman exec "$PG_CONTAINER" pg_dump -U "$APP_DB_USER" -Fc -d "$APP_DB" >"$1"
  fi
}

restore_dump() { # $1 file, $2 target database
  if [ "$(db_mode)" = host ]; then
    PGPASSWORD=${PGPASSWORD:-} pg_restore --no-owner --no-privileges \
      "$(host_conn "$2")" "$1"
  else
    podman exec -i "$PG_CONTAINER" pg_restore -U "$APP_DB_USER" --no-owner \
      --no-privileges -d "$2" <"$1"
  fi
}

validate_db_name() { # the name is interpolated into DDL, so keep it a plain identifier
  [[ $1 =~ ^[a-z_][a-z0-9_]*$ ]] || die "invalid database name: '$1'"
}

create_db() { # $1 name
  validate_db_name "$1"
  psql_do postgres "CREATE DATABASE \"$1\""
}

drop_db() { # $1 name
  validate_db_name "$1"
  psql_do postgres "DROP DATABASE IF EXISTS \"$1\" WITH (FORCE)"
}

database_exists() { # $1 name
  validate_db_name "$1"
  [ "$(psql_value postgres "SELECT 1 FROM pg_database WHERE datname = '$1'")" = 1 ]
}

row_counts_json() { # $1 database
  local sql="SELECT jsonb_object_agg(t, c) FROM (" first=1 table
  for table in $TABLES; do
    [ "$first" = 1 ] || sql+=" UNION ALL "
    first=0
    sql+="SELECT '$table' AS t, count(*) AS c FROM $table"
  done
  psql_value "$1" "$sql) s;"
}

finance_totals_json() { # $1 database
  # Text, not numbers: the manifest keeps the ledger's exact scale ("49000.00"),
  # which a JSON number round trip would flatten to a float.
  psql_value "$1" "SELECT jsonb_build_object(
      'income', coalesce(sum(amount) FILTER (WHERE kind = 'income'), 0)::text,
      'expense', coalesce(sum(amount) FILTER (WHERE kind = 'expense'), 0)::text,
      'transfers', (SELECT coalesce(sum(amount), 0)::text FROM transfers)
    ) FROM transactions;"
}

media_manifest_hash() { # $1 database
  psql_value "$1" "SELECT coalesce(md5(string_agg(storage_key || ' ' || sha256, E'\n'
    ORDER BY storage_key)), 'empty') FROM media_assets;"
}

manifest_get() { # $1 manifest path, $2 key
  python3 - "$1" "$2" <<'PY'
import json
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as handle:
        value = json.load(handle).get(sys.argv[2], "")
except (OSError, ValueError):
    value = ""
print("" if value is None else value)
PY
}

manifest_facts() { # $1 manifest, $2 directory for expected_counts.json / expected_totals.json
  python3 - "$1" "$2" <<'PY'
import json
import pathlib
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    manifest = json.load(handle)
for key, name in (("row_counts", "expected_counts.json"), ("finance_totals", "expected_totals.json")):
    (pathlib.Path(sys.argv[2]) / name).write_text(
        json.dumps(manifest.get(key) or {}), encoding="utf-8"
    )
PY
}

check_sha256() { # $1 file, $2 expected (empty means unchecked)
  [ -z "$2" ] && return 0
  [ "$(sha256sum "$1" | awk '{print $1}')" = "$2" ]
}

require_age() { # age is optional until an .age archive has to be read
  [ -n "${AGE_IDENTITY:-}" ] && command -v age >/dev/null 2>&1
}

decrypt_dump() { # $1 archive, $2 work directory; echoes a usable dump path
  case "$1" in
    *.age)
      require_age || return 2
      local out="$2/$(basename "${1%.age}")"
      age -d -i "$AGE_IDENTITY" -o "$out" "$1" || return 1
      printf '%s\n' "$out"
      ;;
    *) printf '%s\n' "$1" ;;
  esac
}

unpack_media() { # $1 archive, $2 destination, $3 work directory
  case "$1" in
    *.age)
      require_age || return 2
      age -d -i "$AGE_IDENTITY" -o "$3/media.tar.gz" "$1" || return 1
      mkdir -p "$2"
      tar -xzf "$3/media.tar.gz" -C "$2"
      ;;
    *)
      mkdir -p "$2"
      tar -xzf "$1" -C "$2"
      ;;
  esac
}

compare_counts() { # $1 expected json file, $2 actual json file
  python3 - "$1" "$2" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    expected = json.load(handle)
with open(sys.argv[2], encoding="utf-8") as handle:
    actual = json.load(handle)
drift = [
    f"{key}: expected {expected[key]}, got {actual.get(key)}"
    for key in sorted(expected)
    if int(actual.get(key, -1)) != int(expected[key])
]
if drift:
    print("row-count drift:")
    for line in drift:
        print("  " + line)
    raise SystemExit(1)
print(f"row counts match across {len(expected)} tables")
PY
}

compare_totals() { # $1 expected json file, $2 actual json file
  python3 - "$1" "$2" <<'PY'
import json
import sys
from decimal import Decimal

with open(sys.argv[1], encoding="utf-8") as handle:
    expected = json.load(handle)
with open(sys.argv[2], encoding="utf-8") as handle:
    actual = json.load(handle)
drift = [
    f"{key}: expected {expected[key]}, got {actual.get(key)}"
    for key in sorted(expected)
    if Decimal(str(expected[key])) != Decimal(str(actual.get(key)))
]
if drift:
    print("finance-total drift:")
    for line in drift:
        print("  " + line)
    raise SystemExit(1)
print("finance totals match (income, expense, transfers)")
PY
}

verify_media_files() { # $1 database, $2 extracted media root
  local rows
  rows=$(psql_value "$1" \
    "SELECT storage_key || ' ' || sha256 FROM media_assets ORDER BY storage_key")
  M_ROWS_DATA="$rows" M_ROOT="$2" python3 - <<'PY'
import hashlib
import os
import pathlib

root = pathlib.Path(os.environ["M_ROOT"])
problems = []
checked = 0
for line in os.environ["M_ROWS_DATA"].splitlines():
    if not line.strip():
        continue
    key, expected = line.split(" ", 1)
    path = root / key
    if not path.is_file():
        problems.append(f"missing {key}")
        continue
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        problems.append(f"checksum mismatch {key}")
        continue
    checked += 1

print(f"media files verified: {checked}")
if problems:
    print("media drift:")
    for problem in problems:
        print("  " + problem)
    raise SystemExit(1)
PY
}
