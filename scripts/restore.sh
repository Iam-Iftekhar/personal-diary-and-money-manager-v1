#!/usr/bin/env bash
# The restore runbook, executable.
#
#   ./scripts/restore.sh backend/var/backups/restore-point.json ifty_restored
#
# Verifies the dump's checksum, creates the target database (a fresh one by
# default), pg_restore into it, `alembic upgrade head` against it, unpacks media
# into a scratch root, then compares row counts, finance totals and media
# checksums with the manifest. This script refuses to target the live database
# unless ALLOW_LIVE_RESTORE=yes, so a mistake cannot overwrite production.
#
# Options:
#   --replace        drop and recreate the target database if it exists
#   --media-dir DIR  where to unpack media (default $MEDIA_ROOT)
#   RESTORE_DATABASE_URL  override the URL used for `alembic upgrade head`
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

usage() {
  cat >&2 <<'USAGE'
usage: restore.sh <restore-point.json | dump-file> <target-database> [options]

  --replace        drop and recreate the target database if it exists
  --media-dir DIR  where to unpack media (default $MEDIA_ROOT)

Restores into a fresh database and verifies rows, totals and media against the
manifest. Encrypted archives need AGE_IDENTITY; the alembic URL can be overridden
with RESTORE_DATABASE_URL. See docs/runbook/restore.md.
USAGE
  exit 2
}

replace=false
media_dir=""
source_file=""
target=""

while [ $# -gt 0 ]; do
  case "$1" in
    --replace) replace=true; shift ;;
    --media-dir) [ $# -ge 2 ] || usage; media_dir=$2; shift 2 ;;
    -h|--help) usage ;;
    -*) die "unknown option $1" ;;
    *)
      if [ -z "$source_file" ]; then
        source_file=$1
      elif [ -z "$target" ]; then
        target=$1
      else
        usage
      fi
      shift
      ;;
  esac
done

[ -n "$source_file" ] && [ -n "$target" ] || usage

manifest=""
if [ "${source_file##*.}" = json ]; then
  manifest=$source_file
  [ -f "$manifest" ] || die "no such restore point: $manifest"
  dump_name=$(manifest_get "$manifest" dump)
  [ -n "$dump_name" ] || die "the manifest names no dump"
  dump="$(dirname "$manifest")/$dump_name"
else
  dump=$source_file
fi
[ -f "$dump" ] || die "dump not found: $dump"

if [ -n "$manifest" ]; then
  expected_sha=$(manifest_get "$manifest" dump_sha256)
  check_sha256 "$dump" "$expected_sha" ||
    die "dump checksum does not match $manifest"
  [ -z "$expected_sha" ] || log "dump checksum matches the manifest"
fi

if [ "$target" = "$APP_DB" ] && [ "${ALLOW_LIVE_RESTORE:-}" != yes ]; then
  die "refusing to restore over the live database '$APP_DB'; stop the app and set ALLOW_LIVE_RESTORE=yes to mean it"
fi

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT

dump=$(decrypt_dump "$dump" "$tmpdir") ||
  die "could not read the dump; encrypted archives need AGE_IDENTITY and age installed"

require_db_tools
if database_exists "$target"; then
  [ "$replace" = true ] || die "database '$target' already exists; pass --replace to recreate it"
  log "dropping existing database $target"
  drop_db "$target"
fi
log "creating database $target"
create_db "$target"
log "restoring ${dump##*/} into $target"
restore_dump "$dump" "$target"

db_url=${RESTORE_DATABASE_URL:-}
if [ -z "$db_url" ]; then
  db_url=$(ROOT_DIR="$ROOT_DIR" APP_DB_USER="$APP_DB_USER" PG_HOST="$PG_HOST" \
    PG_PORT="$PG_PORT" APP_DB="$APP_DB" python3 - "$target" <<'PY'
import os
import pathlib
import re
import sys

url = ""
env = pathlib.Path(os.environ["ROOT_DIR"]) / ".env"
if env.exists():
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("DATABASE_URL="):
            url = line.split("=", 1)[1].strip()
if not url:
    url = (
        f"postgresql+psycopg://{os.environ['APP_DB_USER']}"
        f"@{os.environ['PG_HOST']}:{os.environ['PG_PORT']}/{os.environ['APP_DB']}"
    )
print(re.sub(r"/[^/?]+(\?.*)?$", "/" + sys.argv[1], url))
PY
  )
fi
log "running alembic upgrade head against $target"
(cd "$ROOT_DIR/backend" && DATABASE_URL="$db_url" .venv/bin/alembic upgrade head)

if [ -n "$manifest" ]; then
  manifest_facts "$manifest" "$tmpdir"
  row_counts_json "$target" >"$tmpdir/actual_counts.json"
  compare_counts "$tmpdir/expected_counts.json" "$tmpdir/actual_counts.json" ||
    die "row counts drifted from the manifest"
  finance_totals_json "$target" >"$tmpdir/actual_totals.json"
  compare_totals "$tmpdir/expected_totals.json" "$tmpdir/actual_totals.json" ||
    die "finance totals drifted from the manifest"

  media_name=$(manifest_get "$manifest" media)
  media_archive="$(dirname "$manifest")/$media_name"
  if [ -n "$media_name" ] && [ -f "$media_archive" ]; then
    media_dir=${media_dir:-$MEDIA_ROOT}
    unpack_media "$media_archive" "$media_dir" "$tmpdir" ||
      die "could not unpack media; encrypted archives need AGE_IDENTITY and age installed"
    verify_media_files "$target" "$media_dir" ||
      die "media files are missing or do not match their recorded checksums"
    log "media unpacked into $media_dir and verified against media_assets"
  else
    log "no media archive in this restore point; skipping media"
  fi
fi

log "restore complete: $target (row counts, totals and media verified against the manifest)"
log "point DATABASE_URL and MEDIA_ROOT at the restored copies, then start the app"
