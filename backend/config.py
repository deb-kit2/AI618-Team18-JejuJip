"""Application configuration, filesystem paths, and environment settings."""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
LEGACY_DEMO_DIR = ROOT_DIR / "InteractiveVideoStudio"
LEGACY_ASSETS_DIR = LEGACY_DEMO_DIR / "assets"

DATA_DIR = Path(os.environ.get("IVS_DATA_DIR", str(ROOT_DIR / "data"))).resolve()
PROJECTS_DIR = DATA_DIR / "projects"

# Default provider selections (can be changed at runtime via /api/providers or env vars)
DEFAULT_MOTION_AGENT = os.environ.get("IVS_MOTION_AGENT", "mock")
DEFAULT_KEYFRAME_PROVIDER = os.environ.get("IVS_KEYFRAME_PROVIDER", "mock")
DEFAULT_V2V_PROVIDER = os.environ.get("IVS_V2V_PROVIDER", "mock")
DEFAULT_I2V_PROVIDER = os.environ.get("IVS_I2V_PROVIDER", "mock")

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
