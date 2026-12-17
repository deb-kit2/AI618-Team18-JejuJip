"""Shared Approval Gate & async V2V / I2V render job routes."""

from __future__ import annotations

import time
import uuid
from typing import Any, Callable

from fastapi import APIRouter, HTTPException

from backend import demo_script, media, storage
from backend.jobs import job_manager
from backend.providers.registry import registry
from backend.schemas import JobStatus, RenderRecord, RenderRequest, TelemetryEvent

router = APIRouter(tags=["render"])


@router.post("/api/projects/{project_id}/render", response_model=JobStatus)
async def start_render(project_id: str, req: RenderRequest) -> JobStatus:
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")

    if req.mode == "motion":
        provider = registry.get_v2v(req.provider)
        src_url = req.motion_video_url or doc.motion.last_motion_video_url
        if not src_url:
            raise HTTPException(status_code=400, detail="Export motion preview clip before starting V2V render")
        input_path = storage.resolve_media_path(src_url)
        if not input_path.exists():
            raise HTTPException(status_code=404, detail="Exported motion preview clip not found on disk")

        prompt = req.prompt if req.prompt is not None else doc.motion.prompt
        structure = req.structure if req.structure is not None else doc.motion.structure
        seed = req.seed if req.seed is not None else doc.motion.seed
        quality = req.quality or doc.motion.quality or "fast"
        scene_copy = doc.motion.model_copy(deep=True)
        render_id = f"v2v_{uuid.uuid4().hex[:8]}"

        async def _run_v2v(on_progress: Callable[[float, str, str], None]) -> dict[str, Any]:
            t0 = time.perf_counter()
            rdir = storage.project_dir(project_id) / "renders"
            out_mp4 = rdir / f"{render_id}.mp4"
            meta = await provider.render_v2v(
                input_video_path=input_path,
                output_mp4_path=out_mp4,
                prompt=prompt,
                structure_strength=structure,
                seed=seed,
                scene=scene_copy,
                on_progress=on_progress,
                quality=quality,
            )
            gif_url = None
            if req.export_gif:
                out_gif = rdir / f"{render_id}.gif"
                media.mp4_to_gif(out_mp4, out_gif)
                gif_url = f"/data/projects/{project_id}/renders/{out_gif.name}"

            latency_ms = int((time.perf_counter() - t0) * 1000)
            mp4_url = f"/data/projects/{project_id}/renders/{out_mp4.name}"

            latest = storage.load_project(project_id)
            latest.motion.last_render_url = mp4_url
            latest.motion.last_render_gif_url = gif_url
            latest.motion.last_rendered_hash = req.input_hash
            latest.motion.last_rendered_at = time.time()
            rec = RenderRecord(
                id=render_id,
                job_id="",
                mode="motion",
                provider=provider.meta.id,
                output_mp4_url=mp4_url,
                output_gif_url=gif_url,
                input_preview_url=src_url,
                input_hash=req.input_hash,
                settings={"prompt": prompt, "structure": structure, "seed": seed, **meta},
                created_at=time.time(),
                latency_ms=latency_ms,
            )
            latest.renders.insert(0, rec)
            latest.telemetry.append(
                TelemetryEvent(
                    ts=time.time(),
                    mode="motion",
                    kind="render_complete",
                    detail={"render_id": render_id, "provider": provider.meta.id, "latency_ms": latency_ms},
                )
            )
            storage.save_project(latest)
            return {"render": rec.model_dump(mode="json"), "mp4_url": mp4_url, "gif_url": gif_url, "latency_ms": latency_ms}

        return job_manager.submit(project_id, "motion", "v2v", provider.meta.id, _run_v2v)

    # Mode B: Keyframes -> I2V
    provider = registry.get_i2v(req.provider)
    if not doc.keyframes.frames:
        raise HTTPException(status_code=400, detail="Add at least one keyframe before starting I2V render")
    frame_pairs = [(f.model_copy(deep=True), storage.resolve_media_path(f.src)) for f in doc.keyframes.frames]
    kf_state = doc.keyframes.model_copy(deep=True)
    seed = req.seed if req.seed is not None else kf_state.seed
    quality = req.quality or kf_state.quality or "fast"
    render_id = f"i2v_{uuid.uuid4().hex[:8]}"
    script = demo_script.load(project_id)

    async def _run_i2v(on_progress: Callable[[float, str, str], None]) -> dict[str, Any]:
        t0 = time.perf_counter()
        rdir = storage.project_dir(project_id) / "renders"
        out_mp4 = rdir / f"{render_id}.mp4"
        if script:
            meta = await demo_script.render(script, frames=[f for f, _ in frame_pairs], out_mp4=out_mp4, on_progress=on_progress)
        else:
            meta = await provider.render_i2v(
                frames=frame_pairs,
                output_mp4_path=out_mp4,
                dur=kf_state.dur,
                fps=kf_state.fps,
                width=kf_state.width,
                height=kf_state.height,
                seed=seed,
                on_progress=on_progress,
                quality=quality,
            )
        gif_url = None
        if req.export_gif and not script:
            out_gif = rdir / f"{render_id}.gif"
            media.mp4_to_gif(out_mp4, out_gif)
            gif_url = f"/data/projects/{project_id}/renders/{out_gif.name}"

        latency_ms = int((time.perf_counter() - t0) * 1000)
        mp4_url = f"/data/projects/{project_id}/renders/{out_mp4.name}"

        latest = storage.load_project(project_id)
        latest.keyframes.last_render_url = mp4_url
        latest.keyframes.last_render_gif_url = gif_url
        latest.keyframes.last_rendered_hash = req.input_hash
        latest.keyframes.last_rendered_at = time.time()
        rec = RenderRecord(
            id=render_id,
            job_id="",
            mode="keyframes",
            provider=provider.meta.id,
            output_mp4_url=mp4_url,
            output_gif_url=gif_url,
            input_preview_url=latest.keyframes.crossfade_url,
            input_hash=req.input_hash,
            settings={"frames": len(frame_pairs), "seed": seed, **meta},
            created_at=time.time(),
            latency_ms=latency_ms,
        )
        latest.renders.insert(0, rec)
        latest.telemetry.append(
            TelemetryEvent(
                ts=time.time(),
                mode="keyframes",
                kind="render_complete",
                detail={"render_id": render_id, "provider": provider.meta.id, "latency_ms": latency_ms},
            )
        )
        storage.save_project(latest)
        return {"render": rec.model_dump(mode="json"), "mp4_url": mp4_url, "gif_url": gif_url, "latency_ms": latency_ms}

    return job_manager.submit(project_id, "keyframes", "i2v", provider.meta.id, _run_i2v)


@router.get("/api/jobs/{job_id}", response_model=JobStatus)
async def get_job(job_id: str) -> JobStatus:
    job = job_manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.post("/api/jobs/{job_id}/cancel", response_model=JobStatus)
async def cancel_job(job_id: str) -> JobStatus:
    job = job_manager.cancel(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/api/projects/{project_id}/renders", response_model=list[RenderRecord])
async def list_renders(project_id: str) -> list[RenderRecord]:
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
    return doc.renders
