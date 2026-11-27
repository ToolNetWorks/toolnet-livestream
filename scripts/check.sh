#!/usr/bin/env bash
set -Eeuo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"
.venv/bin/python -m compileall -q app tests
.venv/bin/python -m pytest -q
