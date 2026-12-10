"""Cloud Video-to-Video (V2V) and Multi-Keyframe Image-to-Video (I2V) providers via fal.ai.

Requires `FAL_KEY` in `.env` or shell environment.
- Mode A V2V:
    * `fal_wan_v2v`   -> Wan 2.2 V2V (`fal-ai/wan/v2.2-a14b/video-to-video`, honors `structure_strength` slider)
    * `fal_kling_v2v` -> Kling Pro V2V Edit (`fal-ai/kling-video/o3/pro/video-to-video/edit`, flagship realism)
- Mode B Multi-Keyframe I2V:
    * `fal_ltx25_i2v` -> LTX-2.5 Fast / Pro (`lightricks/ltx-2.5/image-to-video/fast` & `/pro`) with
                         `image_url` + `end_image_url` transition stitching timed to exact keyframe anchors,
                         plus a configurable `IVS_FAL_MAX_I2V_SEGMENTS` cost-protection cap.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from backend import config, media
from backend.providers.base import I2VProvider, ProgressCallback, ProviderMeta, V2VProvider
from backend.schemas import KeyframeItem, MotionSceneState


def _has_fal_key() -> bool:
    return bool(os.environ.get("FAL_KEY"))


def _closest_ar(width: int, height: int) -> str:
    ar = width / max(1, height)
    if ar > 1.25:
        return "16:9"
    if ar < 0.8:
        return "9:16"
    return "1:1"


def _extract_video_url(result: dict[str, Any]) -> str:
    if not isinstance(result, dict):
        raise RuntimeError(f"Unexpected fal.ai response type: {type(result)}")
    vid = result.get("video")
    if isinstance(vid, dict) and vid.get("url"):
        return str(vid["url"])
    if isinstance(vid, str) and vid.startswith("http"):
        return vid
    if isinstance(result.get("video_url"), str):
        return result["video_url"]
    if isinstance(result.get("url"), str):
        return result["url"]
    raise RuntimeError(f"fal.ai response did not contain a video URL: {list(result.keys())}")


async def _download_file(url: str, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=180.0, follow_redirects=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        dst.write_bytes(resp.content)
    return dst


def _retime_and_concat_segments(
    seg_specs: list[tuple[Path, float]],
    output_mp4: Path,
    width: int,
    height: int,
    fps: int = 24,
) -> Path:
    """Scale each generated transition segment cleanly to its exact anchor duration and concat into one H.264 MP4."""
    w = media.ensure_even(width)
    h = media.ensure_even(height)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    cmd = ["ffmpeg", "-y"]
    filter_parts: list[str] = []
    concat_inputs: list[str] = []

    for idx, (seg_path, target_dur) in enumerate(seg_specs):
        cmd += ["-i", str(seg_path)]
        info = media.probe_media(seg_path)
        src_dur = float(info.get("duration") or target_dur or 1.0)
        ratio = max(0.04, min(8.0, float(target_dur) / max(0.1, src_dur)))
        filter_parts.append(
            f"[{idx}:v]setpts={ratio:.5f}*PTS,"
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p[v{idx}]"
        )
        concat_inputs.append(f"[v{idx}]")

    if len(seg_specs) == 1:
        filter_complex = filter_parts[0]
        map_out = "[v0]"
    else:
        filter_complex = ";".join(filter_parts) + f";{''.join(concat_inputs)}concat=n={len(seg_specs)}:v=1:a=0[vout]"
        map_out = "[vout]"

    cmd += [
        "-filter_complex",
        filter_complex,
        "-map",
        map_out,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(output_mp4),
    ]
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg segment stitch failed: {res.stderr[-500:]}")
    return output_mp4


def _fit_480p_dims(width: int, height: int) -> tuple[int, int]:
    """Clamp output dimensions to 480p budget while preserving aspect ratio (even pixel dimensions)."""
    w = max(2, int(width))
    h = max(2, int(height))
    short_side = min(w, h)
    if short_side <= 480:
        return media.ensure_even(w), media.ensure_even(h)
    scale = 480.0 / float(short_side)
    return media.ensure_even(int(round(w * scale))), media.ensure_even(int(round(h * scale)))


class FalWanV2VProvider(V2VProvider):
    meta = ProviderMeta(
        id="fal_wan_v2v",
        label="fal.ai · Wan 2.2 V2V 480p (Cloud API)",
        kind="api",
        note=f"Endpoint: {config.FAL_WAN_V2V_ENDPOINT} · default {config.FAL_WAN_V2V_RESOLUTION} (~$0.10–$0.25/clip). Directly honors Structure strength.",
    )

    @property
    def available(self) -> bool:
        return _has_fal_key()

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
        if not _has_fal_key():
            raise RuntimeError("FAL_KEY is not configured. Add FAL_KEY=... to .env.")
        import fal_client

        endpoint = os.environ.get("IVS_FAL_WAN_V2V_ENDPOINT", config.FAL_WAN_V2V_ENDPOINT)
        resolution = os.environ.get("IVS_FAL_V2V_RESOLUTION", config.FAL_WAN_V2V_RESOLUTION)
        in_info = media.probe_media(input_video_path)
        clip_dur = float(in_info.get("duration") or scene.dur or 3.0)
        # Match Wan 2.2 frame budget (4k+1 in [17, 81] @ 16 fps) so short clips never waste credits
        raw_frames = int(round(clip_dur * 16.0))
        num_frames = max(17, min(81, ((max(16, raw_frames) // 4) * 4) + 1))

        on_progress(0.08, "Uploading motion clip to fal.ai", f"{input_video_path.name} · {resolution}")
        video_url = await fal_client.upload_file_async(str(input_video_path))

        # Map Studio's `structure_strength` (0=creative, 1=strict structure) to Wan `strength` (higher=more change)
        transform_strength = round(float(np.clip(0.95 - structure_strength * 0.55, 0.35, 0.95)), 2)
        full_prompt = (
            f"Cinematic realistic video with physically accurate lighting and materials, preserving motion: "
            f"{prompt or 'clean studio lighting, photorealistic textures'}."
        )
        arguments: dict[str, Any] = {
            "video_url": video_url,
            "prompt": full_prompt,
            "resolution": resolution,
            "num_frames": num_frames,
            "frames_per_second": 16,
            "strength": transform_strength,
            "seed": int(seed),
        }

        prog_state = {"p": 0.16}

        def _on_update(update: Any) -> None:
            cls_name = type(update).__name__
            if cls_name == "Queued":
                pos = getattr(update, "position", 0)
                on_progress(0.18, "Queued on fal.ai", f"queue position {pos} · Wan 2.2 V2V ({resolution})")
            elif cls_name == "InProgress":
                prog_state["p"] = min(0.86, prog_state["p"] + 0.08)
                logs = getattr(update, "logs", None) or []
                msg = logs[-1].get("message", "") if logs and isinstance(logs[-1], dict) else "denoising on fal.ai GPU"
                on_progress(prog_state["p"], f"Rendering on fal.ai (Wan 2.2 {resolution})", str(msg)[:80])

        on_progress(0.16, f"Submitting Wan 2.2 V2V ({resolution})", f"{num_frames}f · strength {transform_strength} · seed {seed}")
        result = await fal_client.subscribe_async(
            endpoint,
            arguments=arguments,
            with_logs=True,
            on_queue_update=_on_update,
        )

        out_url = _extract_video_url(result)
        on_progress(0.90, "Downloading rendered MP4", "saving to project renders")
        out_w, out_h = _fit_480p_dims(scene.width, scene.height)
        with tempfile.TemporaryDirectory() as td:
            raw_mp4 = await _download_file(out_url, Path(td) / "fal_raw.mp4")
            media.transcode_to_mp4(raw_mp4, output_mp4_path, width=out_w, height=out_h)

        info = media.probe_media(output_mp4_path)
        on_progress(1.0, "Complete", f"fal.ai Wan 2.2 V2V ({resolution}) · {info.get('width')}×{info.get('height')}")
        return {
            "endpoint": endpoint,
            "resolution": resolution,
            "num_frames": num_frames,
            "strength": transform_strength,
            "quality": quality,
            **info,
        }


class FalKlingV2VProvider(V2VProvider):
    meta = ProviderMeta(
        id="fal_kling_v2v",
        label="fal.ai · Kling Pro V2V (Cloud API)",
        kind="api",
        note=f"Endpoint: {config.FAL_KLING_V2V_ENDPOINT} · set FAL_KEY in .env (~$0.70–$0.84/clip). Flagship realism (Slides 14–15).",
    )

    @property
    def available(self) -> bool:
        return _has_fal_key()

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
        if not _has_fal_key():
            raise RuntimeError("FAL_KEY is not configured. Add FAL_KEY=... to .env.")
        import fal_client

        endpoint = os.environ.get("IVS_FAL_KLING_V2V_ENDPOINT", config.FAL_KLING_V2V_ENDPOINT)
        on_progress(0.08, "Uploading motion clip to fal.ai", f"{input_video_path.name}")
        video_url = await fal_client.upload_file_async(str(input_video_path))

        fidelity_hint = (
            "Strictly preserve every object trajectory, silhouette, and timing from the reference video. "
            if structure_strength >= 0.6
            else "Follow the reference video's motion loosely while enhancing physical realism. "
        )
        full_prompt = f"{fidelity_hint}{prompt or 'Transform into a photorealistic cinematic film with studio lighting.'}"

        prog_state = {"p": 0.16}

        def _on_update(update: Any) -> None:
            cls_name = type(update).__name__
            if cls_name == "Queued":
                pos = getattr(update, "position", 0)
                on_progress(0.18, "Queued on fal.ai", f"queue position {pos} · Kling V2V")
            elif cls_name == "InProgress":
                prog_state["p"] = min(0.86, prog_state["p"] + 0.08)
                logs = getattr(update, "logs", None) or []
                msg = logs[-1].get("message", "") if logs and isinstance(logs[-1], dict) else "rendering on fal.ai"
                on_progress(prog_state["p"], "Rendering on fal.ai (Kling V2V)", str(msg)[:80])

        on_progress(0.16, "Submitting Kling V2V job", f"structure {structure_strength:.2f}")
        result = await fal_client.subscribe_async(
            endpoint,
            arguments={"video_url": video_url, "prompt": full_prompt},
            with_logs=True,
            on_queue_update=_on_update,
        )

        out_url = _extract_video_url(result)
        on_progress(0.90, "Downloading rendered MP4", "saving to project renders")
        with tempfile.TemporaryDirectory() as td:
            raw_mp4 = await _download_file(out_url, Path(td) / "fal_kling_raw.mp4")
            media.transcode_to_mp4(raw_mp4, output_mp4_path, width=scene.width, height=scene.height)

        info = media.probe_media(output_mp4_path)
        on_progress(1.0, "Complete", f"fal.ai Kling V2V · {info.get('width')}×{info.get('height')}")
        return {"endpoint": endpoint, "quality": quality, **info}


class FalLTX25I2VProvider(I2VProvider):
    meta = ProviderMeta(
        id="fal_ltx25_i2v",
        label="fal.ai · LTX-2.5 Multi-Keyframe I2V (Cloud API)",
        kind="api",
        note=f"Endpoints: {config.FAL_LTX_FAST_ENDPOINT} (fast/balanced) & /pro (quality) · set FAL_KEY in .env. Cap: {config.FAL_MAX_I2V_SEGMENTS} segments/render.",
    )

    @property
    def available(self) -> bool:
        return _has_fal_key()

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
        if not _has_fal_key():
            raise RuntimeError("FAL_KEY is not configured. Add FAL_KEY=... to .env.")
        if not frames:
            raise ValueError("I2V requires at least one keyframe")
        import fal_client

        ordered = sorted(frames, key=lambda pair: pair[0].t)
        max_segs = max(1, int(os.environ.get("IVS_FAL_MAX_I2V_SEGMENTS", str(config.FAL_MAX_I2V_SEGMENTS))))

        # Cost safeguard: subsample hero anchors evenly if storyboard exceeds max_segs + 1 frames
        if len(ordered) > max_segs + 1:
            idxs = np.linspace(0, len(ordered) - 1, max_segs + 1).round().astype(int)
            selected = [ordered[int(i)] for i in dict.fromkeys(idxs)]
        else:
            selected = ordered

        use_pro = quality == "quality"
        endpoint = (
            os.environ.get("IVS_FAL_LTX_PRO_ENDPOINT", config.FAL_LTX_PRO_ENDPOINT)
            if use_pro
            else os.environ.get("IVS_FAL_LTX_FAST_ENDPOINT", config.FAL_LTX_FAST_ENDPOINT)
        )
        # LTX-2.5 lowest valid API enum is "720p"; final stitched MP4 is clamped to 480p for fast playback
        resolution = "1080p" if use_pro else os.environ.get("IVS_FAL_I2V_RESOLUTION", config.FAL_LTX_RESOLUTION)
        ar = _closest_ar(width, height)
        out_w, out_h = _fit_480p_dims(width, height)

        on_progress(0.05, f"Uploading {len(selected)} keyframes to fal.ai", f"LTX-2.5 {'Pro' if use_pro else 'Fast'} · {resolution}")
        uploaded_urls: list[str] = []
        for idx, (_, path) in enumerate(selected):
            url = await fal_client.upload_file_async(str(path))
            uploaded_urls.append(url)
            on_progress(0.05 + 0.10 * ((idx + 1) / len(selected)), f"Uploaded anchor {idx + 1}/{len(selected)}", path.name)

        # Build transition pairs (or single I2V clip if only 1 keyframe)
        pairs: list[tuple[int, int | None, float]] = []
        if len(selected) == 1:
            pairs.append((0, None, max(1.0, dur)))
        else:
            for i in range(len(selected) - 1):
                t0 = selected[i][0].t
                t1 = selected[i + 1][0].t
                seg_dur = max(0.35, t1 - t0)
                if i == 0:
                    seg_dur += max(0.0, t0)
                if i == len(selected) - 2:
                    seg_dur += max(0.0, dur - t1)
                pairs.append((i, i + 1, seg_dur))

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            seg_files: list[tuple[Path, float]] = []

            for s_idx, (i0, i1, seg_dur) in enumerate(pairs):
                kf0 = selected[i0][0]
                kf1 = selected[i1][0] if i1 is not None else None
                prompt_text = (
                    f"Smooth cinematic transition from '{kf0.prompt}' to '{kf1.prompt}'. "
                    f"Keep character identities, outfits, lighting, and camera motion continuous."
                    if kf1
                    else f"Smooth cinematic animation: {kf0.prompt}"
                )
                ltx_dur = "6" if seg_dur <= 6.5 else "8" if seg_dur <= 8.5 else "10"
                arguments: dict[str, Any] = {
                    "image_url": uploaded_urls[i0],
                    "prompt": prompt_text[:500],
                    "duration": ltx_dur,
                    "resolution": resolution,
                    "aspect_ratio": ar,
                    "generate_audio": False,
                }
                if i1 is not None:
                    arguments["end_image_url"] = uploaded_urls[i1]

                base_p = 0.15 + 0.72 * (s_idx / len(pairs))
                span_p = 0.72 / len(pairs)

                def _on_update(update: Any, _bp=base_p, _sp=span_p, _si=s_idx) -> None:
                    cls_name = type(update).__name__
                    if cls_name == "Queued":
                        on_progress(_bp + _sp * 0.15, f"Queued beat {_si + 1}/{len(pairs)}", "fal.ai LTX-2.5")
                    elif cls_name == "InProgress":
                        on_progress(_bp + _sp * 0.65, f"Generating beat {_si + 1}/{len(pairs)} (LTX-2.5)", f"{resolution} · {ar}")

                on_progress(base_p, f"Submitting beat {s_idx + 1}/{len(pairs)} to LTX-2.5", f"{kf0.name} → {kf1.name if kf1 else 'end'}")
                result = await fal_client.subscribe_async(
                    endpoint,
                    arguments=arguments,
                    with_logs=True,
                    on_queue_update=_on_update,
                )
                seg_url = _extract_video_url(result)
                seg_mp4 = await _download_file(seg_url, td_path / f"seg_{s_idx:02d}.mp4")
                seg_files.append((seg_mp4, seg_dur))

            on_progress(0.90, "Stitching timed storyboard beats", f"{len(seg_files)} segment(s) → {dur:.1f}s MP4 (480p)")
            _retime_and_concat_segments(seg_files, output_mp4_path, width=out_w, height=out_h, fps=max(16, min(24, fps)))

        info = media.probe_media(output_mp4_path)
        on_progress(1.0, "Complete", f"fal.ai LTX-2.5 · {len(seg_files)} beat(s)")
        return {
            "endpoint": endpoint,
            "segments": len(seg_files),
            "anchors_used": len(selected),
            "total_anchors": len(ordered),
            "resolution": resolution,
            "quality": quality,
            **info,
        }
