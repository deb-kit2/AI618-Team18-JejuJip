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
  HAS_GEMINI=0
  HAS_FAL=0
  if [[ -n "${GEMINI_API_KEY:-}${GOOGLE_API_KEY:-}" ]] || { [[ -f "$ROOT_DIR/.env" ]] && grep -Eq '^\s*(export\s+)?(GEMINI_API_KEY|GOOGLE_API_KEY)=.+' "$ROOT_DIR/.env"; }; then
    HAS_GEMINI=1
  fi
  if [[ -n "${FAL_KEY:-}" ]] || { [[ -f "$ROOT_DIR/.env" ]] && grep -Eq '^\s*(export\s+)?FAL_KEY=.+' "$ROOT_DIR/.env"; }; then
    HAS_FAL=1
  fi

  if [[ "$HAS_GEMINI" -eq 1 ]]; then
    AGENT_SUMMARY="Mode A: Gemini Flash-Lite (API) | Mode B Keyframes: Local FLUX.2-klein-4B (cuda:5; Gemini Image available in ⚙)"
  else
    AGENT_SUMMARY="Local GPU (cuda:4 Qwen2.5-Coder-7B, cuda:5 FLUX.2-klein-4B)"
  fi

  if [[ "$HAS_FAL" -eq 1 ]]; then
    VIDEO_SUMMARY="fal.ai Cloud (Wan 2.2 V2V / Kling Pro V2V + LTX-2.5 I2V)"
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
