"""FFmpeg, OpenCV, and Pillow media processing helpers."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np
from PIL import Image


def ensure_even(n: int) -> int:
    return max(2, int(n) - (int(n) % 2))


def make_thumbnail(src_path: Path, dst_path: Path, max_w: int = 320) -> tuple[int, int]:
    """Create a JPEG thumbnail and return original (width, height)."""
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src_path) as im:
        orig_w, orig_h = im.size
        rgb = im.convert("RGB")
        if rgb.width > max_w:
            ratio = max_w / float(rgb.width)
            rgb = rgb.resize((max_w, max(1, int(rgb.height * ratio))), Image.Resampling.LANCZOS)
        rgb.save(dst_path, format="JPEG", quality=85, optimize=True)
        return orig_w, orig_h


def probe_media(path: Path) -> dict:
    """Return width, height, duration for image or video files."""
    suffix = path.suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
        with Image.open(path) as im:
            return {"width": im.width, "height": im.height, "duration": None}
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                str(path),
            ],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        data = json.loads(out)
        streams = data.get("streams") or []
        fmt = data.get("format") or {}
        w = streams[0].get("width") if streams else None
        h = streams[0].get("height") if streams else None
        dur = float(fmt["duration"]) if fmt.get("duration") else None
        return {"width": w, "height": h, "duration": dur}
    except Exception:
        return {"width": None, "height": None, "duration": None}


def encode_rgb_frames_to_mp4(
    frames: Iterable[np.ndarray],
    output_mp4: Path,
    width: int,
    height: int,
    fps: int = 20,
    audio_path: Path | None = None,
) -> Path:
    """Pipe RGB uint8 numpy frames directly into ffmpeg H.264 MP4."""
    w = ensure_even(width)
    h = ensure_even(height)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "-",
    ]
    if audio_path and audio_path.exists():
        cmd += ["-i", str(audio_path), "-shortest", "-c:a", "aac", "-b:a", "128k"]

    cmd += [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "21",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(output_mp4),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    frame_count = 0
    try:
        for frame in frames:
            if frame.shape[1] != w or frame.shape[0] != h:
                frame = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA)
            if frame.dtype != np.uint8:
                frame = np.clip(frame, 0, 255).astype(np.uint8)
            proc.stdin.write(frame.tobytes())
            frame_count += 1
    finally:
        proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"ffmpeg failed (rc={rc}, frames={frame_count}): {stderr[-500:]}")
    if frame_count == 0:
        raise RuntimeError("No frames written to MP4")
    return output_mp4


def encode_image_bytes_to_mp4(
    frame_payloads: list[bytes],
    output_mp4: Path,
    width: int,
    height: int,
    fps: int = 20,
    audio_path: Path | None = None,
) -> Path:
    """Decode JPEG/PNG byte frames and encode to browser-playable H.264 MP4."""
    w = ensure_even(width)
    h = ensure_even(height)

    def _gen() -> Iterable[np.ndarray]:
        for raw in frame_payloads:
            arr = np.frombuffer(raw, dtype=np.uint8)
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bgr is None:
                continue
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            if rgb.shape[1] != w or rgb.shape[0] != h:
                rgb = cv2.resize(rgb, (w, h), interpolation=cv2.INTER_AREA)
            yield rgb

    return encode_rgb_frames_to_mp4(_gen(), output_mp4, w, h, fps=fps, audio_path=audio_path)


def transcode_to_mp4(
    input_path: Path,
    output_mp4: Path,
    width: int | None = None,
    height: int | None = None,
    fps: int | None = None,
    audio_path: Path | None = None,
) -> Path:
    """Normalize any uploaded/recorded video (e.g. WebM) into H.264 MP4."""
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-i", str(input_path)]
    if audio_path and audio_path.exists():
        cmd += ["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0", "-shortest", "-c:a", "aac"]
    vf = []
    if width and height:
        vf.append(f"scale={ensure_even(width)}:{ensure_even(height)}:flags=lanczos")
    else:
        vf.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
    if fps:
        vf.append(f"fps={fps}")
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "21",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(output_mp4),
    ]
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg transcode failed: {res.stderr[-500:]}")
    return output_mp4


def mp4_to_gif(input_mp4: Path, output_gif: Path, max_width: int = 480, fps: int = 12) -> Path:
    """Create a crisp palette-optimized GIF from an MP4."""
    output_gif.parent.mkdir(parents=True, exist_ok=True)
    filt = (
        f"fps={fps},scale='min({max_width},iw)':-1:flags=lanczos,"
        f"split[s0][s1];[s0]palettegen=max_colors=128:stats_mode=diff[p];"
        f"[s1][p]paletteuse=dither=bayer:bayer_scale=3"
    )
    res = subprocess.run(
        ["ffmpeg", "-y", "-i", str(input_mp4), "-vf", filt, "-loop", "0", str(output_gif)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg gif export failed: {res.stderr[-500:]}")
    return output_gif


def extract_first_frame_jpg(input_mp4: Path, output_jpg: Path) -> Path:
    """Extract a poster frame from an MP4."""
    output_jpg.parent.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(input_mp4))
    ok, frame = cap.read()
    cap.release()
    if ok and frame is not None:
        cv2.imwrite(str(output_jpg), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    return output_jpg


def load_rgb_resized(path: Path, width: int, height: int) -> np.ndarray:
    """Load an image as RGB uint8 cover-fitted to (width, height)."""
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        src_ar = rgb.width / max(1, rgb.height)
        dst_ar = width / max(1, height)
        if abs(src_ar - dst_ar) > 0.01:
            if src_ar > dst_ar:
                new_w = int(rgb.height * dst_ar)
                left = (rgb.width - new_w) // 2
                rgb = rgb.crop((left, 0, left + new_w, rgb.height))
            else:
                new_h = int(rgb.width / dst_ar)
                top = (rgb.height - new_h) // 2
                rgb = rgb.crop((0, top, rgb.width, top + new_h))
        rgb = rgb.resize((width, height), Image.Resampling.LANCZOS)
        return np.array(rgb, dtype=np.uint8, copy=True)


def build_crossfade_video(
    frames_with_times: list[tuple[float, Path]],
    output_mp4: Path,
    dur: float,
    fps: int = 20,
    width: int = 960,
    height: int = 540,
) -> Path:
    """Build a real timed crossfade draft MP4 strictly matching each keyframe's time anchor."""
    if not frames_with_times:
        raise ValueError("Cannot build crossfade video without keyframes")
    w = ensure_even(width)
    h = ensure_even(height)
    ordered = sorted(frames_with_times, key=lambda x: x[0])
    loaded = [(t, load_rgb_resized(p, w, h).astype(np.float32)) for t, p in ordered]
    total_frames = max(2, int(round(dur * fps)))

    def _gen() -> Iterable[np.ndarray]:
        for idx in range(total_frames):
            t = (idx / max(1, total_frames - 1)) * dur
            if t <= loaded[0][0] or len(loaded) == 1:
                yield loaded[0][1].astype(np.uint8)
                continue
            if t >= loaded[-1][0]:
                yield loaded[-1][1].astype(np.uint8)
                continue
            # Find surrounding pair
            lo_idx = 0
            for i in range(len(loaded) - 1):
                if loaded[i][0] <= t <= loaded[i + 1][0]:
                    lo_idx = i
                    break
            t0, im0 = loaded[lo_idx]
            t1, im1 = loaded[lo_idx + 1]
            alpha = (t - t0) / max(1e-5, t1 - t0)
            # Smoothstep ease for pleasant crossfade
            s = alpha * alpha * (3.0 - 2.0 * alpha)
            blended = im0 * (1.0 - s) + im1 * s
            yield np.clip(blended, 0, 255).astype(np.uint8)

    return encode_rgb_frames_to_mp4(_gen(), output_mp4, w, h, fps=fps)
