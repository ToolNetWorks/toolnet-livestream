#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")"
if ! command -v ffmpeg >/dev/null || ! command -v ffprobe >/dev/null; then
  echo 'FFmpeg and FFprobe are required. Ubuntu: sudo apt-get install -y ffmpeg'
  exit 1
fi
if ! command -v python3 >/dev/null; then
  echo 'Python 3 is required.'
  exit 1
fi
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
mkdir -p data logs
chmod 700 data logs
if [[ ! -f .env ]]; then
  umask 077
  PASS="$({ python3 -c 'import secrets; print(secrets.token_urlsafe(20))'; })"
  SECRET="$({ python3 -c 'import secrets; print(secrets.token_urlsafe(40))'; })"
  cat > .env <<EOF
TOOLNET_ADMIN_PASSWORD=$PASS
TOOLNET_SESSION_SECRET=$SECRET
TOOLNET_COOKIE_SECURE=false
TOOLNET_TRUST_PROXY=true
TOOLNET_ALLOW_CUSTOM_DOMAINS=true
TOOLNET_SOURCE_HOSTS=x.com,twitter.com,youtube.com,youtu.be,douyin.com
TOOLNET_BIND=127.0.0.1
TOOLNET_PORT=8787
TOOLNET_DATA_DIR=./data
TOOLNET_LOG_DIR=./logs
EOF
  echo ''
  echo '=============================='
  echo "ADMIN PASSWORD: $PASS"
  echo 'Save this password safely; it is not printed again.'
  echo '=============================='
fi
chmod 600 .env
chmod +x run.sh scripts/*.sh scripts/*.py 2>/dev/null || true
echo 'Setup complete. Start with: ./run.sh'
echo 'Production install: sudo ./scripts/deploy.sh'
