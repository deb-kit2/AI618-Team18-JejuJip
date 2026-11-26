"""Runtime registry of pluggable AI providers across all 4 studio slots."""

from __future__ import annotations

import asyncio
from typing import Any

from backend import config
from backend.providers.base import (
    I2VProvider,
    KeyframeImageProvider,
    MotionAgentProvider,
    V2VProvider,
)
from backend.providers.fal_video import FalKlingV2VProvider, FalLTX25I2VProvider, FalWanV2VProvider
from backend.providers.gemini_keyframe import GeminiKeyframeImageProvider
from backend.providers.llm_motion import (
    AnthropicMotionAgentProvider,
    GeminiMotionAgentProvider,
    OpenAIMotionAgentProvider,
)
from backend.providers.local_flux import Flux2KleinKeyframeProvider, _load_flux, is_loaded as flux_loaded
from backend.providers.local_llm import QwenLocalMotionAgentProvider, _load_llm, is_loaded as llm_loaded
from backend.providers.local_vace import WanVACEI2VProvider, WanVACEV2VProvider, _load_vace, is_loaded as vace_loaded
from backend.providers.mock_keyframe import MockKeyframeImageProvider
from backend.providers.mock_motion import MockMotionAgentProvider
from backend.providers.mock_video import MockI2VProvider, MockV2VProvider
from backend.providers.stubs import LocalLTX25I2VStub
from backend.schemas import ProviderInfo


class ProviderRegistry:
    def __init__(self) -> None:
        self.slots: dict[str, dict[str, Any]] = {
            "motion_agent": {
                "gemini": GeminiMotionAgentProvider(),
                "qwen_local": QwenLocalMotionAgentProvider(),
                "mock": MockMotionAgentProvider(),
                "anthropic": AnthropicMotionAgentProvider(),
                "openai": OpenAIMotionAgentProvider(),
            },
            "keyframe_image": {
                "gemini_image": GeminiKeyframeImageProvider(),
                "flux2_klein": Flux2KleinKeyframeProvider(),
                "mock": MockKeyframeImageProvider(),
            },
            "v2v": {
                "fal_wan_v2v": FalWanV2VProvider(),
                "fal_kling_v2v": FalKlingV2VProvider(),
                "wan_vace_v2v": WanVACEV2VProvider(),
                "mock": MockV2VProvider(),
            },
            "i2v": {
                "fal_ltx25_i2v": FalLTX25I2VProvider(),
                "wan_vace_i2v": WanVACEI2VProvider(),
                "mock": MockI2VProvider(),
                "ltx25_local": LocalLTX25I2VStub(),
            },
        }

        desired = {
            "motion_agent": config.DEFAULT_MOTION_AGENT,
            "keyframe_image": config.DEFAULT_KEYFRAME_PROVIDER,
            "v2v": config.DEFAULT_V2V_PROVIDER,
            "i2v": config.DEFAULT_I2V_PROVIDER,
        }
        self.active: dict[str, str] = {}
        for slot, pid in desired.items():
            if pid in self.slots[slot] and self._is_available(self.slots[slot][pid]):
                self.active[slot] = pid
            else:
                self.active[slot] = "mock"

    def _is_available(self, prov: Any) -> bool:
        if hasattr(prov, "available"):
            return bool(prov.available)
        return prov.meta.is_available()

    def _status_note(self, pid: str, base_note: str) -> str:
        if pid == "qwen_local":
            return f"[{'Loaded in VRAM' if llm_loaded() else 'Lazy-load on first use'}] {base_note}"
        if pid == "flux2_klein":
            return f"[{'Loaded in VRAM' if flux_loaded() else 'Lazy-load on first use'}] {base_note}"
        if pid in ("wan_vace_v2v", "wan_vace_i2v"):
            return f"[{'Loaded in VRAM' if vace_loaded() else 'Lazy-load on first use'}] {base_note}"
        return base_note

    def list_providers(self) -> list[ProviderInfo]:
        out: list[ProviderInfo] = []
        for slot, mapping in self.slots.items():
            active_id = self.active[slot]
            for pid, prov in mapping.items():
                out.append(
                    ProviderInfo(
                        slot=slot,  # type: ignore[arg-type]
                        id=pid,
                        label=prov.meta.label,
                        kind=prov.meta.kind,  # type: ignore[arg-type]
                        available=self._is_available(prov),
                        active=(pid == active_id),
                        note=self._status_note(pid, prov.meta.note),
                    )
                )
        return out

    def set_active(self, slot: str, provider_id: str) -> ProviderInfo:
        if slot not in self.slots:
            raise KeyError(f"Unknown provider slot: {slot}")
        if provider_id not in self.slots[slot]:
            raise KeyError(f"Unknown provider '{provider_id}' for slot '{slot}'")
        prov = self.slots[slot][provider_id]
        if not self._is_available(prov):
            raise ValueError(f"Provider '{provider_id}' is not currently available: {prov.meta.note}")
        self.active[slot] = provider_id
        return ProviderInfo(
            slot=slot,  # type: ignore[arg-type]
            id=provider_id,
            label=prov.meta.label,
            kind=prov.meta.kind,  # type: ignore[arg-type]
            available=True,
            active=True,
            note=self._status_note(provider_id, prov.meta.note),
        )

    async def preload_active_gpu_models(self) -> dict[str, str]:
        loaded: dict[str, str] = {}
        tasks = []
        if self.active["motion_agent"] == "qwen_local":
            tasks.append(("qwen_local", asyncio.to_thread(_load_llm)))
        if self.active["keyframe_image"] == "flux2_klein":
            tasks.append(("flux2_klein", asyncio.to_thread(_load_flux)))
        if self.active["v2v"] == "wan_vace_v2v" or self.active["i2v"] == "wan_vace_i2v":
            tasks.append(("wan_vace", asyncio.to_thread(_load_vace)))

        for name, coro in tasks:
            await coro
            loaded[name] = "loaded"
        return loaded

    def get_motion_agent(self, override: str | None = None) -> MotionAgentProvider:
        pid = override or self.active["motion_agent"]
        return self.slots["motion_agent"][pid]

    def get_keyframe_image(self, override: str | None = None) -> KeyframeImageProvider:
        pid = override or self.active["keyframe_image"]
        return self.slots["keyframe_image"][pid]

    def get_v2v(self, override: str | None = None) -> V2VProvider:
        pid = override or self.active["v2v"]
        return self.slots["v2v"][pid]

    def get_i2v(self, override: str | None = None) -> I2VProvider:
        pid = override or self.active["i2v"]
        return self.slots["i2v"][pid]


registry = ProviderRegistry()
