#!/usr/bin/env bash
set -Eeuo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE_NAME="toolnet-restream.service"
SERVICE_SOURCE="$APP_DIR/deploy/toolnet-restream.service"
SERVICE_TARGET="/etc/systemd/system/$SERVICE_NAME"
HEALTH_URL="http://127.0.0.1:8787/health"

if [[ "$(id -u)" -ne 0 ]]; then
  echo 'Run this script as root: sudo ./scripts/deploy.sh'
  exit 1
fi

echo "Backup: $("$APP_DIR/scripts/backup.sh")"

if [[ -f "$APP_DIR/web.pid" ]]; then
  old_pid="$(cat "$APP_DIR/web.pid" 2>/dev/null || true)"
  if [[ "$old_pid" =~ ^[0-9]+$ ]] && kill -0 "$old_pid" 2>/dev/null; then
    old_cmd="$(tr '\0' ' ' < "/proc/$old_pid/cmdline" 2>/dev/null || true)"
    old_cwd="$(readlink "/proc/$old_pid/cwd" 2>/dev/null || true)"
    if [[ "$old_cmd" == *uvicorn* && "$old_cwd" == "$APP_DIR" ]]; then
      echo "Stopping legacy uvicorn PID $old_pid"
      kill -TERM "$old_pid" 2>/dev/null || true
      for _ in {1..20}; do
        kill -0 "$old_pid" 2>/dev/null || break
        sleep 0.5
      done
      kill -KILL "$old_pid" 2>/dev/null || true
    fi
  fi
fi

systemctl stop "$SERVICE_NAME" 2>/dev/null || true

# v1 files are preserved in the backup created above.
rm -f "$APP_DIR/app.py" "$APP_DIR/engine.py" "$APP_DIR/security.py" "$APP_DIR/static/index.html"
rmdir "$APP_DIR/static" 2>/dev/null || true
rm -rf "$APP_DIR/__pycache__"

install -m 0644 "$SERVICE_SOURCE" "$SERVICE_TARGET"
systemctl daemon-reload
systemctl enable "$SERVICE_NAME" >/dev/null
systemctl restart "$SERVICE_NAME"

for _ in {1..40}; do
  if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
    echo "Health OK: $HEALTH_URL"
    systemctl --no-pager --full status "$SERVICE_NAME" | sed -n '1,12p'
    exit 0
  fi
  sleep 0.5
done

echo 'Service did not become healthy. Recent logs:'
journalctl -u "$SERVICE_NAME" -n 60 --no-pager
exit 1
