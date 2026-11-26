"""End-to-end live GPU verification for all 4 local model slots on GPUs 4-6.

Downloads (into /home/deb-kit2/PretrainedPool) and runs real inference through:
  - cuda:4 -> Qwen/Qwen2.5-Coder-7B-Instruct (Mode A Motion Agent)
  - cuda:5 -> black-forest-labs/FLUX.2-klein-4B (Mode B Keyframe Gen, Edit, In-Between)
  - cuda:6 -> Wan-AI/Wan2.1-VACE-1.3B-diffusers (Mode A V2V & Mode B Multi-Keyframe I2V)
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

# Fast step counts for smoke verification (production defaults are 4 / 25 / 25)
os.environ.setdefault("IVS_HF_CACHE", "/home/deb-kit2/PretrainedPool")
os.environ.setdefault("HF_HOME", "/home/deb-kit2/PretrainedPool")
os.environ.setdefault("IVS_VACE_V2V_STEPS", "10")
os.environ.setdefault("IVS_VACE_I2V_STEPS", "10")

from backend import config, media, storage
from backend.providers.local_flux import Flux2KleinKeyframeProvider
from backend.providers.local_llm import QwenLocalMotionAgentProvider
from backend.providers.local_vace import WanVACEI2VProvider, WanVACEV2VProvider
from backend.schemas import KeyframeItem


async def main() -> None:
    config.ensure_dirs()
    out_dir = Path(tempfile.mkdtemp(prefix="ivs_gpu_smoke_"))
    print(f"[INFO] Cache dir: {config.HF_CACHE_DIR}")
    print(f"[INFO] Temp output dir: {out_dir}")
    print(f"[INFO] Devices -> LLM={config.LOCAL_LLM_DEVICE}, FLUX={config.LOCAL_FLUX_DEVICE}, VACE={config.LOCAL_VACE_DEVICE}")

    # 1. Qwen2.5-Coder-7B-Instruct on cuda:4
    print("\n=== 1/4: Qwen2.5-Coder-7B-Instruct (Mode A Motion Agent) ===")
    llm = QwenLocalMotionAgentProvider()
    starter_scene = storage._build_bounce_motion(dur=5.0, width=960, height=540)
    t0 = time.perf_counter()
    edited_scene, summary = await llm.generate_or_edit_scene(
        prompt="Add a spinning golden star flying from top-left to top-right",
        current_scene=starter_scene,
        action="edit",
        selected_layer_id="sun",
    )
    dt1 = time.perf_counter() - t0
    print(f"[PASS] Qwen edit ({dt1:.1f}s): {summary} | layers={len(edited_scene.layers)}")
    assert len(edited_scene.layers) >= len(starter_scene.layers)

    t0 = time.perf_counter()
    code_scene, code_summary = await llm.generate_or_edit_scene(
        prompt="Create a clean glowing Canvas 2D renderer for these layers",
        current_scene=edited_scene,
        action="to_code",
    )
    dt1b = time.perf_counter() - t0
    print(f"[PASS] Qwen to_code ({dt1b:.1f}s): {code_summary} | code_len={len(code_scene.code or '')}")
    assert code_scene.renderer == "code_sandbox" and "function render" in (code_scene.code or "")

    # 2. FLUX.2-klein-4B on cuda:5
    print("\n=== 2/4: FLUX.2 [klein] 4B (Mode B Keyframe Gen, Edit & In-Between) ===")
    flux = Flux2KleinKeyframeProvider()
    t0 = time.perf_counter()
    gen_img = out_dir / "flux_gen.jpg"
    await flux.generate_storyboard_frame(
        output_path=gen_img,
        story_prompt="A lone traveler in a yellow coat walking across an autumn meadow at sunset",
        frame_index=0,
        total_frames=4,
        scene_title="Opening",
        scene_prompt="A lone traveler in a yellow coat walking across an autumn meadow at golden hour",
        width=960,
        height=540,
    )
    dt2a = time.perf_counter() - t0
    assert gen_img.exists() and Image.open(gen_img).size == (960, 540)
    print(f"[PASS] FLUX.2-klein T2I ({dt2a:.1f}s): {gen_img}")

    kf21 = config.LEGACY_ASSETS_DIR / "kf" / "kf21.jpg"
    kf22 = config.LEGACY_ASSETS_DIR / "kf" / "kf22.jpg"
    edit_img = out_dir / "flux_edit.jpg"
    t0 = time.perf_counter()
    kf_item = KeyframeItem(id="kf21", src="/demo-assets/kf/kf21.jpg", thumb="/demo-assets/thumb/kf21.jpg", t=10.08, t0=10.08, name="Test", prompt="Family walking at sunset")
    edit_summary = await flux.update_keyframe(
        frame=kf_item,
        source_path=kf21,
        output_path=edit_img,
        prev_path=kf22,
        next_path=kf22,
        prompt="Family walking at sunset, child wearing a bright crimson red jacket",
        keep_identity=True,
        region={"x": 41.5, "y": 45.0, "w": 12.5, "h": 37.0, "o": None},
        region_edits=["bright crimson red jacket"],
        is_inbetween=False,
        width=960,
        height=540,
    )
    dt2b = time.perf_counter() - t0
    assert edit_img.exists() and Image.open(edit_img).size == (960, 540)
    print(f"[PASS] FLUX.2-klein edit ({dt2b:.1f}s): {edit_summary}")

    inbtw_img = out_dir / "flux_inbetween.jpg"
    t0 = time.perf_counter()
    inbtw_summary = await flux.update_keyframe(
        frame=kf_item,
        source_path=kf21,
        output_path=inbtw_img,
        prev_path=kf21,
        next_path=kf22,
        prompt="Smooth midpoint walking step between the two sunset frames",
        keep_identity=True,
        region=None,
        region_edits=[],
        is_inbetween=True,
        width=960,
        height=540,
    )
    dt2c = time.perf_counter() - t0
    assert inbtw_img.exists() and Image.open(inbtw_img).size == (960, 540)
    print(f"[PASS] FLUX.2-klein in-between ({dt2c:.1f}s): {inbtw_summary}")

    # 3. Wan2.1-VACE-1.3B Mode A V2V on cuda:6
    print("\n=== 3/4: Wan2.1-VACE-1.3B (Mode A V2V) ===")
    v2v = WanVACEV2VProvider()
    # Create a quick 2s synthetic motion-graphic clip (bouncing orange circle)
    mg_mp4 = out_dir / "motion_in.mp4"
    syn_frames = []
    for i in range(24):
        u = i / 23.0
        fr = np.full((360, 640, 3), (20, 30, 38), dtype=np.uint8)
        cx = int(90 + 460 * u)
        cy = int(260 - abs(np.sin(u * np.pi * 2)) * 160)
        cv2.circle(fr, (cx, cy), 38, (242, 155, 56), -1)
        syn_frames.append(fr)
    media.encode_rgb_frames_to_mp4(syn_frames, mg_mp4, 640, 360, fps=12)

    v2v_out = out_dir / "vace_v2v.mp4"
    short_scene = storage._build_bounce_motion(dur=1.5, width=640, height=360)
    steps_seen: list[str] = []
    t0 = time.perf_counter()
    v2v_meta = await v2v.render_v2v(
        input_video_path=mg_mp4,
        output_mp4_path=v2v_out,
        prompt="A glowing golden glass orb bouncing across a dark wooden table in warm studio sunlight",
        structure_strength=0.75,
        seed=42,
        scene=short_scene,
        on_progress=lambda p, ph, sub: steps_seen.append(f"{int(p*100)}% {ph}"),
    )
    dt3 = time.perf_counter() - t0
    cap = cv2.VideoCapture(str(v2v_out))
    ok, first = cap.read()
    cap.release()
    assert ok and first is not None
    print(f"[PASS] Wan2.1-VACE V2V ({dt3:.1f}s): {v2v_meta} | progress callbacks={len(steps_seen)}")

    # 4. Wan2.1-VACE-1.3B Mode B Multi-Keyframe I2V on cuda:6 (reuses loaded pipeline!)
    print("\n=== 4/4: Wan2.1-VACE-1.3B (Mode B Multi-Keyframe I2V) ===")
    i2v = WanVACEI2VProvider()
    kf_pairs = [
        (KeyframeItem(id="k1", src="/demo-assets/kf/kf20.jpg", thumb="/demo-assets/thumb/kf20.jpg", t=0.0, t0=0.0, name="Start", prompt="Family walking in autumn sunset"), config.LEGACY_ASSETS_DIR / "kf" / "kf20.jpg"),
        (KeyframeItem(id="k2", src="/demo-assets/kf/kf21.jpg", thumb="/demo-assets/thumb/kf21.jpg", t=1.0, t0=1.0, name="Mid", prompt="Child in yellow jacket between parents"), config.LEGACY_ASSETS_DIR / "kf" / "kf21.jpg"),
        (KeyframeItem(id="k3", src="/demo-assets/kf/kf22.jpg", thumb="/demo-assets/thumb/kf22.jpg", t=2.0, t0=2.0, name="End", prompt="Family walking further into golden sunset"), config.LEGACY_ASSETS_DIR / "kf" / "kf22.jpg"),
    ]
    i2v_out = out_dir / "vace_i2v.mp4"
    t0 = time.perf_counter()
    i2v_meta = await i2v.render_i2v(
        frames=kf_pairs,
        output_mp4_path=i2v_out,
        dur=2.0,
        fps=16,
        width=640,
        height=360,
        seed=42,
        on_progress=lambda p, ph, sub: None,
    )
    dt4 = time.perf_counter() - t0
    cap = cv2.VideoCapture(str(i2v_out))
    ok, first = cap.read()
    cap.release()
    assert ok and first is not None
    print(f"[PASS] Wan2.1-VACE I2V ({dt4:.1f}s): {i2v_meta}")

    print("\nALL 4 LOCAL GPU MODEL SLOTS VERIFIED SUCCESSFULLY!")


if __name__ == "__main__":
    asyncio.run(main())
