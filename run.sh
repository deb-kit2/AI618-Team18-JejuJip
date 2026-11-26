#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${IVS_PYTHON:-/home/deb-kit2/Environments/HMRL/bin/python}"
HOST="${IVS_HOST:-0.0.0.0}"
PORT="${IVS_PORT:-8000}"

export IVS_HF_CACHE="${IVS_HF_CACHE:-/home/deb-kit2/PretrainedPool}"
export HF_HOME="$IVS_HF_CACHE"
export HUGGINGFACE_HUB_CACHE="$IVS_HF_CACHE/hub"

export IVS_LOCAL_LLM_DEVICE="${IVS_LOCAL_LLM_DEVICE:-cuda:4}"
export IVS_LOCAL_FLUX_DEVICE="${IVS_LOCAL_FLUX_DEVICE:-cuda:5}"
export IVS_LOCAL_VACE_DEVICE="${IVS_LOCAL_VACE_DEVICE:-cuda:6}"

if [[ "${1:-}" == "--mock" ]]; then
  export IVS_USE_MOCK=1
  echo "Starting Interactive Video Studio in FAST MOCK mode on http://localhost:${PORT} ..."
else
  export IVS_USE_MOCK="${IVS_USE_MOCK:-0}"
  echo "Starting Interactive Video Studio with LOCAL GPU models (cuda:4 Qwen2.5-Coder-7B, cuda:5 FLUX.2-klein-4B, cuda:6 Wan2.1-VACE-1.3B)"
  echo "HF cache: ${IVS_HF_CACHE} | URL: http://localhost:${PORT}"
fi

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR"
exec "$PYTHON_BIN" -m uvicorn backend.main:app --host "$HOST" --port "$PORT"
