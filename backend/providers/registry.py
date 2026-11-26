"""Runtime registry of pluggable AI providers across all 4 studio slots."""

from __future__ import annotations

from typing import Any

from backend import config
from backend.providers.base import (
    I2VProvider,
    KeyframeImageProvider,
    MotionAgentProvider,
    V2VProvider,
)
from backend.providers.llm_motion import (
    AnthropicMotionAgentProvider,
    GeminiMotionAgentProvider,
    OpenAIMotionAgentProvider,
)
from backend.providers.mock_keyframe import MockKeyframeImageProvider
from backend.providers.mock_motion import MockMotionAgentProvider
from backend.providers.mock_video import MockI2VProvider, MockV2VProvider
from backend.providers.stubs import (
    FluxKontextKeyframeStub,
    KlingV2VStub,
    LocalControlNetV2VStub,
    LocalLTX25I2VStub,
)
from backend.schemas import ProviderInfo


class ProviderRegistry:
    def __init__(self) -> None:
        self.slots: dict[str, dict[str, Any]] = {
            "motion_agent": {
                "mock": MockMotionAgentProvider(),
                "anthropic": AnthropicMotionAgentProvider(),
                "openai": OpenAIMotionAgentProvider(),
                "gemini": GeminiMotionAgentProvider(),
            },
            "keyframe_image": {
                "mock": MockKeyframeImageProvider(),
                "flux_kontext": FluxKontextKeyframeStub(),
            },
            "v2v": {
                "mock": MockV2VProvider(),
                "kling_v2v": KlingV2VStub(),
                "local_v2v": LocalControlNetV2VStub(),
            },
            "i2v": {
                "mock": MockI2VProvider(),
                "ltx25_local": LocalLTX25I2VStub(),
            },
        }
        self.active: dict[str, str] = {
            "motion_agent": config.DEFAULT_MOTION_AGENT,
            "keyframe_image": config.DEFAULT_KEYFRAME_PROVIDER,
            "v2v": config.DEFAULT_V2V_PROVIDER,
            "i2v": config.DEFAULT_I2V_PROVIDER,
        }

    def _is_available(self, prov: Any) -> bool:
        if hasattr(prov, "available"):
            return bool(prov.available)
        return prov.meta.is_available()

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
                        note=prov.meta.note,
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
            note=prov.meta.note,
        )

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
