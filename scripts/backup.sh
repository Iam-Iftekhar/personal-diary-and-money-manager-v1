#!/usr/bin/env bash
# Write a restore point: database dump, media archive, checksums and a manifest.
#
#   ./scripts/backup.sh
#
# Files go to BACKUP_DIR (default backend/var/backups). Everything is written
# under a hidden .tmp name and renamed only after the checksum, so a partial
# dump can never carry a valid name. Set BACKUP_AGE_RECIPIENT to encrypt both
# archives with `age`; the identity belongs outside this directory.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

umask 077
take_lock
require_db_tools

free_mb=$(df -Pm "$BACKUP_DIR" | awk 'NR==2 {print $4}')
[ "${free_mb:-0}" -ge "$MIN_FREE_MB" ] ||
  die "only ${free_mb:-0} MB free in $BACKUP_DIR; need at least $MIN_FREE_MB MB"

if [ -n "${BACKUP_AGE_RECIPIENT:-}" ]; then
  command -v age >/dev/null 2>&1 || die "BACKUP_AGE_RECIPIENT is set but age is not installed"
fi

stamp=$(date -u +%Y%m%dT%H%M%SZ)
manifest_name="restore-point-$stamp.json"
tmp_dump="$BACKUP_DIR/.db-$stamp.dump.tmp"
tmp_media="$BACKUP_DIR/.media-$stamp.tar.gz.tmp"
manifest_tmp="$BACKUP_DIR/.$manifest_name.tmp"

cleanup() { rm -f "$tmp_dump" "$tmp_media" "$manifest_tmp" "$BACKUP_DIR/.restore-point.json.tmp"; }
trap cleanup EXIT

# Rename a finished .tmp into place, encrypting first when a recipient is set.
place_file() { # $1 temp path, $2 final path; echoes the path actually stored
  if [ -n "${BACKUP_AGE_RECIPIENT:-}" ]; then
    age -r "$BACKUP_AGE_RECIPIENT" -o "$2.age" "$1" || { rm -f "$2.age"; return 1; }
    rm -f "$1"
    printf '%s\n' "$2.age"
  else
    mv "$1" "$2"
    printf '%s\n' "$2"
  fi
}

log "dumping $APP_DB from $(db_mode) mode"
dump_db "$tmp_dump"
[ -s "$tmp_dump" ] || die "pg_dump wrote an empty file"
dump_path=$(place_file "$tmp_dump" "$BACKUP_DIR/db-$stamp.dump")

log "archiving media from $MEDIA_ROOT"
mkdir -p "$MEDIA_ROOT"
tar -czf "$tmp_media" -C "$MEDIA_ROOT" .
media_path=$(place_file "$tmp_media" "$BACKUP_DIR/media-$stamp.tar.gz")

dump_name=${dump_path##*/}
media_name=${media_path##*/}
dump_sha=$(sha256sum "$dump_path" | awk '{print $1}')
media_sha=$(sha256sum "$media_path" | awk '{print $1}')
dump_bytes=$(stat -c '%s' "$dump_path")
media_bytes=$(stat -c '%s' "$media_path")

log "reading row counts, totals and the media manifest"
counts=$(row_counts_json "$APP_DB")
totals=$(finance_totals_json "$APP_DB")
media_hash=$(media_manifest_hash "$APP_DB")
revision=$(psql_value "$APP_DB" "SELECT version_num FROM alembic_version LIMIT 1" || true)
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT_DIR/backend/app/__init__.py" | head -1)

json_or_null() { if [ -n "$1" ]; then printf '"%s"' "$1"; else printf 'null'; fi; }

{
  printf '{\n'
  printf '  "created_at": "%s",\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf '  "database": "%s",\n' "$APP_DB"
  printf '  "dump": "%s",\n' "$dump_name"
  printf '  "dump_sha256": "%s",\n' "$dump_sha"
  printf '  "dump_bytes": %s,\n' "$dump_bytes"
  printf '  "media": "%s",\n' "$media_name"
  printf '  "media_sha256": "%s",\n' "$media_sha"
  printf '  "media_bytes": %s,\n' "$media_bytes"
  printf '  "media_manifest_sha256": "%s",\n' "$media_hash"
  printf '  "row_counts": %s,\n' "$counts"
  printf '  "finance_totals": %s,\n' "$totals"
  printf '  "alembic_revision": %s,\n' "$(json_or_null "$revision")"
  printf '  "app_version": %s,\n' "$(json_or_null "$version")"
  printf '  "encrypted": %s\n' "$([ -n "${BACKUP_AGE_RECIPIENT:-}" ] && echo true || echo false)"
  printf '}\n'
} | python3 -c 'import json,sys; json.dump(json.load(sys.stdin), sys.stdout, indent=2, sort_keys=True); sys.stdout.write("\n")' \
  >"$manifest_tmp"

# Each backup keeps its own manifest so weekly and monthly copies stay
# verifiable; restore-point.json is a copy of the newest for the operator panel.
mv "$manifest_tmp" "$BACKUP_DIR/$manifest_name"
cp "$BACKUP_DIR/$manifest_name" "$BACKUP_DIR/.restore-point.json.tmp"
mv "$BACKUP_DIR/.restore-point.json.tmp" "$BACKUP_DIR/restore-point.json"

prune_group() { # $1 directory, $2 how many restore points to keep
  local dir=$1 keep=$2 stamps total excess
  [ -d "$dir" ] || return 0
  stamps=$(
    for file in "$dir"/db-*; do
      [ -e "$file" ] || continue
      name=${file##*/}
      name=${name#db-}
      printf '%s\n' "${name%%.*}"
    done | sort -u
  )
  total=$(printf '%s\n' "$stamps" | wc -l)
  [ "$total" -gt "$keep" ] || return 0
  excess=$((total - keep))
  printf '%s\n' "$stamps" | head -n "$excess" | while read -r old; do
    [ -n "$old" ] || continue
    rm -f "$dir/db-$old"* "$dir/media-$old"* "$dir/restore-point-$old.json"
  done
}

archive_copy() { # $1 group directory name, $2 how many to keep
  mkdir -p "$BACKUP_DIR/$1"
  cp -p "$dump_path" "$media_path" "$BACKUP_DIR/$manifest_name" "$BACKUP_DIR/$1/"
  prune_group "$BACKUP_DIR/$1" "$2"
}

# 7 daily, 4 weekly (Sundays) and 12 monthly (the 1st); the copies live in their
# own directories so pruning the dailies cannot take them.
if [ "$(date -u +%u)" = 7 ]; then archive_copy weekly 4; fi
if [ "$(date -u +%d)" = 01 ]; then archive_copy monthly 12; fi
prune_group "$BACKUP_DIR" 7

log "restore point written: $manifest_name -> $dump_name ($dump_bytes bytes, sha256 $dump_sha)"
log "run ./scripts/restore-drill.sh to prove it restores"
