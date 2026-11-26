"""Local GPU V2V & Multi-Keyframe I2V powered by shared Wan2.1-VACE-1.3B on dedicated CUDA device.

Tuned with 3 speed/quality presets (`fast`, `balanced`, `quality`) so interactive HCI
iteration finishes in ~20-35s in `fast` mode instead of 4+ minutes, while preserving
`quality` mode (832x480, 25 steps) for final high-res renders.
"""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
from PIL import Image

from backend import config
from backend.media import encode_rgb_frames_to_mp4, ensure_even, load_rgb_resized
from backend.providers.base import I2VProvider, ProgressCallback, ProviderMeta, V2VProvider
from backend.schemas import KeyframeItem, MotionSceneState

_LOCK = threading.Lock()
_PIPE: Any = None

NEG_PROMPT = (
    "blurry, low quality, distorted, flickering, watermark, subtitles, text artifacts, "
    "overexposed, static frozen frame, deformed anatomy, jpeg artifacts"
)


def _get_preset(quality: str) -> dict[str, Any]:
    return config.VACE_PRESETS.get(quality) or config.VACE_PRESETS[config.DEFAULT_RENDER_QUALITY]


def _vace_dims(width: int, height: int, preset: dict[str, Any]) -> tuple[int, int]:
    ar = width / max(1, height)
    if ar > 1.25:
        return tuple(preset["landscape"])
    if ar < 0.8:
        return tuple(preset["portrait"])
    return tuple(preset["square"])


def _snap_4k1(n: int, lo: int = 17, hi: int = 81) -> int:
    n = max(lo, min(hi, n))
    return ((n - 1) // 4) * 4 + 1


def _load_vace() -> Any:
    global _PIPE
    if _PIPE is not None:
        return _PIPE

    from diffusers import AutoencoderKLWan, WanVACEPipeline
    from diffusers.schedulers.scheduling_unipc_multistep import UniPCMultistepScheduler

    if torch.cuda.is_available():
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True

    device = config.LOCAL_VACE_DEVICE if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if device.startswith("cuda") else torch.float32

    vae = AutoencoderKLWan.from_pretrained(
        config.LOCAL_VACE_MODEL,
        subfolder="vae",
        dtype=torch.float32,
        cache_dir=str(config.HF_CACHE_DIR),
    )
    pipe = WanVACEPipeline.from_pretrained(
        config.LOCAL_VACE_MODEL,
        vae=vae,
        dtype=dtype,
        cache_dir=str(config.HF_CACHE_DIR),
    )
    pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config, flow_shift=3.0)
    pipe.to(device)
    _PIPE = pipe
    return _PIPE


def is_loaded() -> bool:
    return _PIPE is not None


def _frames_float_to_uint8(arr: np.ndarray) -> list[np.ndarray]:
    if arr.dtype != np.uint8:
        if arr.max() <= 1.5:
            arr = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
        else:
            arr = np.clip(arr, 0, 255).astype(np.uint8)
    return [arr[i] for i in range(arr.shape[0])]


class WanVACEV2VProvider(V2VProvider):
    meta = ProviderMeta(
        id="wan_vace_v2v",
        label=f"Wan2.1-VACE-1.3B V2V (Local {config.LOCAL_VACE_DEVICE})",
        kind="local_gpu",
        note=f"{config.LOCAL_VACE_MODEL} on {config.LOCAL_VACE_DEVICE} · Fast draft (~20-35s) / Balanced / High quality.",
    )

    @property
    def available(self) -> bool:
        return torch.cuda.is_available()

    def _run_v2v_sync(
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
        preset = _get_preset(quality)
        fps = int(preset["fps"])
        steps = int(preset["steps"])
        max_chunk = int(preset["max_chunk_frames"])
        vw, vh = _vace_dims(scene.width, scene.height, preset)

        on_progress(0.04, f"Loading Wan2.1-VACE ({preset['label']})", f"{vw}×{vh} · {steps} steps · {config.LOCAL_VACE_DEVICE}")
        cap = cv2.VideoCapture(str(input_video_path))
        if not cap.isOpened():
            raise RuntimeError(f"Could not open input motion clip: {input_video_path}")
        src_frames: list[np.ndarray] = []
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            src_frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        cap.release()
        if not src_frames:
            raise RuntimeError("Input motion clip has zero frames")

        target_total = max(17, int(round(scene.dur * fps)))
        indices = np.linspace(0, len(src_frames) - 1, target_total).round().astype(int)
        resampled = [
            Image.fromarray(cv2.resize(src_frames[i], (vw, vh), interpolation=cv2.INTER_AREA))
            for i in indices
        ]

        chunks: list[tuple[int, int]] = []
        start = 0
        while start < len(resampled):
            end = min(len(resampled), start + max_chunk)
            chunks.append((start, end))
            if end >= len(resampled):
                break
            start = end - 1

        cond_scale = float(np.clip(0.35 + 0.75 * structure_strength, 0.25, 1.15))
        full_prompt = (
            f"Cinematic realistic video, physically accurate lighting and materials, smooth natural motion: "
            f"{prompt or 'clean studio lighting, photorealistic textures'}."
        )

        all_rgb: list[np.ndarray] = []
        with _LOCK:
            pipe = _load_vace()
            device = pipe._execution_device
            prev_tail_pil: Image.Image | None = None
            t_start_run = time.perf_counter()

            for c_idx, (c_start, c_end) in enumerate(chunks):
                raw_chunk = resampled[c_start:c_end]
                n_chunk = _snap_4k1(len(raw_chunk), lo=17, hi=max_chunk)
                if len(raw_chunk) < n_chunk:
                    raw_chunk = raw_chunk + [raw_chunk[-1]] * (n_chunk - len(raw_chunk))
                else:
                    raw_chunk = raw_chunk[:n_chunk]

                mask = None
                if prev_tail_pil is not None:
                    raw_chunk = [prev_tail_pil] + raw_chunk[1:]
                    black = Image.new("L", (vw, vh), 0)
                    white = Image.new("L", (vw, vh), 255)
                    mask = [black] + [white] * (n_chunk - 1)

                def _cb(_pipe, step_idx, _ts, cb_kwargs, _ci=c_idx):
                    done_steps = _ci * steps + (step_idx + 1)
                    tot_steps = len(chunks) * steps
                    elapsed = time.perf_counter() - t_start_run
                    eta = max(0.0, (elapsed / max(1, done_steps)) * (tot_steps - done_steps))
                    overall = 0.08 + 0.84 * (done_steps / max(1, tot_steps))
                    on_progress(
                        overall,
                        f"Denoising · step {step_idx + 1} / {steps}" + (f" (seg {_ci + 1}/{len(chunks)})" if len(chunks) > 1 else ""),
                        f"{preset['label']} {vw}×{vh} · ~{eta:.0f}s left · seed {seed}",
                    )
                    return cb_kwargs

                gen = torch.Generator(device=device).manual_seed((int(seed) + c_idx * 97) & 0x7FFFFFFF)
                with torch.inference_mode():
                    out = pipe(
                        video=raw_chunk,
                        mask=mask,
                        conditioning_scale=cond_scale,
                        prompt=full_prompt,
                        negative_prompt=NEG_PROMPT,
                        height=vh,
                        width=vw,
                        num_frames=n_chunk,
                        num_inference_steps=steps,
                        guidance_scale=5.0,
                        generator=gen,
                        callback_on_step_end=_cb,
                    ).frames[0]

                chunk_rgb = _frames_float_to_uint8(out)
                prev_tail_pil = Image.fromarray(chunk_rgb[-1])
                if c_idx > 0:
                    chunk_rgb = chunk_rgb[1:]
                all_rgb.extend(chunk_rgb)

        on_progress(0.94, "Encoding H.264 MP4", f"{len(all_rgb)} frames · {vw}×{vh}")
        out_w, out_h = ensure_even(scene.width), ensure_even(scene.height)
        encode_rgb_frames_to_mp4(all_rgb, output_mp4_path, out_w, out_h, fps=fps)
        on_progress(1.0, "Complete", f"{len(all_rgb)} frames · {preset['label']}")
        return {
            "frames": len(all_rgb),
            "width": out_w,
            "height": out_h,
            "fps": fps,
            "quality": quality,
            "gen_res": f"{vw}x{vh}",
            "steps": steps,
            "model": config.LOCAL_VACE_MODEL,
        }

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
        return await asyncio.to_thread(
            self._run_v2v_sync,
            input_video_path,
            output_mp4_path,
            prompt,
            structure_strength,
            seed,
            scene,
            on_progress,
            quality,
        )


class WanVACEI2VProvider(I2VProvider):
    meta = ProviderMeta(
        id="wan_vace_i2v",
        label=f"Wan2.1-VACE-1.3B Multi-Keyframe I2V (Local {config.LOCAL_VACE_DEVICE})",
        kind="local_gpu",
        note=f"Shares {config.LOCAL_VACE_MODEL} on {config.LOCAL_VACE_DEVICE} · Fast draft (~20-35s) / Balanced / High quality.",
    )

    @property
    def available(self) -> bool:
        return torch.cuda.is_available()

    def _run_i2v_sync(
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

        preset = _get_preset(quality)
        gen_fps = int(preset["fps"])
        steps = int(preset["steps"])
        max_chunk = int(preset["max_chunk_frames"])
        vw, vh = _vace_dims(width, height, preset)

        ordered = sorted(frames, key=lambda pair: pair[0].t)
        keep_count = sum(1 for f, _ in ordered if f.keep)
        on_progress(0.05, f"Loading Wan2.1-VACE ({preset['label']})", f"{len(ordered)} anchors · {vw}×{vh} · {steps} steps")

        loaded_pils = [(f, Image.fromarray(load_rgb_resized(p, vw, vh))) for f, p in ordered]
        total_frames = max(17, int(round(dur * gen_fps)))

        seg_ranges: list[tuple[int, int]] = []
        s_idx = 0
        while s_idx < total_frames:
            e_idx = min(total_frames, s_idx + max_chunk)
            seg_ranges.append((s_idx, e_idx))
            if e_idx >= total_frames:
                break
            s_idx = e_idx - 1

        gray = Image.new("RGB", (vw, vh), (128, 128, 128))
        black = Image.new("L", (vw, vh), 0)
        white = Image.new("L", (vw, vh), 255)

        all_rgb: list[np.ndarray] = []
        with _LOCK:
            pipe = _load_vace()
            device = pipe._execution_device
            prev_tail_pil: Image.Image | None = None
            t_start_run = time.perf_counter()

            for c_idx, (f_start, f_end) in enumerate(seg_ranges):
                n_chunk = _snap_4k1(f_end - f_start, lo=17, hi=max_chunk)
                t_start = (f_start / max(1, total_frames - 1)) * dur
                t_end = ((f_start + n_chunk - 1) / max(1, total_frames - 1)) * dur

                video_in = [gray] * n_chunk
                mask_in = [white] * n_chunk

                if prev_tail_pil is not None:
                    video_in[0] = prev_tail_pil
                    mask_in[0] = black
                else:
                    video_in[0] = loaded_pils[0][1]
                    mask_in[0] = black

                seg_prompts: list[str] = []
                for kf, pil_im in loaded_pils:
                    if t_start - 1e-4 <= kf.t <= t_end + 1e-4:
                        rel = (kf.t - t_start) / max(1e-5, t_end - t_start)
                        local_idx = int(np.clip(round(rel * (n_chunk - 1)), 0, n_chunk - 1))
                        video_in[local_idx] = pil_im
                        mask_in[local_idx] = black
                        if kf.prompt:
                            seg_prompts.append(kf.prompt.strip())

                if c_idx == len(seg_ranges) - 1:
                    video_in[-1] = loaded_pils[-1][1]
                    mask_in[-1] = black
                elif mask_in[-1] is white:
                    nearest = min(loaded_pils, key=lambda pair: abs(pair[0].t - t_end))
                    if abs(nearest[0].t - t_end) < 0.4:
                        video_in[-1] = nearest[1]
                        mask_in[-1] = black

                prompt_text = " ".join(dict.fromkeys(seg_prompts[:4])) or ordered[0][0].prompt or "Cinematic continuous motion between keyframes"
                full_prompt = f"Smooth cinematic video transition with consistent subjects and natural lighting: {prompt_text[:360]}"

                def _cb(_pipe, step_idx, _ts, cb_kwargs, _ci=c_idx):
                    done_steps = _ci * steps + (step_idx + 1)
                    tot_steps = len(seg_ranges) * steps
                    elapsed = time.perf_counter() - t_start_run
                    eta = max(0.0, (elapsed / max(1, done_steps)) * (tot_steps - done_steps))
                    overall = 0.08 + 0.84 * (done_steps / max(1, tot_steps))
                    on_progress(
                        overall,
                        f"Denoising · step {step_idx + 1} / {steps}" + (f" (seg {_ci + 1}/{len(seg_ranges)})" if len(seg_ranges) > 1 else ""),
                        f"{preset['label']} {vw}×{vh} · ~{eta:.0f}s left · {keep_count} locked",
                    )
                    return cb_kwargs

                gen = torch.Generator(device=device).manual_seed((int(seed) + c_idx * 131) & 0x7FFFFFFF)
                with torch.inference_mode():
                    out = pipe(
                        video=video_in,
                        mask=mask_in,
                        conditioning_scale=1.0,
                        prompt=full_prompt,
                        negative_prompt=NEG_PROMPT,
                        height=vh,
                        width=vw,
                        num_frames=n_chunk,
                        num_inference_steps=steps,
                        guidance_scale=5.0,
                        generator=gen,
                        callback_on_step_end=_cb,
                    ).frames[0]

                chunk_rgb = _frames_float_to_uint8(out)
                prev_tail_pil = Image.fromarray(chunk_rgb[-1])
                if c_idx > 0:
                    chunk_rgb = chunk_rgb[1:]
                all_rgb.extend(chunk_rgb)

        on_progress(0.94, "Encoding H.264 MP4", f"{len(all_rgb)} frames · {vw}×{vh}")
        out_w, out_h = ensure_even(width), ensure_even(height)
        encode_rgb_frames_to_mp4(all_rgb, output_mp4_path, out_w, out_h, fps=gen_fps)
        on_progress(1.0, "Complete", f"{len(all_rgb)} frames · {preset['label']}")
        return {
            "frames": len(all_rgb),
            "width": out_w,
            "height": out_h,
            "fps": gen_fps,
            "quality": quality,
            "gen_res": f"{vw}x{vh}",
            "steps": steps,
            "model": config.LOCAL_VACE_MODEL,
        }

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
        return await asyncio.to_thread(
            self._run_i2v_sync,
            frames,
            output_mp4_path,
            dur,
            fps,
            width,
            height,
            seed,
            on_progress,
            quality,
        )
