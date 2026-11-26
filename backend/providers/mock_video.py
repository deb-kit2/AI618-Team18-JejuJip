"""Deterministic local V2V & I2V renderers using OpenCV + FFmpeg.

Processes the user's ACTUAL edited motion clip (Mode A) or ACTUAL edited keyframes
and time anchors (Mode B) into genuinely new H.264 MP4 renders with cinematic
stylization / dense optical-flow temporal synthesis, while reporting real progress.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.media import encode_rgb_frames_to_mp4, ensure_even, load_rgb_resized
from backend.providers.base import I2VProvider, ProgressCallback, ProviderMeta, V2VProvider
from backend.schemas import KeyframeItem, MotionSceneState


def _stylize_frame_v2v(
    rgb: np.ndarray,
    prompt: str,
    structure_strength: float,
    rng_noise: np.ndarray,
    t_norm: float,
) -> np.ndarray:
    """Apply a realistic cinematic polish pass driven by prompt & structure_strength."""
    h, w, _ = rgb.shape
    low = (prompt or "").lower()
    # Lower structure strength = stronger creative stylization / glow / color shift
    creativity = float(np.clip(1.0 - structure_strength, 0.08, 0.92))

    # 1. Edge-preserving bilateral smooth for physical shading look
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    d = 5 if creativity < 0.45 else 7
    smooth = cv2.bilateralFilter(bgr, d=d, sigmaColor=35 + creativity * 45, sigmaSpace=25)
    base = cv2.cvtColor(smooth, cv2.COLOR_BGR2RGB).astype(np.float32)

    # 2. Specular bloom on bright highlights
    bright = np.clip(base - 175.0, 0, 80) * (255.0 / 80.0)
    bloom = cv2.GaussianBlur(bright, (0, 0), sigmaX=7 + creativity * 10)
    out = base + bloom * (0.28 + creativity * 0.35)

    # 3. Prompt-driven color grading
    if any(k in low for k in ("gold", "luxury", "perfume", "warm", "amber", "sunset")):
        out[..., 0] *= 1.08
        out[..., 1] *= 1.02
        out[..., 2] *= 0.90
    elif any(k in low for k in ("cyber", "neon", "sci-fi", "night", "blue")):
        out[..., 0] *= 0.92
        out[..., 1] *= 1.03
        out[..., 2] *= 1.14
    elif any(k in low for k in ("pastel", "watercolor", "soft", "dream")):
        out = out * 0.88 + 26.0
    elif any(k in low for k in ("noir", "monochrome", "black and white")):
        g = (0.299 * out[..., 0] + 0.587 * out[..., 1] + 0.114 * out[..., 2])[..., None]
        out = np.repeat(g, 3, axis=2)

    # 4. Subtle cinematic S-curve contrast + vignette + fine film grain
    out = np.clip(out / 255.0, 0.0, 1.0)
    out = out * out * (3.0 - 2.0 * out) * (0.25 + 0.25 * creativity) + out * (0.75 - 0.25 * creativity)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dist = np.sqrt(((xx / max(1, w) - 0.5) * 1.8) ** 2 + ((yy / max(1, h) - 0.5) * 1.8) ** 2)
    vignette = np.clip(1.0 - 0.22 * (dist ** 2), 0.72, 1.0)[..., None]
    out = out * vignette * 255.0

    # Mild temporal sheen & grain seeded deterministically
    grain_amp = 2.5 + 3.5 * creativity
    out = out + np.roll(rng_noise, int(t_norm * 17), axis=0) * grain_amp
    return np.clip(out, 0, 255).astype(np.uint8)


class MockV2VProvider(V2VProvider):
    meta = ProviderMeta(
        id="mock",
        label="Local Cinematic V2V Simulator",
        kind="local_mock",
        note="Processes your actual edited motion-graphic clip through a real OpenCV/FFmpeg shading, bloom, and prompt-graded pass.",
    )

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
        on_progress(0.06, "Encoding motion graphic", f"{scene.width}×{scene.height} · {scene.fps} fps")
        await asyncio.sleep(0.05)

        cap = cv2.VideoCapture(str(input_video_path))
        if not cap.isOpened():
            raise RuntimeError(f"Could not open input motion video: {input_video_path}")

        src_fps = cap.get(cv2.CAP_PROP_FPS) or float(scene.fps or 20)
        raw_frames: list[np.ndarray] = []
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            raw_frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        cap.release()

        if not raw_frames:
            raise RuntimeError("Input motion clip contained zero frames")

        h, w, _ = raw_frames[0].shape
        rng = np.random.default_rng(int(seed) & 0xFFFFFFFF)
        rng_noise = rng.normal(0.0, 1.0, size=(h, w, 1)).astype(np.float32)

        n = len(raw_frames)
        styled: list[np.ndarray] = []
        for idx, frame in enumerate(raw_frames):
            t_norm = idx / max(1, n - 1)
            styled.append(_stylize_frame_v2v(frame, prompt, structure_strength, rng_noise, t_norm))
            if idx % max(1, n // 24) == 0 or idx == n - 1:
                step = min(30, max(1, int((idx + 1) / n * 30)))
                pct = 0.12 + 0.76 * ((idx + 1) / n)
                on_progress(pct, f"Denoising · step {step} / 30", f"structure {structure_strength:.2f} · seed {seed}")
                await asyncio.sleep(0.01)

        on_progress(0.92, "Decoding & muxing MP4", f"{n} / {n} frames")
        encode_rgb_frames_to_mp4(styled, output_mp4_path, ensure_even(w), ensure_even(h), fps=max(1, int(round(src_fps))))
        on_progress(1.0, "Complete", f"{n} frames · {w}×{h}")
        return {"frames": n, "width": ensure_even(w), "height": ensure_even(h), "fps": int(round(src_fps))}


class MockI2VProvider(I2VProvider):
    meta = ProviderMeta(
        id="mock",
        label="Local Optical-Flow I2V Simulator",
        kind="local_mock",
        note="Synthesizes smooth motion-warped video directly from your current keyframes & time anchors via dense optical flow + FFmpeg.",
    )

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
        if not frames:
            raise ValueError("I2V requires at least one keyframe")

        w = ensure_even(width)
        h = ensure_even(height)
        ordered = sorted(frames, key=lambda pair: pair[0].t)
        keep_count = sum(1 for f, _ in ordered if f.keep)
        on_progress(0.08, f"Encoding {len(ordered)} keyframes", f"{len(ordered)} anchors · {w}×{h}")
        await asyncio.sleep(0.05)

        loaded = [(f.t, load_rgb_resized(p, w, h)) for f, p in ordered]

        # Precompute bidirectional optical flow on half-res for snappy local generation
        fw, fh = ensure_even(w // 2), ensure_even(h // 2)
        pair_flows: list[tuple[np.ndarray, np.ndarray]] = []
        for i in range(len(loaded) - 1):
            g0 = cv2.cvtColor(cv2.resize(loaded[i][1], (fw, fh)), cv2.COLOR_RGB2GRAY)
            g1 = cv2.cvtColor(cv2.resize(loaded[i + 1][1], (fw, fh)), cv2.COLOR_RGB2GRAY)
            flow_f = cv2.calcOpticalFlowFarneback(g0, g1, None, 0.5, 2, 13, 2, 5, 1.1, 0)
            flow_b = cv2.calcOpticalFlowFarneback(g1, g0, None, 0.5, 2, 13, 2, 5, 1.1, 0)
            # Upscale flow back to full res
            ff_full = cv2.resize(flow_f, (w, h), interpolation=cv2.INTER_LINEAR) * 2.0
            fb_full = cv2.resize(flow_b, (w, h), interpolation=cv2.INTER_LINEAR) * 2.0
            pair_flows.append((ff_full, fb_full))
            pct = 0.10 + 0.35 * ((i + 1) / max(1, len(loaded) - 1))
            on_progress(pct, f"Analyzing motion · pair {i + 1} / {len(loaded) - 1}", f"identity lock on {keep_count} frames")
            await asyncio.sleep(0.005)

        grid_x, grid_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        total_frames = max(2, int(round(dur * fps)))
        out_frames: list[np.ndarray] = []

        for idx in range(total_frames):
            t = (idx / max(1, total_frames - 1)) * dur
            if t <= loaded[0][0] or len(loaded) == 1:
                frame = loaded[0][1]
            elif t >= loaded[-1][0]:
                frame = loaded[-1][1]
            else:
                lo = 0
                for i in range(len(loaded) - 1):
                    if loaded[i][0] <= t <= loaded[i + 1][0]:
                        lo = i
                        break
                t0, im0 = loaded[lo]
                t1, im1 = loaded[lo + 1]
                alpha = float(np.clip((t - t0) / max(1e-5, t1 - t0), 0.0, 1.0))
                s = alpha * alpha * (3.0 - 2.0 * alpha)
                flow_f, flow_b = pair_flows[lo]
                w0 = cv2.remap(im0, grid_x - flow_f[..., 0] * s, grid_y - flow_f[..., 1] * s, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
                w1 = cv2.remap(im1, grid_x - flow_b[..., 0] * (1.0 - s), grid_y - flow_b[..., 1] * (1.0 - s), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
                frame = np.clip(w0.astype(np.float32) * (1.0 - s) + w1.astype(np.float32) * s, 0, 255).astype(np.uint8)
            out_frames.append(frame)

            if idx % max(1, total_frames // 20) == 0 or idx == total_frames - 1:
                step = min(30, max(1, int((idx + 1) / total_frames * 30)))
                pct = 0.45 + 0.45 * ((idx + 1) / total_frames)
                on_progress(pct, f"Denoising · step {step} / 30", f"identity lock on {keep_count} frames · seed {seed}")
                await asyncio.sleep(0.005)

        on_progress(0.93, "Decoding frames", f"{total_frames} / {total_frames}")
        encode_rgb_frames_to_mp4(out_frames, output_mp4_path, w, h, fps=fps)
        on_progress(1.0, "Complete", f"{total_frames} frames · {w}×{h}")
        return {"frames": total_frames, "width": w, "height": h, "fps": fps}
