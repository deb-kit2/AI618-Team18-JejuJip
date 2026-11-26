"""Mode A routes: AI Motion Agent (Compose / Edit / Code) and real MP4/GIF motion clip export."""

from __future__ import annotations

import base64
import time
import uuid

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from backend import media, storage
from backend.providers.registry import registry
from backend.schemas import MotionAgentRequest, MotionAgentResponse, TelemetryEvent

router = APIRouter(prefix="/api/projects/{project_id}/motion", tags=["motion"])


class FrameBundleExportRequest(BaseModel):
    frames: list[str]  # base64 JPEG/PNG data URLs captured deterministically from canvas/sandbox
    width: int
    height: int
    fps: int = 20
    export_gif: bool = False


@router.post("/agent", response_model=MotionAgentResponse)
async def run_motion_agent(project_id: str, req: MotionAgentRequest) -> MotionAgentResponse:
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")

    if req.scene_snapshot is not None:
        doc.motion = req.scene_snapshot

    t0 = time.perf_counter()
    try:
        provider = registry.get_motion_agent(req.provider)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    try:
        updated_scene, summary = await provider.generate_or_edit_scene(
            prompt=req.prompt,
            current_scene=doc.motion,
            action=req.action,
            selected_layer_id=req.selected_layer_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Motion agent failed: {exc}")

    latency_ms = int((time.perf_counter() - t0) * 1000)
    doc.motion = updated_scene
    doc.telemetry.append(
        TelemetryEvent(
            ts=time.time(),
            mode="motion",
            kind="agent_edit",
            detail={"provider": provider.meta.id, "action": req.action, "prompt": req.prompt, "latency_ms": latency_ms},
        )
    )
    storage.save_project(doc)
    return MotionAgentResponse(provider=provider.meta.id, summary=summary, scene=updated_scene, latency_ms=latency_ms)


@router.post("/export-frames")
async def export_motion_frames(project_id: str, req: FrameBundleExportRequest) -> dict:
    """Encode deterministically captured canvas/code-sandbox frames into a real H.264 MP4."""
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")

    if not req.frames:
        raise HTTPException(status_code=400, detail="No frames supplied")

    raw_frames: list[bytes] = []
    for item in req.frames:
        b64 = item.split(",", 1)[1] if "," in item else item
        raw_frames.append(base64.b64decode(b64))

    export_id = f"mg_{uuid.uuid4().hex[:8]}"
    rdir = storage.project_dir(project_id) / "renders"
    mp4_path = rdir / f"{export_id}.mp4"
    audio_path = storage.resolve_media_path(doc.motion.audio_url) if doc.motion.audio_url else None

    media.encode_image_bytes_to_mp4(
        raw_frames,
        mp4_path,
        width=req.width,
        height=req.height,
        fps=req.fps,
        audio_path=audio_path,
    )
    mp4_url = f"/data/projects/{project_id}/renders/{mp4_path.name}"
    gif_url = None
    if req.export_gif:
        gif_path = rdir / f"{export_id}.gif"
        media.mp4_to_gif(mp4_path, gif_path)
        gif_url = f"/data/projects/{project_id}/renders/{gif_path.name}"

    doc.motion.last_motion_video_url = mp4_url
    storage.save_project(doc)
    return {"mp4_url": mp4_url, "gif_url": gif_url, "frames": len(raw_frames)}


@router.post("/export-video")
async def export_motion_video_blob(
    project_id: str,
    file: UploadFile = File(...),
    width: int = Form(960),
    height: int = Form(540),
    fps: int = Form(20),
) -> dict:
    """Transcode an uploaded MediaRecorder WebM clip into H.264 MP4."""
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")

    export_id = f"mg_{uuid.uuid4().hex[:8]}"
    rdir = storage.project_dir(project_id) / "renders"
    rdir.mkdir(parents=True, exist_ok=True)
    raw_in = rdir / f"{export_id}_raw.webm"
    raw_in.write_bytes(await file.read())
    mp4_path = rdir / f"{export_id}.mp4"
    audio_path = storage.resolve_media_path(doc.motion.audio_url) if doc.motion.audio_url else None

    media.transcode_to_mp4(raw_in, mp4_path, width=width, height=height, fps=fps, audio_path=audio_path)
    raw_in.unlink(missing_ok=True)

    mp4_url = f"/data/projects/{project_id}/renders/{mp4_path.name}"
    doc.motion.last_motion_video_url = mp4_url
    storage.save_project(doc)
    return {"mp4_url": mp4_url}
