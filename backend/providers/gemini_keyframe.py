"""Cloud Mode B Keyframe Generator & Editor powered by Google Gemini Image (google-genai SDK).

Uses the same GEMINI_API_KEY as Mode A's Motion Agent and preserves strict spatial locality
for region edits and subject repositioning via soft-feathered compositing.
"""

from __future__ import annotations

import asyncio
import io
import os
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from backend import config
from backend.media import load_rgb_resized
from backend.providers.base import KeyframeImageProvider, ProviderMeta
from backend.providers.local_flux import _build_reposition_guide, _describe_region, _soft_box_mask
from backend.schemas import KeyframeItem

GEMINI_IMAGE_FALLBACKS = [
    "gemini-nano-banana-3",
    "gemini-3.1-flash-lite-image",
    "gemini-3.1-flash-image",
    "gemini-nano-banana-2.1",
    "gemini-2.5-flash-image",
]


def _closest_aspect_ratio(width: int, height: int) -> str:
    ar = width / max(1, height)
    choices = [
        ("16:9", 16 / 9),
        ("9:16", 9 / 16),
        ("1:1", 1.0),
        ("4:3", 4 / 3),
        ("3:4", 3 / 4),
        ("3:2", 3 / 2),
        ("2:3", 2 / 3),
    ]
    return min(choices, key=lambda pair: abs(pair[1] - ar))[0]


def _extract_image_from_response(resp: Any) -> Image.Image:
    """Extract the first returned PIL image from a google-genai GenerateContentResponse."""
    candidates = getattr(resp, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            if inline is not None and getattr(inline, "data", None):
                raw = inline.data
                if isinstance(raw, (bytes, bytearray)):
                    return Image.open(io.BytesIO(raw)).convert("RGB")
                if isinstance(raw, str):
                    import base64

                    return Image.open(io.BytesIO(base64.b64decode(raw))).convert("RGB")
    # Also support direct `.parts` helper on newer google-genai responses
    for part in getattr(resp, "parts", None) or []:
        if hasattr(part, "as_image"):
            try:
                im = part.as_image()
                if im is not None:
                    return im.convert("RGB")
            except Exception:
                pass
    raise RuntimeError("Gemini response did not include an output image")


class GeminiKeyframeImageProvider(KeyframeImageProvider):
    meta = ProviderMeta(
        id="gemini_image",
        label="Nano Banana 3 · Gemini Image (API)",
        kind="api",
        note=f"Model: {config.GEMINI_IMAGE_MODEL} · set GEMINI_API_KEY in .env. Cloud T2I, localized region edit, subject move & in-betweens.",
    )

    def __init__(self, model: str | None = None) -> None:
        self._explicit_model = model
        self._resolved_model: str | None = None

    @property
    def available(self) -> bool:
        return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))

    def _model_candidates(self) -> list[str]:
        primary = self._explicit_model or os.environ.get("IVS_GEMINI_IMAGE_MODEL") or config.GEMINI_IMAGE_MODEL
        ordered = [self._resolved_model, primary, *GEMINI_IMAGE_FALLBACKS]
        seen: set[str] = set()
        out: list[str] = []
        for m in ordered:
            if m and m not in seen:
                seen.add(m)
                out.append(m)
        return out

    def _generate_image_sync(self, contents: list[Any], aspect_ratio: str) -> Image.Image:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured. Add it to .env or export GEMINI_API_KEY.")

        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        cfg = types.GenerateContentConfig(
            response_modalities=["IMAGE", "TEXT"],
            image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
        )

        last_err: Exception | None = None
        for model_name in self._model_candidates():
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=cfg,
                )
                img = _extract_image_from_response(resp)
                self._resolved_model = model_name
                return img
            except Exception as exc:
                msg = str(exc).lower()
                if "404" in msg or "not found" in msg or "not_found" in msg or "deprecated" in msg:
                    last_err = exc
                    continue
                if "429" in msg and ("limit: 0" in msg or "free_tier" in msg or "freetier" in msg):
                    raise RuntimeError(
                        f"Gemini Image ({model_name}) has 0 free-tier quota on this API key. "
                        "Use Local FLUX.2-klein-4B (cuda:5, ~2s, free) in the ⚙ Providers modal, "
                        "or enable billing in Google AI Studio."
                    ) from exc
                raise
        raise RuntimeError(f"No configured Gemini image model succeeded: {last_err}")

    def _update_sync(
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
        output_path.parent.mkdir(parents=True, exist_ok=True)
        aspect = _closest_aspect_ratio(width, height)
        ops: list[str] = []
        src_rgb: np.ndarray | None = None
        has_move = bool(region and region.get("o"))
        has_region_edit = bool(region and region_edits)

        contents: list[Any] = []
        if is_inbetween and prev_path and next_path and prev_path.exists() and next_path.exists():
            im_prev = Image.fromarray(load_rgb_resized(prev_path, width, height))
            im_next = Image.fromarray(load_rgb_resized(next_path, width, height))
            instruction = (
                f"Generate a single seamless photorealistic midpoint video keyframe halfway between Image 1 and Image 2. "
                f"{prompt}. Maintain identical character faces, clothing, camera framing, and lighting."
            )
            contents = [instruction, im_prev, im_next]
            ops.append("multi-reference in-between generated")
        else:
            src_rgb = load_rgb_resized(source_path, width, height)
            if has_move:
                src_pil = _build_reposition_guide(src_rgb, region)  # type: ignore[arg-type]
                ops.append("subject repositioned & harmonized")
            else:
                src_pil = Image.fromarray(src_rgb)

            instructions: list[str] = []
            if has_move and region:
                new_loc = _describe_region(region)
                old_loc = _describe_region({"x": region["o"]["x"], "y": region["o"]["y"], "w": region["w"], "h": region["h"]})
                instructions.append(
                    f"Edit this image to seamlessly blend the relocated subject in the {new_loc} area with matching lighting and natural shadows, "
                    f"and keep the vacated {old_loc} area cleanly filled with background and NO duplicate copy of the subject."
                )
            if has_region_edit and region:
                loc = _describe_region(region)
                instructions.append(
                    f"Modify ONLY the subject inside the {loc} region of this image to: {', '.join(region_edits)}. "
                    f"Keep every other person, garment, and background element completely identical."
                )
                ops.append(f"{len(region_edits)} localized region edit(s)")
            if prompt and not (has_region_edit and not has_move):
                instructions.append(f"Scene description: {prompt}.")
            if keep_identity:
                instructions.append("Preserve exact character identities, camera framing, and cinematic color grading.")

            full_instruction = " ".join(instructions) or "Refine this cinematic keyframe while preserving exact composition and lighting."
            contents = [full_instruction, src_pil]

            if (
                keep_identity
                and not has_move
                and not has_region_edit
                and prev_path
                and prev_path.exists()
                and prev_path != source_path
            ):
                contents.append(Image.fromarray(load_rgb_resized(prev_path, width, height)))

        result = self._generate_image_sync(contents, aspect_ratio=aspect)
        result = result.resize((width, height), Image.Resampling.LANCZOS)

        # Preserve untouched pixels via soft-feathered compositing for localized edits & moves
        if not is_inbetween and src_rgb is not None and region and (has_region_edit or has_move):
            res_rgb = np.array(result, dtype=np.float32)
            orig_f = src_rgb.astype(np.float32)
            mask = _soft_box_mask(height, width, region["x"], region["y"], region["w"], region["h"], expand=0.20)
            if has_move and region.get("o"):
                old_mask = _soft_box_mask(height, width, region["o"]["x"], region["o"]["y"], region["w"], region["h"], expand=0.25)
                mask = np.maximum(mask, old_mask)
            comp = np.clip(res_rgb * mask + orig_f * (1.0 - mask), 0, 255).astype(np.uint8)
            result = Image.fromarray(comp)

        result.convert("RGB").save(output_path, format="JPEG", quality=92, optimize=True)
        model_tag = self._resolved_model or config.GEMINI_IMAGE_MODEL
        return f"Gemini ({model_tag}): " + (", ".join(ops) if ops else "keyframe edited")

    def _generate_storyboard_sync(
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
        output_path.parent.mkdir(parents=True, exist_ok=True)
        aspect = _closest_aspect_ratio(width, height)
        full_prompt = (
            f"Generate a photorealistic cinematic 35mm film still for shot {frame_index + 1} of {total_frames} "
            f"({scene_title}): {scene_prompt}. Consistent art direction and characters for the story: {story_prompt}. "
            f"No text, captions, watermarks, or split panels."
        )
        result = self._generate_image_sync([full_prompt], aspect_ratio=aspect)
        result = result.resize((width, height), Image.Resampling.LANCZOS)
        result.convert("RGB").save(output_path, format="JPEG", quality=92, optimize=True)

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
        return await asyncio.to_thread(
            self._update_sync,
            frame,
            source_path,
            output_path,
            prev_path,
            next_path,
            prompt,
            keep_identity,
            region,
            region_edits,
            is_inbetween,
            width,
            height,
        )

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
        await asyncio.to_thread(
            self._generate_storyboard_sync,
            output_path,
            story_prompt,
            frame_index,
            total_frames,
            scene_title,
            scene_prompt,
            width,
            height,
        )
