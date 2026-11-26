"""Provider discovery, hot-swapping, and GPU preload routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from backend import config
from backend.providers.registry import registry
from backend.schemas import ProviderInfo, SetProviderRequest

router = APIRouter(prefix="/api/providers", tags=["providers"])


@router.get("", response_model=list[ProviderInfo])
async def get_providers() -> list[ProviderInfo]:
    return registry.list_providers()


@router.put("", response_model=ProviderInfo)
async def set_provider(req: SetProviderRequest) -> ProviderInfo:
    try:
        return registry.set_active(req.slot, req.provider_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/preload")
async def preload_providers() -> dict:
    """Download (if needed) and load all active local GPU models onto their assigned CUDA devices."""
    loaded = await registry.preload_active_gpu_models()
    return {
        "loaded": loaded,
        "cache_dir": str(config.HF_CACHE_DIR),
        "devices": {
            "motion_agent": config.LOCAL_LLM_DEVICE,
            "keyframe_image": config.LOCAL_FLUX_DEVICE,
            "v2v_i2v": config.LOCAL_VACE_DEVICE,
        },
    }
