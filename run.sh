#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${IVS_PYTHON:-/home/deb-kit2/Environments/HMRL/bin/python}"
HOST="${IVS_HOST:-0.0.0.0}"
PORT="${IVS_PORT:-8000}"

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR"
echo "Starting Interactive Video Studio on http://localhost:${PORT} ..."
exec "$PYTHON_BIN" -m uvicorn backend.main:app --host "$HOST" --port "$PORT" --reload
