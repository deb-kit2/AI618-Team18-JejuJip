"""Deterministic local Keyframe Image provider using OpenCV + Pillow.

Executes REAL pixel edits when the user repositions a subject, applies region
edits, generates an optical-flow in-between frame, or drafts a new storyboard —
so Mode B is genuinely interactive before plugging in GPT-Image / Flux Kontext.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from backend.media import load_rgb_resized
from backend.providers.base import KeyframeImageProvider, ProviderMeta
from backend.schemas import KeyframeItem

TINT_MAP = {
    "red": (215, 55, 55),
    "crimson": (195, 40, 65),
    "orange": (235, 130, 40),
    "yellow": (240, 200, 55),
    "gold": (225, 180, 65),
    "golden": (225, 180, 65),
    "green": (55, 175, 95),
    "teal": (25, 155, 160),
    "blue": (55, 125, 230),
    "purple": (140, 85, 220),
    "pink": (230, 105, 165),
    "white": (245, 245, 248),
    "black": (28, 32, 38),
}


def _feather_mask(w: int, h: int, pad: int = 10) -> np.ndarray:
    mask = np.ones((h, w), dtype=np.float32)
    p = min(pad, max(1, min(w, h) // 4))
    for i in range(p):
        v = (i + 1) / float(p + 1)
        mask[i, :] *= v
        mask[h - 1 - i, :] *= v
        mask[:, i] *= v
        mask[:, w - 1 - i] *= v
    return mask[..., None]


def _flow_inbetween(img0: np.ndarray, img1: np.ndarray, alpha: float = 0.5) -> np.ndarray:
    """Bidirectional dense optical-flow mid-frame synthesis."""
    g0 = cv2.cvtColor(img0, cv2.COLOR_RGB2GRAY)
    g1 = cv2.cvtColor(img1, cv2.COLOR_RGB2GRAY)
    h, w = g0.shape
    flow_f = cv2.calcOpticalFlowFarneback(g0, g1, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    flow_b = cv2.calcOpticalFlowFarneback(g1, g0, None, 0.5, 3, 15, 3, 5, 1.2, 0)

    grid_x, grid_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    map0_x = grid_x - flow_f[..., 0] * alpha
    map0_y = grid_y - flow_f[..., 1] * alpha
    map1_x = grid_x - flow_b[..., 0] * (1.0 - alpha)
    map1_y = grid_y - flow_b[..., 1] * (1.0 - alpha)

    w0 = cv2.remap(img0, map0_x, map0_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    w1 = cv2.remap(img1, map1_x, map1_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return np.clip(w0.astype(np.float32) * (1.0 - alpha) + w1.astype(np.float32) * alpha, 0, 255).astype(np.uint8)


class MockKeyframeImageProvider(KeyframeImageProvider):
    meta = ProviderMeta(
        id="mock",
        label="Local OpenCV/PIL Keyframe Editor",
        kind="local_mock",
        note="Performs real spatial subject relocation (with Telea inpainting), region recoloring, and optical-flow in-betweening locally.",
    )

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
        output_path.parent.mkdir(parents=True, exist_ok=True)
        ops: list[str] = []

        if is_inbetween and prev_path and next_path and prev_path.exists() and next_path.exists():
            im0 = load_rgb_resized(prev_path, width, height)
            im1 = load_rgb_resized(next_path, width, height)
            rgb = _flow_inbetween(im0, im1, alpha=0.5)
            ops.append("Optical-flow in-between synthesized from neighbors")
        else:
            rgb = load_rgb_resized(source_path, width, height)

        h, w, _ = rgb.shape

        # 1. Real spatial reposition with inpainting of original subject box
        if region and region.get("o"):
            ox = int(np.clip(region["o"]["x"] / 100.0 * w, 0, w - 4))
            oy = int(np.clip(region["o"]["y"] / 100.0 * h, 0, h - 4))
            nx = int(np.clip(region["x"] / 100.0 * w, 0, w - 4))
            ny = int(np.clip(region["y"] / 100.0 * h, 0, h - 4))
            rw = int(np.clip(region["w"] / 100.0 * w, 4, w - max(ox, nx)))
            rh = int(np.clip(region["h"] / 100.0 * h, 4, h - max(oy, ny)))

            if abs(nx - ox) + abs(ny - oy) >= 2 and rw >= 4 and rh >= 4:
                patch = rgb[oy : oy + rh, ox : ox + rw].copy()
                inpaint_mask = np.zeros((h, w), dtype=np.uint8)
                pad = 4
                inpaint_mask[max(0, oy - pad) : min(h, oy + rh + pad), max(0, ox - pad) : min(w, ox + rw + pad)] = 255
                bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                cleaned_bgr = cv2.inpaint(bgr, inpaint_mask, 5, cv2.INPAINT_TELEA)
                rgb = cv2.cvtColor(cleaned_bgr, cv2.COLOR_BGR2RGB)

                feath = _feather_mask(rw, rh, pad=max(6, min(rw, rh) // 7))
                dst_slice = rgb[ny : ny + rh, nx : nx + rw].astype(np.float32)
                blended = patch.astype(np.float32) * feath + dst_slice * (1.0 - feath)
                rgb[ny : ny + rh, nx : nx + rw] = np.clip(blended, 0, 255).astype(np.uint8)
                ops.append("Subject relocated & background inpainted")

        # 2. Localized region edits (color / light / blur cues)
        if region and region_edits:
            rx = int(np.clip(region["x"] / 100.0 * w, 0, w - 4))
            ry = int(np.clip(region["y"] / 100.0 * h, 0, h - 4))
            rw = int(np.clip(region["w"] / 100.0 * w, 4, w - rx))
            rh = int(np.clip(region["h"] / 100.0 * h, 4, h - ry))
            roi = rgb[ry : ry + rh, rx : rx + rw].astype(np.float32)
            combined = " ".join(region_edits).lower()
            feath = _feather_mask(rw, rh, pad=max(8, min(rw, rh) // 6))

            edited = roi.copy()
            matched_tint = None
            for word, color in TINT_MAP.items():
                if re.search(rf"\b{word}\b", combined):
                    matched_tint = np.array(color, dtype=np.float32)
                    break
            if matched_tint is not None:
                # Preserve luminance while shifting hue toward target tint
                lum = (0.299 * roi[..., 0] + 0.587 * roi[..., 1] + 0.114 * roi[..., 2])[..., None] / 255.0
                tinted = matched_tint * (0.45 + 0.95 * lum)
                edited = roi * 0.35 + tinted * 0.65
            elif "dark" in combined or "night" in combined or "shadow" in combined:
                edited = roi * 0.62
            elif "bright" in combined or "glow" in combined or "light" in combined:
                edited = roi * 1.28 + 18.0
            elif "blur" in combined or "soft" in combined:
                edited = cv2.GaussianBlur(roi.astype(np.uint8), (15, 15), 0).astype(np.float32)
            else:
                # Subtle warmth & clarity boost for generic semantic edit
                edited[..., 0] *= 1.12
                edited[..., 1] *= 1.04
                edited[..., 2] *= 0.94

            rgb[ry : ry + rh, rx : rx + rw] = np.clip(edited * feath + roi * (1.0 - feath), 0, 255).astype(np.uint8)
            ops.append(f"Applied {len(region_edits)} region edit(s)")

        # 3. Global lighting/mood prompt adjustment
        plow = (prompt or "").lower()
        if any(w in plow for w in ("sunset", "golden hour", "warm", "amber")):
            arr = rgb.astype(np.float32)
            arr[..., 0] = np.clip(arr[..., 0] * 1.07 + 6, 0, 255)
            arr[..., 2] = np.clip(arr[..., 2] * 0.93, 0, 255)
            rgb = arr.astype(np.uint8)
            ops.append("Applied warm sunset grade")
        elif any(w in plow for w in ("night", "moon", "starlit", "snow", "winter")):
            arr = rgb.astype(np.float32)
            arr[..., 0] = np.clip(arr[..., 0] * 0.92, 0, 255)
            arr[..., 2] = np.clip(arr[..., 2] * 1.08 + 5, 0, 255)
            rgb = arr.astype(np.uint8)
            ops.append("Applied cool atmospheric grade")

        Image.fromarray(rgb).save(output_path, format="JPEG", quality=92, optimize=True)
        return "; ".join(ops) if ops else "Keyframe refreshed with updated prompt metadata"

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
        """Synthesize a clean, realistic-toned atmospheric storyboard keyframe locally."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        u = frame_index / max(1, total_frames - 1)

        # Sky shifts smoothly across the storyboard arc (dawn -> day -> golden hour -> twilight)
        sky_stops = [
            ((19, 30, 58), (74, 102, 148)),
            ((65, 118, 178), (226, 172, 162)),
            ((48, 128, 198), (156, 210, 236)),
            ((196, 102, 68), (246, 196, 116)),
            ((24, 34, 62), (76, 86, 128)),
        ]
        pos = u * (len(sky_stops) - 1)
        i0 = min(len(sky_stops) - 2, int(pos))
        f = pos - i0
        top_c = tuple(int(sky_stops[i0][0][c] * (1 - f) + sky_stops[i0 + 1][0][c] * f) for c in range(3))
        bot_c = tuple(int(sky_stops[i0][1][c] * (1 - f) + sky_stops[i0 + 1][1][c] * f) for c in range(3))

        img = Image.new("RGB", (width, height), top_c)
        px = np.zeros((height, width, 3), dtype=np.uint8)
        y_lin = np.linspace(0, 1, height, dtype=np.float32)[:, None]
        for c in range(3):
            px[:, :, c] = np.clip(top_c[c] * (1 - y_lin) + bot_c[c] * y_lin, 0, 255).astype(np.uint8)
        img = Image.fromarray(px)
        draw = ImageDraw.Draw(img, "RGBA")

        # Sun / moon arc across sky
        sun_x = int(width * (0.18 + 0.64 * u))
        sun_y = int(height * (0.52 - 0.32 * math.sin(u * math.pi)))
        sun_r = max(18, int(min(width, height) * 0.055))
        for k in range(5, 0, -1):
            r = sun_r * (1 + k * 0.65)
            draw.ellipse((sun_x - r, sun_y - r, sun_x + r, sun_y + r), fill=(255, 224, 155, int(30 / k)))
        draw.ellipse((sun_x - sun_r, sun_y - sun_r, sun_x + sun_r, sun_y + sun_r), fill=(255, 245, 210, 245))

        # Distant rolling hills
        horizon = int(height * 0.64)
        hill_pts = [(0, height)]
        for x in range(0, width + 16, 16):
            hy = horizon - int(height * 0.07 * math.sin(x / width * 4.2 + u * 0.8) + height * 0.03 * math.cos(x / width * 9.0))
            hill_pts.append((x, hy))
        hill_pts.append((width, height))
        draw.polygon(hill_pts, fill=(44, 62, 74, 215))

        # Foreground meadow
        fg_top = int(height * 0.72)
        draw.rectangle((0, fg_top, width, height), fill=(28, 44, 48, 255))

        # Subject silhouette walking/moving across the scene
        subj_x = int(width * (0.22 + 0.56 * u))
        subj_y = int(height * (0.74 - 0.04 * abs(math.sin(u * math.pi * 3))))
        sh = int(height * 0.22)
        sw = int(sh * 0.38)
        # Soft ground shadow
        draw.ellipse((subj_x - sw, subj_y + sh // 2 - 4, subj_x + sw, subj_y + sh // 2 + 12), fill=(8, 12, 16, 120))
        # Coat/body
        coat = (232, 186, 62, 245) if "yellow" in story_prompt.lower() else (42, 155, 162, 245)
        draw.rounded_rectangle((subj_x - sw // 2, subj_y - sh // 4, subj_x + sw // 2, subj_y + sh // 2), radius=10, fill=coat)
        # Head
        hr = max(8, sw // 2)
        draw.ellipse((subj_x - hr, subj_y - sh // 4 - hr * 2 - 2, subj_x + hr, subj_y - sh // 4 - 2), fill=(238, 206, 184, 250))

        img = img.filter(ImageFilter.GaussianBlur(radius=0.4))
        img.save(output_path, format="JPEG", quality=92, optimize=True)
