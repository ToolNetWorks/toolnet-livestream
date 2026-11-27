#!/usr/bin/env bash
set -Eeuo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="${TOOLNET_BACKUP_DIR:-/root/backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
ARCHIVE="$BACKUP_DIR/toolnet-live-restream-$STAMP.tar.gz"
umask 077
mkdir -p "$BACKUP_DIR"
tar -czf "$ARCHIVE" \
  --exclude='.venv' \
  --exclude='__pycache__' \
  --exclude='.pytest_cache' \
  --exclude='logs' \
  --exclude='*.pyc' \
  -C "$(dirname "$APP_DIR")" "$(basename "$APP_DIR")"
chmod 600 "$ARCHIVE"
echo "$ARCHIVE"
