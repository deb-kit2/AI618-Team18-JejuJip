"""Provider discovery and hot-swapping routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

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
