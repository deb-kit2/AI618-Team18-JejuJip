"""Application configuration, filesystem paths, GPU allocation, and environment settings."""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
LEGACY_DEMO_DIR = ROOT_DIR / "InteractiveVideoStudio"
LEGACY_ASSETS_DIR = LEGACY_DEMO_DIR / "assets"

DATA_DIR = Path(os.environ.get("IVS_DATA_DIR", str(ROOT_DIR / "data"))).resolve()
PROJECTS_DIR = DATA_DIR / "projects"

# Local HuggingFace cache directory (dedicated PretrainedPool on this server)
HF_CACHE_DIR = Path(os.environ.get("IVS_HF_CACHE", "/home/deb-kit2/PretrainedPool")).resolve()
os.environ.setdefault("HF_HOME", str(HF_CACHE_DIR))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(HF_CACHE_DIR / "hub"))

# Local GPU model IDs & dedicated RTX A6000 assignments (GPUs 4-7 reserved for this project)
LOCAL_LLM_MODEL = os.environ.get("IVS_LOCAL_LLM_MODEL", "Qwen/Qwen2.5-Coder-7B-Instruct")
LOCAL_LLM_DEVICE = os.environ.get("IVS_LOCAL_LLM_DEVICE", "cuda:4")

LOCAL_FLUX_MODEL = os.environ.get("IVS_LOCAL_FLUX_MODEL", "black-forest-labs/FLUX.2-klein-4B")
LOCAL_FLUX_DEVICE = os.environ.get("IVS_LOCAL_FLUX_DEVICE", "cuda:5")

LOCAL_VACE_MODEL = os.environ.get("IVS_LOCAL_VACE_MODEL", "Wan-AI/Wan2.1-VACE-1.3B-diffusers")
LOCAL_VACE_DEVICE = os.environ.get("IVS_LOCAL_VACE_DEVICE", "cuda:6")

# Inference step budgets & speed/quality presets (tuned for interactive RTX A6000 editing)
FLUX_STEPS = int(os.environ.get("IVS_FLUX_STEPS", "4"))
DEFAULT_RENDER_QUALITY = os.environ.get("IVS_RENDER_QUALITY", "fast")

VACE_PRESETS: dict[str, dict] = {
    "fast": {
        "label": "Fast draft",
        "landscape": (576, 320),
        "portrait": (320, 576),
        "square": (416, 416),
        "fps": 12,
        "steps": int(os.environ.get("IVS_VACE_FAST_STEPS", "15")),
        "max_chunk_frames": 61,
    },
    "balanced": {
        "label": "Balanced",
        "landscape": (640, 368),
        "portrait": (368, 640),
        "square": (448, 448),
        "fps": 16,
        "steps": int(os.environ.get("IVS_VACE_BALANCED_STEPS", "16")),
        "max_chunk_frames": 81,
    },
    "quality": {
        "label": "High quality",
        "landscape": (832, 480),
        "portrait": (480, 832),
        "square": (512, 512),
        "fps": 16,
        "steps": int(os.environ.get("IVS_VACE_QUALITY_STEPS", "25")),
        "max_chunk_frames": 81,
    },
}

# Default provider selections: use local GPU stack by default unless IVS_USE_MOCK=1
_use_mock = os.environ.get("IVS_USE_MOCK", "0").lower() in ("1", "true", "yes")
DEFAULT_MOTION_AGENT = os.environ.get("IVS_MOTION_AGENT", "mock" if _use_mock else "qwen_local")
DEFAULT_KEYFRAME_PROVIDER = os.environ.get("IVS_KEYFRAME_PROVIDER", "mock" if _use_mock else "flux2_klein")
DEFAULT_V2V_PROVIDER = os.environ.get("IVS_V2V_PROVIDER", "mock" if _use_mock else "wan_vace_v2v")
DEFAULT_I2V_PROVIDER = os.environ.get("IVS_I2V_PROVIDER", "mock" if _use_mock else "wan_vace_i2v")

# Optional API keys for external providers
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GOOGLE_API_KEY", "")

# Safety & media limits
MAX_UPLOAD_MB = 100
DEFAULT_MOTION_FPS = 20
DEFAULT_KEYFRAME_FPS = 20


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HF_CACHE_DIR.mkdir(parents=True, exist_ok=True)
