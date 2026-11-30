#!/usr/bin/env bash
# Install the daily backup and restore drill as a systemd user timer.
#
#   ./scripts/install-backup-schedule.sh              install, enable, run once
#   ./scripts/install-backup-schedule.sh --no-start    install and enable only
#   ./scripts/install-backup-schedule.sh --uninstall   remove the units
#
# The units run this checkout's scripts from the project directory at 02:15,
# with a randomized delay; Persistent=true catches up after the machine was off.
# Logs go to the user journal. User timers only run while the account has a
# session unless lingering is enabled (`loginctl enable-linger "$USER"`).
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

UNIT_DIR=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
SERVICE=ifty-backup.service
TIMER=ifty-backup.timer
user=${USER:-$(id -un)}

usage() {
  cat >&2 <<'USAGE'
usage: install-backup-schedule.sh [--no-start | --uninstall]

  --no-start   install and enable the timer without running a backup now
  --uninstall  stop, disable and remove the units
USAGE
  exit 2
}

start_now=true
uninstall=false
for arg in "$@"; do
  case "$arg" in
    --no-start) start_now=false ;;
    --uninstall) uninstall=true ;;
    -h|--help) usage ;;
    *) die "unknown option $arg" ;;
  esac
done

if [ "$uninstall" = true ]; then
  # Removal must work even when no user manager is reachable any more.
  systemctl --user disable --now "$TIMER" 2>/dev/null || true
  rm -f "$UNIT_DIR/$SERVICE" "$UNIT_DIR/$TIMER"
  systemctl --user daemon-reload 2>/dev/null || true
  log "backup timer removed"
  exit 0
fi

systemctl --user show-environment >/dev/null 2>&1 ||
  die "no systemd user instance is reachable; log in on the machine or use cron (see docs/runbook/restore.md)"

mkdir -p "$UNIT_DIR"
cat >"$UNIT_DIR/$SERVICE" <<UNIT
[Unit]
Description=Ifty backup and restore drill
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
WorkingDirectory=$ROOT_DIR
ExecStart=$ROOT_DIR/scripts/backup.sh
ExecStart=$ROOT_DIR/scripts/restore-drill.sh
UNIT

cat >"$UNIT_DIR/$TIMER" <<UNIT
[Unit]
Description=Daily Ifty backup and restore drill

[Timer]
OnCalendar=*-*-* 02:15:00
RandomizedDelaySec=10min
Persistent=true
Unit=$SERVICE

[Install]
WantedBy=timers.target
UNIT

systemctl --user daemon-reload
systemctl --user enable --now "$TIMER"

if [ "$start_now" = true ]; then
  systemctl --user start "$SERVICE"
fi

log "installed $UNIT_DIR/$TIMER: daily 02:15, backup then drill"
log "check: systemctl --user list-timers $TIMER; journalctl --user -u $SERVICE"
if [ "$(loginctl show-user "$user" -p Linger --value 2>/dev/null || echo no)" != yes ]; then
  if loginctl enable-linger "$user" 2>/dev/null; then
    log "enabled lingering for $user: the timer runs after logout"
  else
    log "could not enable lingering; run 'loginctl enable-linger $user' as an administrator"
  fi
fi
