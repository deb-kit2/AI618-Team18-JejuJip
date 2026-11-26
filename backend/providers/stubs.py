"""Cleanly typed stubs for upcoming GPU/API video & image models.

Each class implements the exact provider contract so swapping in LTX-2.5 (local GPU),
Kling / ControlNet V2V, or Flux-Kontext / GPT-Image keyframe editing requires editing
only its corresponding method body.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.providers.base import (
    I2VProvider,
    KeyframeImageProvider,
    ProgressCallback,
    ProviderMeta,
    V2VProvider,
)
from backend.schemas import KeyframeItem, MotionSceneState


class LocalLTX25I2VStub(I2VProvider):
    meta = ProviderMeta(
        id="ltx25_local",
        label="LTX-2.5 Multi-Keyframe I2V (Local GPU)",
        kind="local_gpu",
        note="Ready to wire on your 8× RTX A6000 GPUs once checkpoint path is chosen.",
    )
    available = False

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
        raise NotImplementedError("LTX-2.5 checkpoint not configured yet. Switch to 'mock' or configure LTX weights.")


class KlingV2VStub(V2VProvider):
    meta = ProviderMeta(
        id="kling_v2v",
        label="Kling / Higgsfield V2V (API)",
        kind="api",
        note="Ready to wire once V2V API credentials/endpoint are chosen.",
    )
    available = False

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
        raise NotImplementedError("Kling V2V API not configured yet. Switch to 'mock' or wire API credentials.")


class LocalControlNetV2VStub(V2VProvider):
    meta = ProviderMeta(
        id="local_v2v",
        label="Open-Source V2V Diffusion (Local GPU)",
        kind="local_gpu",
        note="Ready to wire on your 8× RTX A6000 GPUs (e.g., Wan2.1/CogVideoX/VACE).",
    )
    available = False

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
        raise NotImplementedError("Local V2V model not configured yet. Switch to 'mock' or select a checkpoint.")


class FluxKontextKeyframeStub(KeyframeImageProvider):
    meta = ProviderMeta(
        id="flux_kontext",
        label="Flux Kontext / GPT-Image Keyframe Editor",
        kind="local_gpu",
        note="Ready to wire for realistic subject move, inpainting, and identity-preserving frame editing.",
    )
    available = False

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
        raise NotImplementedError("Flux Kontext / GPT-Image provider not configured yet.")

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
        raise NotImplementedError("Flux Kontext / GPT-Image provider not configured yet.")
