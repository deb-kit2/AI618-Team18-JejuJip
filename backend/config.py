"""Application configuration, .env loading, filesystem paths, GPU allocation, and model settings."""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
LEGACY_DEMO_DIR = ROOT_DIR / "InteractiveVideoStudio"
LEGACY_ASSETS_DIR = LEGACY_DEMO_DIR / "assets"


def load_dotenv_file(env_path: Path | None = None) -> dict[str, str]:
    """Load KEY=VALUE pairs from a gitignored `.env` file without overriding existing shell env vars."""
    path = env_path or (ROOT_DIR / ".env")
    loaded: dict[str, str] = {}
    if not path.exists():
        return loaded
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key and val:
            os.environ.setdefault(key, val)
            loaded[key] = os.environ[key]
    return loaded


# Load `.env` once before reading config settings
load_dotenv_file()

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

# Gemini API model IDs (Flash-Lite + Nano Banana 2 Lite for fastest/cheapest cloud generation)
GEMINI_MODEL = os.environ.get("IVS_GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_IMAGE_MODEL = os.environ.get("IVS_GEMINI_IMAGE_MODEL", "gemini-3.1-flash-lite-image")

# fal.ai Video API endpoints, 480p budget defaults & cost safeguard (requires FAL_KEY in .env or shell)
FAL_KEY = os.environ.get("FAL_KEY", "")
FAL_WAN_V2V_ENDPOINT = os.environ.get("IVS_FAL_WAN_V2V_ENDPOINT", "fal-ai/wan/v2.2-a14b/video-to-video")
FAL_WAN_V2V_RESOLUTION = os.environ.get("IVS_FAL_V2V_RESOLUTION", "480p")
FAL_KLING_V2V_ENDPOINT = os.environ.get("IVS_FAL_KLING_V2V_ENDPOINT", "fal-ai/kling-video/o3/pro/video-to-video/edit")
FAL_LTX_FAST_ENDPOINT = os.environ.get("IVS_FAL_LTX_FAST_ENDPOINT", "lightricks/ltx-2.5/image-to-video/fast")
FAL_LTX_PRO_ENDPOINT = os.environ.get("IVS_FAL_LTX_PRO_ENDPOINT", "lightricks/ltx-2.5/image-to-video/pro")
FAL_LTX_RESOLUTION = os.environ.get("IVS_FAL_I2V_RESOLUTION", "720p")  # Lowest enum supported by LTX-2.5 (output transcoded to 480p)
FAL_MAX_I2V_SEGMENTS = int(os.environ.get("IVS_FAL_MAX_I2V_SEGMENTS", "3"))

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

# Optional API keys for external providers
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GOOGLE_API_KEY", "")

# Default provider selections:
# - If IVS_USE_MOCK=1 -> all mock
# - Else GEMINI_API_KEY activates Gemini Flash-Lite (`gemini-3.5-flash-lite`) for Mode A Motion Agent
#   and Nano Banana 2 Lite (`gemini-3.1-flash-lite-image`) for Mode B Keyframe Gen/Edit.
# - FAL_KEY activates fal.ai (Wan 2.2 V2V at 480p + LTX-2.5 Fast Multi-Keyframe I2V); unconfigured slots
#   fall back to local GPU models (all hot-swappable in the ⚙ modal).
_use_mock = os.environ.get("IVS_USE_MOCK", "0").lower() in ("1", "true", "yes")
_has_gemini = bool(GEMINI_API_KEY)
_has_fal = bool(FAL_KEY)
DEFAULT_MOTION_AGENT = os.environ.get(
    "IVS_MOTION_AGENT",
    "mock" if _use_mock else ("gemini" if _has_gemini else "qwen_local"),
)
DEFAULT_KEYFRAME_PROVIDER = os.environ.get(
    "IVS_KEYFRAME_PROVIDER",
    "mock" if _use_mock else ("gemini_image" if _has_gemini else "flux2_klein"),
)
DEFAULT_V2V_PROVIDER = os.environ.get(
    "IVS_V2V_PROVIDER",
    "mock" if _use_mock else ("fal_wan_v2v" if _has_fal else "wan_vace_v2v"),
)
DEFAULT_I2V_PROVIDER = os.environ.get(
    "IVS_I2V_PROVIDER",
    "mock" if _use_mock else ("fal_ltx25_i2v" if _has_fal else "wan_vace_i2v"),
)

# Safety & media limits
MAX_UPLOAD_MB = 100
DEFAULT_MOTION_FPS = 20
DEFAULT_KEYFRAME_FPS = 20


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HF_CACHE_DIR.mkdir(parents=True, exist_ok=True)
