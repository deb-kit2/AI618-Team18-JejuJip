"""Mode B routes: keyframe image editing, in-between synthesis, storyboard generation, and live crossfade."""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from backend import keyframe_agent, media, storage
from backend.providers.registry import registry
from backend.schemas import (
    ChapterItem,
    KeyframeAgentRequest,
    KeyframeGenerateStoryboardRequest,
    KeyframeItem,
    KeyframeStoryboardState,
    KeyframeUpdateRequest,
    KeyframeVersion,
    TelemetryEvent,
)

router = APIRouter(prefix="/api/projects/{project_id}/keyframes", tags=["keyframes"])


@router.post("/{frame_id}/update")
async def update_keyframe(project_id: str, frame_id: str, req: KeyframeUpdateRequest) -> dict:
    """Apply pending spatial moves, region edits, prompt changes, or generate an in-between frame."""
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")

    frames = doc.keyframes.frames
    idx = next((i for i, f in enumerate(frames) if f.id == frame_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail=f"Keyframe not found: {frame_id}")

    frame = frames[idx]
    prev_path = storage.resolve_media_path(frames[idx - 1].src) if idx > 0 else None
    next_path = storage.resolve_media_path(frames[idx + 1].src) if idx < len(frames) - 1 else None
    src_path = storage.resolve_media_path(frame.src)

    kf_dir = storage.project_dir(project_id) / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    new_ver = frame.version + 1
    stamp = uuid.uuid4().hex[:6]
    out_img = kf_dir / f"{frame.id}_v{new_ver}_{stamp}.jpg"
    out_thumb = kf_dir / f"{frame.id}_v{new_ver}_{stamp}_thumb.jpg"

    t0 = time.perf_counter()
    provider = registry.get_keyframe_image(req.provider)
    summary = await provider.update_keyframe(
        frame=frame,
        source_path=src_path,
        output_path=out_img,
        prev_path=prev_path,
        next_path=next_path,
        prompt=req.prompt if req.prompt is not None else frame.prompt,
        keep_identity=req.keep,
        region=req.region.model_dump() if req.region else (frame.region.model_dump() if frame.region else None),
        region_edits=req.redits or frame.redits,
        is_inbetween=frame.inserted,
        width=doc.keyframes.width,
        height=doc.keyframes.height,
    )
    media.make_thumbnail(out_img, out_thumb, max_w=320)
    latency_ms = int((time.perf_counter() - t0) * 1000)

    # Keep every version viewable: seed the history with the pre-edit image on the first update
    if not frame.history:
        frame.history.append(
            KeyframeVersion(
                version=frame.version,
                src=frame.src,
                thumb=frame.thumb,
                prompt=frame.prompt,
                summary="Placeholder before generation" if frame.inserted else "Original",
            )
        )
    frame.history.append(
        KeyframeVersion(
            version=new_ver,
            src=f"/data/projects/{project_id}/keyframes/{out_img.name}",
            thumb=f"/data/projects/{project_id}/keyframes/{out_thumb.name}",
            prompt=req.prompt if req.prompt is not None else frame.prompt,
            summary=summary,
            ts=time.time(),
        )
    )

    frame.src = f"/data/projects/{project_id}/keyframes/{out_img.name}"
    frame.thumb = f"/data/projects/{project_id}/keyframes/{out_thumb.name}"
    if req.prompt is not None:
        frame.prompt = req.prompt
    frame.keep = req.keep
    frame.version = new_ver
    frame.inserted = False
    frame.updated = True
    frame.notes = []
    if frame.region:
        frame.region.o = None
    frame.redits = []

    doc.telemetry.append(
        TelemetryEvent(
            ts=time.time(),
            mode="keyframes",
            kind="keyframe_updated",
            detail={"frame_id": frame_id, "provider": provider.meta.id, "summary": summary, "latency_ms": latency_ms},
        )
    )
    storage.save_project(doc)
    return {"frame": frame.model_dump(mode="json"), "summary": summary, "provider": provider.meta.id, "latency_ms": latency_ms}


@router.post("/agent")
async def run_keyframe_agent(project_id: str, req: KeyframeAgentRequest) -> dict:
    """Prompt-only storyboard editing: an LLM plans retimes and image edits, which are applied here."""
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
    if req.keyframes_snapshot is not None:
        doc.keyframes = req.keyframes_snapshot
    if not doc.keyframes.frames:
        raise HTTPException(status_code=400, detail="Storyboard has no keyframes")

    t0 = time.perf_counter()
    try:
        plan = await keyframe_agent.plan(req.prompt, doc.keyframes, req.selected_frame_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    frames = doc.keyframes.frames
    applied: list[dict] = []
    for idx, t in plan.retimes:
        lo = frames[idx - 1].t + 0.05 if idx > 0 else 0.0
        hi = frames[idx + 1].t - 0.05 if idx < len(frames) - 1 else doc.keyframes.dur
        new_t = round(min(max(t, lo), hi), 3)
        frames[idx].t = new_t
        applied.append({"op": "retime", "frame": idx + 1, "t": new_t, "requested_t": t, "clamped": new_t != round(t, 3)})

    # Image edits regenerate from the current image only: drop any pending direct-manipulation region
    originals = {}
    for idx, _ in plan.edits:
        f = frames[idx]
        originals[f.id] = (f.prompt, f.keep)
        f.region = None
        f.redits = []
        f.notes = []
    storage.save_project(doc)

    for idx, instruction in plan.edits:
        fid = frames[idx].id
        await update_keyframe(
            project_id, fid, KeyframeUpdateRequest(prompt=keyframe_agent.edit_prompt(instruction), keep=False)
        )
        applied.append({"op": "edit", "frame": idx + 1, "instruction": instruction})

    if plan.edits:
        doc = storage.load_project(project_id)
        for f in doc.keyframes.frames:
            if f.id in originals:
                # The scene prompt describes the frame; the agent instruction is kept in the version history
                f.prompt, f.keep = originals[f.id]
                if f.history:
                    f.history[-1].summary = "Keyframe Agent edit"
        storage.save_project(doc)

    latency_ms = int((time.perf_counter() - t0) * 1000)
    doc.telemetry.append(
        TelemetryEvent(
            ts=time.time(), mode="keyframes", kind="keyframe_agent",
            detail={"prompt_len": len(req.prompt), "ops": applied, "model": plan.model, "latency_ms": latency_ms},
        )
    )
    storage.save_project(doc)
    return {
        "keyframes": doc.keyframes.model_dump(mode="json", by_alias=True),
        "summary": plan.summary,
        "ops": applied,
        "provider": f"gemini ({plan.model})",
        "latency_ms": latency_ms,
    }


@router.post("/crossfade")
async def rebuild_crossfade(project_id: str) -> dict:
    """Synthesize a real timed crossfade MP4 matching the exact current keyframes & time anchors."""
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")

    if not doc.keyframes.frames:
        raise HTTPException(status_code=400, detail="No keyframes in storyboard")

    pairs = [(f.t, storage.resolve_media_path(f.src)) for f in doc.keyframes.frames]
    rdir = storage.project_dir(project_id) / "renders"
    out_mp4 = rdir / f"xfade_{uuid.uuid4().hex[:8]}.mp4"
    t0 = time.perf_counter()
    media.build_crossfade_video(
        pairs,
        out_mp4,
        dur=doc.keyframes.dur,
        fps=doc.keyframes.fps,
        width=doc.keyframes.width,
        height=doc.keyframes.height,
    )
    latency_ms = int((time.perf_counter() - t0) * 1000)
    url = f"/data/projects/{project_id}/renders/{out_mp4.name}"
    doc.keyframes.crossfade_url = url
    storage.save_project(doc)
    return {"crossfade_url": url, "latency_ms": latency_ms}


@router.post("/generate", response_model=KeyframeStoryboardState)
async def generate_storyboard(project_id: str, req: KeyframeGenerateStoryboardRequest) -> KeyframeStoryboardState:
    """Generate a brand-new realistic storyboard of N keyframes from a natural-language brief."""
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")

    provider = registry.get_keyframe_image(req.provider)
    kf_dir = storage.project_dir(project_id) / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    batch = uuid.uuid4().hex[:6]

    beat_titles = [
        "Opening beat", "First motion", "Rising action", "Turning point",
        "Peak moment", "Transition", "Settling", "Closing beat",
    ]
    w, h = doc.keyframes.width, doc.keyframes.height
    frames: list[KeyframeItem] = []
    pairs: list[tuple[float, Path]] = []

    for i in range(req.num_frames):
        t = round((i + 0.5) / req.num_frames * req.dur, 3)
        title = beat_titles[i % len(beat_titles)]
        fprompt = f"{req.prompt.strip()} — beat {i + 1}/{req.num_frames}: {title.lower()}"[:200]
        fid = f"kf_{batch}_{i + 1:02d}"
        out_img = kf_dir / f"{fid}.jpg"
        out_thumb = kf_dir / f"{fid}_thumb.jpg"

        await provider.generate_storyboard_frame(
            output_path=out_img,
            story_prompt=req.prompt,
            frame_index=i,
            total_frames=req.num_frames,
            scene_title=title,
            scene_prompt=fprompt,
            width=w,
            height=h,
        )
        media.make_thumbnail(out_img, out_thumb, max_w=320)
        pairs.append((t, out_img))
        frames.append(
            KeyframeItem(
                id=fid,
                src=f"/data/projects/{project_id}/keyframes/{out_img.name}",
                thumb=f"/data/projects/{project_id}/keyframes/{out_thumb.name}",
                t=t,
                t0=t,
                name=title,
                prompt=fprompt,
                keep=True,
            )
        )

    half = round(req.dur / 2.0, 2)
    chapters = [
        ChapterItem(**{"from": 0.0, "to": half, "name": "Act I", "color": "#5A6DB5"}),
        ChapterItem(**{"from": half, "to": req.dur, "name": "Act II", "color": "#E07A4A"}),
    ]

    rdir = storage.project_dir(project_id) / "renders"
    xfade_mp4 = rdir / f"xfade_{batch}.mp4"
    media.build_crossfade_video(pairs, xfade_mp4, dur=req.dur, fps=doc.keyframes.fps, width=w, height=h)

    doc.keyframes.dur = req.dur
    doc.keyframes.chapters = chapters
    doc.keyframes.frames = frames
    doc.keyframes.crossfade_url = f"/data/projects/{project_id}/renders/{xfade_mp4.name}"
    doc.keyframes.animatic_url = doc.keyframes.crossfade_url
    storage.save_project(doc)
    return doc.keyframes


@router.post("/upload", response_model=KeyframeItem)
async def upload_keyframe_image(
    project_id: str,
    file: UploadFile = File(...),
    t: float = Form(...),
    name: str = Form("Uploaded frame"),
    prompt: str = Form("Uploaded realistic keyframe"),
) -> KeyframeItem:
    """Insert a user-uploaded realistic image as a keyframe at timestamp t."""
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")

    raw = await file.read()
    fid = f"kf_up_{uuid.uuid4().hex[:6]}"
    kf_dir = storage.project_dir(project_id) / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "frame.jpg").suffix.lower() or ".jpg"
    img_path = kf_dir / f"{fid}{ext}"
    img_path.write_bytes(raw)
    thumb_path = kf_dir / f"{fid}_thumb.jpg"
    media.make_thumbnail(img_path, thumb_path, max_w=320)

    clamped_t = round(max(0.0, min(doc.keyframes.dur, t)), 3)
    item = KeyframeItem(
        id=fid,
        src=f"/data/projects/{project_id}/keyframes/{img_path.name}",
        thumb=f"/data/projects/{project_id}/keyframes/{thumb_path.name}",
        t=clamped_t,
        t0=clamped_t,
        name=name[:40],
        prompt=prompt[:200],
        keep=True,
    )
    doc.keyframes.frames.append(item)
    doc.keyframes.frames.sort(key=lambda f: f.t)
    storage.save_project(doc)
    return item
