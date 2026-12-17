#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVER_PYTHON="/home/deb-kit2/Environments/HMRL/bin/python"
if [[ -n "${IVS_PYTHON:-}" ]]; then
  PYTHON_BIN="$IVS_PYTHON"
elif [[ -x "$SERVER_PYTHON" ]]; then
  PYTHON_BIN="$SERVER_PYTHON"
elif [[ -x "$ROOT_DIR/.venv/bin/python" ]]; then
  PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
else
  PYTHON_BIN="$(command -v python3 || command -v python)"
fi
HOST="${IVS_HOST:-0.0.0.0}"
PORT="${IVS_PORT:-8080}"

SERVER_HF_CACHE="/home/deb-kit2/PretrainedPool"
if [[ -z "${IVS_HF_CACHE:-}" ]]; then
  if [[ -d "$SERVER_HF_CACHE" ]]; then
    IVS_HF_CACHE="$SERVER_HF_CACHE"
  else
    IVS_HF_CACHE="${HF_HOME:-$HOME/.cache/huggingface}"
  fi
fi
export IVS_HF_CACHE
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
  HAS_GEMINI=0
  HAS_FAL=0
  if [[ -n "${GEMINI_API_KEY:-}${GOOGLE_API_KEY:-}" ]] || { [[ -f "$ROOT_DIR/.env" ]] && grep -Eq '^\s*(export\s+)?(GEMINI_API_KEY|GOOGLE_API_KEY)=.+' "$ROOT_DIR/.env"; }; then
    HAS_GEMINI=1
  fi
  if [[ -n "${FAL_KEY:-}" ]] || { [[ -f "$ROOT_DIR/.env" ]] && grep -Eq '^\s*(export\s+)?FAL_KEY=.+' "$ROOT_DIR/.env"; }; then
    HAS_FAL=1
  fi

  if [[ "$HAS_GEMINI" -eq 1 ]]; then
    AGENT_SUMMARY="Mode A: Gemini 3.5 Flash-Lite | Mode B Keyframes: Nano Banana 2 Lite (gemini-3.1-flash-lite-image)"
  else
    AGENT_SUMMARY="Local GPU (cuda:4 Qwen2.5-Coder-7B, cuda:5 FLUX.2-klein-4B)"
  fi

  if [[ "$HAS_FAL" -eq 1 ]]; then
    VIDEO_SUMMARY="fal.ai Cloud (Wan 2.2 V2V 480p / Kling Pro V2V + LTX-2.5 Fast I2V)"
  else
    VIDEO_SUMMARY="Local GPU (cuda:6 Wan2.1-VACE-1.3B)"
  fi

  echo "Starting Interactive Video Studio:"
  echo "  • Agent & Keyframes : ${AGENT_SUMMARY}"
  echo "  • V2V & I2V Render  : ${VIDEO_SUMMARY}"
  echo "  • HF cache: ${IVS_HF_CACHE} | URL: http://localhost:${PORT}"
fi

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR"
exec "$PYTHON_BIN" -m uvicorn backend.main:app --host "$HOST" --port "$PORT"
