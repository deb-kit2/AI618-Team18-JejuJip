"""Abstract provider interfaces for pluggable AI model backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from backend.schemas import KeyframeItem, MotionSceneState

ProgressCallback = Callable[[float, str, str], None]


@dataclass
class ProviderMeta:
    id: str
    label: str
    kind: str  # "local_mock" | "api" | "local_gpu"
    note: str = ""

    def is_available(self) -> bool:
        return True


class MotionAgentProvider(ABC):
    meta: ProviderMeta

    @abstractmethod
    async def generate_or_edit_scene(
        self,
        prompt: str,
        current_scene: MotionSceneState,
        action: str = "edit",
        selected_layer_id: str | None = None,
    ) -> tuple[MotionSceneState, str]:
        """Return (updated_scene, concise_human_summary)."""


class KeyframeImageProvider(ABC):
    meta: ProviderMeta

    @abstractmethod
    async def update_keyframe(
        self,
        frame: KeyframeItem,
        source_path: Path,
        output_path: Path,
        prev_path: Path | None,
        next_path: Path | None,
        prompt: str,
        keep_identity: bool,
        region: dict[str, Any] | None,
        region_edits: list[str],
        is_inbetween: bool,
        width: int,
        height: int,
    ) -> str:
        """Write updated/generated keyframe image to output_path. Return summary."""

    @abstractmethod
    async def generate_storyboard_frame(
        self,
        output_path: Path,
        story_prompt: str,
        frame_index: int,
        total_frames: int,
        scene_title: str,
        scene_prompt: str,
        width: int,
        height: int,
    ) -> None:
        """Generate a single storyboard keyframe from scratch."""


class V2VProvider(ABC):
    meta: ProviderMeta

    @abstractmethod
    async def render_v2v(
        self,
        input_video_path: Path,
        output_mp4_path: Path,
        prompt: str,
        structure_strength: float,
        seed: int,
        scene: MotionSceneState,
        on_progress: ProgressCallback,
        quality: str = "fast",
    ) -> dict[str, Any]:
        """Transform editable motion clip into realistic video."""


class I2VProvider(ABC):
    meta: ProviderMeta

    @abstractmethod
    async def render_i2v(
        self,
        frames: list[tuple[KeyframeItem, Path]],
        output_mp4_path: Path,
        dur: float,
        fps: int,
        width: int,
        height: int,
        seed: int,
        on_progress: ProgressCallback,
        quality: str = "fast",
    ) -> dict[str, Any]:
        """Synthesize realistic video conditioned on realistic keyframes + time anchors."""
