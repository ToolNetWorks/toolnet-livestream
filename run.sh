#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")"
if [[ ! -f .env ]]; then
  echo 'Missing .env. Run ./setup.sh first.'
  exit 1
fi
set -a
# shellcheck disable=SC1091
source .env
set +a
exec .venv/bin/uvicorn app.main:app \
  --host "${TOOLNET_BIND:-127.0.0.1}" \
  --port "${TOOLNET_PORT:-8787}" \
  --workers 1 \
  --proxy-headers \
  --forwarded-allow-ips "${TOOLNET_FORWARDED_ALLOW_IPS:-127.0.0.1}" \
  --no-server-header \
  --timeout-graceful-shutdown 15
