"""Local GPU Keyframe Generator & Editor powered by FLUX.2 [klein] 4B on dedicated CUDA device.

Tuned for clean spatial locality:
- Region edits composite FLUX.2-klein output inside a soft-feathered region mask so untouched
  subjects and backgrounds never bleed or drift.
- Subject moves erase the original position cleanly via dilated Telea inpainting, feather-blend
  a soft guide at the new location (without passing conflicting sibling frames), and harmonize
  strictly across the source+target union mask.
- Multi-reference in-betweening conditions directly on [prev_frame, next_frame].
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
from PIL import Image

from backend import config
from backend.media import load_rgb_resized
from backend.providers.base import KeyframeImageProvider, ProviderMeta
from backend.schemas import KeyframeItem

_LOCK = threading.Lock()
_PIPE: Any = None


def _round_mult(n: int, m: int = 16) -> int:
    return max(m * 4, int(round(n / m)) * m)


def _describe_region(r: dict[str, Any]) -> str:
    cx = float(r.get("x", 50)) + float(r.get("w", 10)) / 2.0
    cy = float(r.get("y", 50)) + float(r.get("h", 10)) / 2.0
    horiz = "left" if cx < 35 else "right" if cx > 65 else "center"
    vert = "upper" if cy < 35 else "lower" if cy > 65 else "middle"
    return f"{vert}-{horiz}"


def _soft_box_mask(h: int, w: int, x_pct: float, y_pct: float, w_pct: float, h_pct: float, expand: float = 0.22) -> np.ndarray:
    """Create a smooth feathered float32 mask in [0, 1] around a percentage bounding box."""
    bx = x_pct / 100.0 * w
    by = y_pct / 100.0 * h
    bw = w_pct / 100.0 * w
    bh = h_pct / 100.0 * h
    mx = bw * expand
    my = bh * expand

    x0 = int(np.clip(bx - mx, 0, w - 1))
    y0 = int(np.clip(by - my, 0, h - 1))
    x1 = int(np.clip(bx + bw + mx, x0 + 2, w))
    y1 = int(np.clip(by + bh + my, y0 + 2, h))

    mask = np.zeros((h, w), dtype=np.float32)
    mask[y0:y1, x0:x1] = 1.0
    blur_r = max(11, int(min(bw, bh) * 0.28) | 1)
    mask = cv2.GaussianBlur(mask, (blur_r, blur_r), 0)
    if mask.max() > 1e-5:
        mask = np.clip(mask / mask.max(), 0.0, 1.0)
    return mask[..., None]


def _elliptical_feather(rw: int, rh: int) -> np.ndarray:
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    nx = (xx / max(1, rw - 1) - 0.5) * 2.0
    ny = (yy / max(1, rh - 1) - 0.5) * 2.0
    # Super-ellipse so subject body stays solid while rectangle corners fade softly
    dist = (np.abs(nx) ** 3.2 + np.abs(ny) ** 3.2) ** (1.0 / 3.2)
    alpha = np.clip((1.08 - dist) / 0.32, 0.0, 1.0)
    return alpha[..., None].astype(np.float32)


def _build_reposition_guide(rgb: np.ndarray, region: dict[str, Any]) -> Image.Image:
    """Erase original subject cleanly via dilated Telea inpainting and soft-blend subject at new position."""
    h, w, _ = rgb.shape
    out = rgb.copy()
    ox = int(np.clip(region["o"]["x"] / 100.0 * w, 0, w - 4))
    oy = int(np.clip(region["o"]["y"] / 100.0 * h, 0, h - 4))
    nx = int(np.clip(region["x"] / 100.0 * w, 0, w - 4))
    ny = int(np.clip(region["y"] / 100.0 * h, 0, h - 4))
    rw = int(np.clip(region["w"] / 100.0 * w, 4, w - max(ox, nx)))
    rh = int(np.clip(region["h"] / 100.0 * h, 4, h - max(oy, ny)))

    if abs(nx - ox) + abs(ny - oy) >= 2 and rw >= 4 and rh >= 4:
        patch = out[oy : oy + rh, ox : ox + rw].copy()
        mask = np.zeros((h, w), dtype=np.uint8)
        pad_x = max(8, int(rw * 0.14))
        pad_y = max(8, int(rh * 0.10))
        mask[max(0, oy - pad_y) : min(h, oy + rh + pad_y), max(0, ox - pad_x) : min(w, ox + rw + pad_x)] = 255
        cleaned = cv2.inpaint(cv2.cvtColor(out, cv2.COLOR_RGB2BGR), mask, 7, cv2.INPAINT_TELEA)
        out = cv2.cvtColor(cleaned, cv2.COLOR_BGR2RGB)

        feath = _elliptical_feather(rw, rh)
        dst = out[ny : ny + rh, nx : nx + rw].astype(np.float32)
        blended = patch.astype(np.float32) * feath + dst * (1.0 - feath)
        out[ny : ny + rh, nx : nx + rw] = np.clip(blended, 0, 255).astype(np.uint8)
    return Image.fromarray(out)


def _load_flux() -> Any:
    global _PIPE
    if _PIPE is not None:
        return _PIPE

    from diffusers import Flux2KleinPipeline

    if torch.cuda.is_available():
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True

    device = config.LOCAL_FLUX_DEVICE if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if device.startswith("cuda") else torch.float32
    pipe = Flux2KleinPipeline.from_pretrained(
        config.LOCAL_FLUX_MODEL,
        dtype=dtype,
        cache_dir=str(config.HF_CACHE_DIR),
    )
    pipe.to(device)
    _PIPE = pipe
    return _PIPE


def is_loaded() -> bool:
    return _PIPE is not None


class Flux2KleinKeyframeProvider(KeyframeImageProvider):
    meta = ProviderMeta(
        id="flux2_klein",
        label=f"FLUX.2 [klein] 4B (Local {config.LOCAL_FLUX_DEVICE})",
        kind="local_gpu",
        note=f"{config.LOCAL_FLUX_MODEL} · ~1.5–3s unified T2I, localized masked edit & multi-ref in-between on {config.LOCAL_FLUX_DEVICE}.",
    )

    @property
    def available(self) -> bool:
        return torch.cuda.is_available()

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
        gen_w = _round_mult(min(width, 960), 16)
        gen_h = _round_mult(min(height, 960), 16)

        with _LOCK:
            pipe = _load_flux()
            device = pipe._execution_device
            seed = (abs(hash(frame.id)) + frame.version * 7919) & 0x7FFFFFFF
            gen = torch.Generator(device=device).manual_seed(seed)

            ops: list[str] = []
            cond_images: list[Image.Image] = []
            src_rgb: np.ndarray | None = None
            has_move = bool(region and region.get("o"))
            has_region_edit = bool(region and region_edits)

            if is_inbetween and prev_path and next_path and prev_path.exists() and next_path.exists():
                im_prev = Image.fromarray(load_rgb_resized(prev_path, gen_w, gen_h))
                im_next = Image.fromarray(load_rgb_resized(next_path, gen_w, gen_h))
                cond_images = [im_prev, im_next]
                full_prompt = (
                    f"A seamless photorealistic midpoint video keyframe halfway between image 1 and image 2. "
                    f"{prompt}. Keep exact character identities, clothing, lighting, and background consistent."
                )
                ops.append("multi-reference in-between generated")
            else:
                src_rgb = load_rgb_resized(source_path, gen_w, gen_h)
                if has_move:
                    src_pil = _build_reposition_guide(src_rgb, region)  # type: ignore[arg-type]
                    ops.append("subject repositioned & harmonized")
                else:
                    src_pil = Image.fromarray(src_rgb)
                cond_images.append(src_pil)

                # Only attach sibling reference when NOT doing a spatial move or localized region edit,
                # so the unmodified neighbor never overrides the user's move/recolor intent.
                if (
                    keep_identity
                    and not has_move
                    and not has_region_edit
                    and prev_path
                    and prev_path.exists()
                    and prev_path != source_path
                ):
                    cond_images.append(Image.fromarray(load_rgb_resized(prev_path, gen_w, gen_h)))

                instructions: list[str] = []
                if has_move and region:
                    new_loc = _describe_region(region)
                    old_loc = _describe_region({"x": region["o"]["x"], "y": region["o"]["y"], "w": region["w"], "h": region["h"]})
                    instructions.append(
                        f"Seamlessly blend the relocated subject in the {new_loc} area with matching scene lighting and soft natural shadows, "
                        f"and keep the vacated {old_loc} background clean and empty with NO duplicate copy of the subject."
                    )
                if has_region_edit and region:
                    loc = _describe_region(region)
                    instructions.append(
                        f"Modify ONLY the selected subject in the {loc} area to: {', '.join(region_edits)}. "
                        f"Do NOT change the clothing or colors of any other person or background."
                    )
                    ops.append(f"{len(region_edits)} localized region edit(s)")
                if prompt and not (has_region_edit and not has_move):
                    instructions.append(f"Scene context: {prompt}.")
                if keep_identity:
                    instructions.append("Preserve exact character faces, framing, lighting, and untouched background details.")

                full_prompt = " ".join(instructions) or "Photorealistic cinematic film still, keep composition and lighting."

            with torch.inference_mode():
                result = pipe(
                    image=cond_images,
                    prompt=full_prompt,
                    width=gen_w,
                    height=gen_h,
                    num_inference_steps=config.FLUX_STEPS,
                    guidance_scale=1.0,
                    generator=gen,
                ).images[0]

        # Enforce strict spatial locality via feathered masking for localized edits & subject moves
        if not is_inbetween and src_rgb is not None and region and (has_region_edit or has_move):
            res_rgb = np.array(result.convert("RGB").resize((gen_w, gen_h), Image.Resampling.LANCZOS), dtype=np.float32)
            orig_f = src_rgb.astype(np.float32)
            mask = _soft_box_mask(gen_h, gen_w, region["x"], region["y"], region["w"], region["h"], expand=0.20)
            if has_move and region.get("o"):
                old_mask = _soft_box_mask(gen_h, gen_w, region["o"]["x"], region["o"]["y"], region["w"], region["h"], expand=0.25)
                mask = np.maximum(mask, old_mask)
            comp = np.clip(res_rgb * mask + orig_f * (1.0 - mask), 0, 255).astype(np.uint8)
            result = Image.fromarray(comp)

        if result.size != (width, height):
            result = result.resize((width, height), Image.Resampling.LANCZOS)
        result.convert("RGB").save(output_path, format="JPEG", quality=92, optimize=True)
        return "FLUX.2-klein: " + (", ".join(ops) if ops else "keyframe edited")

    def _generate_sync(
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
        gen_w = _round_mult(min(width, 960), 16)
        gen_h = _round_mult(min(height, 960), 16)

        with _LOCK:
            pipe = _load_flux()
            device = pipe._execution_device
            seed = (abs(hash(story_prompt)) + frame_index * 1013) & 0x7FFFFFFF
            gen = torch.Generator(device=device).manual_seed(seed)
            full_prompt = (
                f"Photorealistic cinematic film still, shot {frame_index + 1} of {total_frames} ({scene_title}): "
                f"{scene_prompt}. Consistent art direction, natural lighting, 35mm cinema lens, no text or subtitles."
            )
            with torch.inference_mode():
                result = pipe(
                    prompt=full_prompt,
                    width=gen_w,
                    height=gen_h,
                    num_inference_steps=config.FLUX_STEPS,
                    guidance_scale=1.0,
                    generator=gen,
                ).images[0]

        if result.size != (width, height):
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
            self._generate_sync,
            output_path,
            story_prompt,
            frame_index,
            total_frames,
            scene_title,
            scene_prompt,
            width,
            height,
        )
