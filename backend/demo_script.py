"""Scripted presentation demo: replay pre-made results instead of calling the real models.

A project opts in by having a ``demo_script.json`` next to its ``project.json``
(written by ``scripts/build_jump_demo.py``). For such a project:

- generating an in-between keyframe returns the frame of ``before_video`` at that time,
- updating an existing keyframe returns the frame of ``after_video`` at that time
  (inside ``edit_window`` the hand-picked ``*_frame_time`` frames are used instead),
- an I2V render waits ``render_seconds`` with staged progress, then returns ``after_video``
  once a keyframe inside ``edit_window`` was edited (otherwise ``before_video``)
  and asks the player to start at ``play_from``.

Projects without the file are untouched and use the real providers.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from backend import storage

EDIT_SUMMARY = "Keyframe edited"


def load(project_id: str) -> dict[str, Any] | None:
    path = storage.project_dir(project_id) / "demo_script.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _video(script: dict[str, Any], key: str) -> Path:
    return storage.resolve_media_path(script[key])


def _grab_frame(video: Path, t: float, out_img: Path, width: int, height: int) -> None:
    out_img.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(video),
         "-frames:v", "1", "-vf", f"scale={width}:{height}", "-q:v", "2", str(out_img)],
        capture_output=True, text=True,
    )
    if res.returncode != 0 or not out_img.exists():
        raise RuntimeError(f"demo frame grab failed: {res.stderr[-300:]}")


async def keyframe(script: dict[str, Any], *, t: float, inserted: bool, out_img: Path, width: int, height: int) -> str:
    """Write the scripted keyframe image for time t and return the update summary."""
    if inserted:
        delay, key, summary = script.get("inbetween_seconds", 5), "before_video", "In-between generated from neighbouring keyframes"
        fixed = script.get("inbetween_frame_time")
    else:
        delay, key, summary = script.get("edit_seconds", 8), "after_video", EDIT_SUMMARY
        fixed = script.get("edit_frame_time")
    # Inside the edited span, use hand-picked frames (walk / mid-air) instead of the exact time
    lo, hi = script.get("edit_window", [0, 0])
    if fixed is not None and lo < t < hi:
        t = float(fixed)
    grab = asyncio.to_thread(_grab_frame, _video(script, key), t, out_img, width, height)
    await asyncio.gather(grab, asyncio.sleep(delay))
    return summary


def _edited(script: dict[str, Any], frames: list[Any]) -> bool:
    """True once a keyframe inside edit_window has been edited (not just generated)."""
    lo, hi = script.get("edit_window", [0, 0])
    return any(lo < f.t < hi and any(h.summary == EDIT_SUMMARY for h in f.history) for f in frames)


async def render(script: dict[str, Any], *, frames: list[Any], out_mp4: Path, on_progress: Callable[[float, str, str], None]) -> dict[str, Any]:
    """Play staged render progress for render_seconds, then deliver after_video if the edit was made, else before_video."""
    n_frames = len(frames)
    total = float(script.get("render_seconds", 20))
    beats = max(1, n_frames - 1)
    on_progress(0.04, f"Uploading {n_frames} keyframes", "I2V · 720p")
    await asyncio.sleep(total * 0.12)
    gen_time = total * 0.75
    for k in range(beats):
        on_progress(0.15 + 0.75 * k / beats, f"Generating beat {k + 1}/{beats}", "keyframe-conditioned I2V")
        await asyncio.sleep(gen_time / beats)
    on_progress(0.92, "Stitching timed storyboard beats", f"{beats} segment(s) → MP4")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    key = "after_video" if _edited(script, frames) else "before_video"
    await asyncio.to_thread(shutil.copyfile, _video(script, key), out_mp4)
    await asyncio.sleep(total * 0.13)
    on_progress(1.0, "Complete", out_mp4.name)
    return {"demo": True, "play_from": script.get("play_from", 0)}
