#!/usr/bin/env bash
# Prove a restore point actually restores.
#
#   ./scripts/restore-drill.sh [path/to/restore-point.json]
#
# Restores into the throwaway database DRILL_DB (default ifty_restore_drill) and
# compares per-table row counts, finance totals and every media checksum with the
# manifest. Exits non-zero on any drift. A missing dump file fails the drill: the
# presence of a filename is not evidence of a backup.
#
# The manifest can be the canonical restore-point.json or a per-backup one
# (restore-point-<stamp>.json, including the weekly/ and monthly/ copies). The
# report is written beside it as restore-drill.json for the canonical manifest,
# restore-drill-<stamp>.json otherwise, so drilling an older point never
# overwrites the newest result the operator panel reads. KEEP=1 keeps the
# scratch database for inspection.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

manifest=${1:-$BACKUP_DIR/restore-point.json}
report_dir=$(dirname "$manifest")
manifest_stem=$(basename "$manifest" .json)
report_stem=${manifest_stem/restore-point/restore-drill}
[ "$report_stem" != "$manifest_stem" ] || report_stem="$manifest_stem-drill"
report="$report_dir/$report_stem.json"

take_lock

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT

write_report() { # $1 status, $2 reason, $3 tables checked
  D_STATUS="$1" D_REASON="$2" D_TABLES="${3:-0}" D_BACKUP="${dump_name:-}" \
    D_TARGET="$report" \
    python3 - <<'PY'
import datetime
import json
import os
import pathlib

body = {
    "run_at": datetime.datetime.now(datetime.UTC).isoformat().replace("+00:00", "Z"),
    "status": os.environ["D_STATUS"],
    "backup": os.environ.get("D_BACKUP") or None,
    "reason": os.environ.get("D_REASON") or None,
    "tables_checked": int(os.environ.get("D_TABLES") or 0),
}
target = pathlib.Path(os.environ["D_TARGET"])
temporary = target.with_suffix(".json.tmp")
temporary.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8")
temporary.replace(target)
PY
}

fail() { # $1 reason, $2 exit code
  write_report failed "$1" "$tables_checked"
  log "DRILL FAILED: $1"
  exit "${2:-1}"
}

dump_name=""
tables_checked=0
mkdir -p "$report_dir"

[ -f "$manifest" ] || fail "no restore point at $manifest" 2
dump_name=$(manifest_get "$manifest" dump)
[ -n "$dump_name" ] || fail "the manifest names no dump" 2
dump="$report_dir/$dump_name"
[ -f "$dump" ] || fail "missing dump file $dump_name" 2

expected_sha=$(manifest_get "$manifest" dump_sha256)
check_sha256 "$dump" "$expected_sha" || fail "dump checksum does not match the manifest" 1
[ -z "$expected_sha" ] || log "dump checksum matches the manifest"

dump=$(decrypt_dump "$dump" "$tmpdir") ||
  fail "could not read the dump; encrypted archives need AGE_IDENTITY and age installed" 2

require_db_tools
log "restoring into scratch database $DRILL_DB"
drop_db "$DRILL_DB"
create_db "$DRILL_DB"
restore_dump "$dump" "$DRILL_DB"

tables_checked=$(printf '%s\n' $TABLES | wc -l)
manifest_facts "$manifest" "$tmpdir"
row_counts_json "$DRILL_DB" >"$tmpdir/actual_counts.json"
compare_counts "$tmpdir/expected_counts.json" "$tmpdir/actual_counts.json" ||
  fail "row counts drifted from the manifest" 1

finance_totals_json "$DRILL_DB" >"$tmpdir/actual_totals.json"
compare_totals "$tmpdir/expected_totals.json" "$tmpdir/actual_totals.json" ||
  fail "finance totals drifted from the manifest" 1

media_name=$(manifest_get "$manifest" media)
media_archive="$report_dir/$media_name"
if [ -n "$media_name" ] && [ -f "$media_archive" ]; then
  check_sha256 "$media_archive" "$(manifest_get "$manifest" media_sha256)" ||
    fail "media archive checksum does not match the manifest" 1
  unpack_media "$media_archive" "$tmpdir/media" "$tmpdir" ||
    fail "could not unpack media; encrypted archives need AGE_IDENTITY and age installed" 2
  verify_media_files "$DRILL_DB" "$tmpdir/media" ||
    fail "media files are missing or do not match their recorded checksums" 1

  expected_media_hash=$(manifest_get "$manifest" media_manifest_sha256)
  restored_media_hash=$(media_manifest_hash "$DRILL_DB")
  [ -z "$expected_media_hash" ] || [ "$restored_media_hash" = "$expected_media_hash" ] ||
    fail "media manifest hash differs from the restore point" 1
else
  log "no media archive in this restore point; skipping media checks"
fi

write_report passed "" "$tables_checked"
log "DRILL PASSED: $dump_name restored into $DRILL_DB with matching counts, totals and media"

if [ "${KEEP:-0}" != 1 ]; then
  drop_db "$DRILL_DB"
fi
