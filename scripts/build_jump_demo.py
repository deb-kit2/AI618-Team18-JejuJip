#!/usr/bin/env python3
"""Build (or reset) the scripted "jump" presentation demo project.

The demo walks through: play the no-jump film -> open keyframe editing ->
add an in-between keyframe -> edit the child into a jump -> render -> play the jump film.
Keyframe updates and the render replay pre-made results (see backend/demo_script.py).

Usage (from the repo root):
    .venv/bin/python scripts/build_jump_demo.py            # first build, or reset before each take
    .venv/bin/python scripts/build_jump_demo.py --rebuild  # also re-encode videos and re-extract images

Source films: ~/Desktop/interactive_video/omni_film/{film_nojump,film}.mp4
(override with IVS_JUMP_DEMO_SRC=/path/to/omni_film).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import config, media, storage  # noqa: E402
from backend.schemas import ChapterItem, KeyframeItem, KeyframeStoryboardState, ProjectDocument  # noqa: E402

PROJECT_ID = "demo-jump"
SRC = Path(os.environ.get("IVS_JUMP_DEMO_SRC", Path.home() / "Desktop/interactive_video/omni_film"))
OUT = config.DATA_DIR / "demo_assets" / "jump"
URL = "/data/demo_assets/jump"
W, H, FPS = 1280, 720, 30

# Seconds to wait so the scripted steps feel like real generation (edit data/projects/demo-jump/demo_script.json to tune)
TIMING = {"inbetween_seconds": 5, "edit_seconds": 8, "render_seconds": 2}
# Frames shown for keyframes added/edited between "Hand in hand" and "Running ahead":
# the no-jump film at 29.3 s (walking hand in hand) and the jump film at 30.0 s (lifted mid-air)
FRAMES = {"edit_window": [851 / 30, 946 / 30], "inbetween_frame_time": 29.3, "edit_frame_time": 30.0}

# (time s, name, scene prompt). The jump happens between "Hand in hand" (frame 851) and "Running ahead" (frame 946).
ANCHORS = [
    (0.30, "Falling star", "A warm point of light drifts down over a night meadow"),
    (2.20, "Born of light", "A sleeping baby floats inside a glowing golden ring above the meadow"),
    (4.50, "Spring dawn", "The baby crawls through a spring meadow as cherry trees bloom at dawn"),
    (6.90, "First steps", "A toddler sits on the grass after first wobbly steps, morning light"),
    (8.80, "Ready to run", "A small boy crouches in the blossom meadow, ready to run"),
    (12.80, "Kite run", "A boy runs to the right flying a red and yellow kite in a green meadow"),
    (17.60, "Young man", "A young man in a red sweater walks through a meadow as summer turns to autumn"),
    (19.80, "She walks in", "A woman in a teal sweater walks toward him across a golden autumn field"),
    (22.20, "Hands meet", "The couple hold hands at sunset, the sun on the mountain ridge"),
    (24.80, "Walking together", "The couple walk hand in hand across the autumn field at sunset"),
    (851 / 30, "Hand in hand", "Father, child and mother walk hand in hand along an autumn path at sunset"),
    (946 / 30, "Running ahead", "The child runs a step ahead of his parents under a red autumn tree"),
    (35.80, "Growing up", "Middle-aged parents walk hand in hand at dusk, their teenage son ahead by a street lamp"),
    (40.60, "Winter bench", "An elderly couple sit on a snowy bench under a glowing lamp, winter evening"),
    (43.50, "Moonrise", "The elderly couple look up at the full moon over the snowy park"),
]
CHAPTERS = [
    ("Birth", 0.0, 4.5, "#5A6DB5"),
    ("Childhood", 4.5, 17.6, "#5FA9DA"),
    ("Love", 17.6, 24.8, "#E07A4A"),
    ("Family", 24.8, 35.8, "#B86A35"),
    ("Later years", 35.8, 45.9, "#7F95B2"),
]


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def build_assets(rebuild: bool) -> float:
    OUT.mkdir(parents=True, exist_ok=True)
    for src_name, dst_name in (("film_nojump.mp4", "film_nojump.mp4"), ("film.mp4", "film_jump.mp4")):
        dst = OUT / dst_name
        if dst.exists() and not rebuild:
            continue
        src = SRC / src_name
        if not src.exists():
            sys.exit(f"Missing source film: {src}")
        print(f"encoding {src_name} -> {dst}")
        # 720p with a short GOP so scrubbing in the browser stays responsive
        run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", f"scale={W}:{H}", "-c:v", "libx264", "-preset", "medium",
             "-crf", "19", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(dst)])
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(OUT / "film_nojump.mp4")], capture_output=True, text=True, check=True).stdout)

    kf_dir = OUT / "kf"
    kf_dir.mkdir(exist_ok=True)
    for i, (t, _, _) in enumerate(ANCHORS, start=1):
        img, thumb = kf_dir / f"kf{i:02d}.jpg", kf_dir / f"kf{i:02d}_thumb.jpg"
        if img.exists() and thumb.exists() and not rebuild:
            continue
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(OUT / "film_nojump.mp4"), "-frames:v", "1", "-q:v", "2", str(img)])
        media.make_thumbnail(img, thumb, max_w=320)

    xfade = OUT / "crossfade.mp4"
    if not xfade.exists() or rebuild:
        print("building crossfade draft")
        media.build_crossfade_video([(t, kf_dir / f"kf{i:02d}.jpg") for i, (t, _, _) in enumerate(ANCHORS, start=1)],
                                    xfade, dur=dur, fps=FPS, width=W, height=H)
    return dur


def build_project(dur: float) -> None:
    storage.delete_project(PROJECT_ID)
    frames = [
        KeyframeItem(id=f"kf{i:02d}", src=f"{URL}/kf/kf{i:02d}.jpg", thumb=f"{URL}/kf/kf{i:02d}_thumb.jpg",
                     t=round(t, 3), t0=round(t, 3), name=name, prompt=prompt, keep=True)
        for i, (t, name, prompt) in enumerate(ANCHORS, start=1)
    ]
    now = time.time()
    doc = ProjectDocument(
        id=PROJECT_ID,
        name="A Life · Jump edit demo",
        description="Presentation demo: add an in-between keyframe and turn the walk into a jump.",
        default_mode="keyframes",
        created_at=now,
        updated_at=now,
        motion=storage._build_bounce_motion(dur=5.0, width=960, height=540),
        keyframes=KeyframeStoryboardState(
            width=W, height=H, fps=FPS, dur=round(dur, 2),
            chapters=[ChapterItem(**{"from": a, "to": min(b, dur), "name": n, "color": c}) for n, a, b, c in CHAPTERS],
            frames=frames,
            crossfade_url=f"{URL}/crossfade.mp4",
            last_render_url=f"{URL}/film_nojump.mp4",
            seed=42019,
        ),
    )
    storage.save_project(doc)
    play_from = next(a for n, a, _, _ in CHAPTERS if n == "Family")  # after rendering, start playback at the Family chapter
    script = {"before_video": f"{URL}/film_nojump.mp4", "after_video": f"{URL}/film_jump.mp4", **TIMING, **FRAMES, "play_from": play_from}
    (storage.project_dir(PROJECT_ID) / "demo_script.json").write_text(json.dumps(script, indent=2), encoding="utf-8")


def main() -> None:
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is required (brew install ffmpeg)")
    dur = build_assets(rebuild="--rebuild" in sys.argv)
    build_project(dur)
    print(f"Ready: project '{PROJECT_ID}' ({len(ANCHORS)} keyframes, {dur:.1f}s). Reload the studio and open it from Projects.")


if __name__ == "__main__":
    main()
