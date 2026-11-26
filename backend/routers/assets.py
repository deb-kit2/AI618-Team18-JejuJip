"""Asset upload & library routes."""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from backend import config, media, storage
from backend.schemas import AssetRecord

router = APIRouter(prefix="/api/projects/{project_id}/assets", tags=["assets"])

ALLOWED_EXTS = {
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".svg": "svg",
    ".mp4": "video",
    ".webm": "video",
    ".mov": "video",
    ".mp3": "audio",
    ".wav": "audio",
    ".ogg": "audio",
}


@router.post("", response_model=AssetRecord)
async def upload_asset(project_id: str, file: UploadFile = File(...)) -> AssetRecord:
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")

    orig_name = Path(file.filename or "upload.bin").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")

    kind = ALLOWED_EXTS[ext]
    raw = await file.read()
    if len(raw) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds size limit")

    asset_id = f"ast_{uuid.uuid4().hex[:8]}"
    up_dir = storage.project_dir(project_id) / "uploads"
    up_dir.mkdir(parents=True, exist_ok=True)
    dst = up_dir / f"{asset_id}{ext}"
    dst.write_bytes(raw)

    url = f"/data/projects/{project_id}/uploads/{dst.name}"
    thumb_url: str | None = None
    width = height = None
    duration = None

    if kind == "image":
        tpath = up_dir / f"{asset_id}_thumb.jpg"
        width, height = media.make_thumbnail(dst, tpath, max_w=320)
        thumb_url = f"/data/projects/{project_id}/uploads/{tpath.name}"
    elif kind == "svg":
        thumb_url = url
    elif kind == "video":
        info = media.probe_media(dst)
        width, height, duration = info["width"], info["height"], info["duration"]
        tpath = up_dir / f"{asset_id}_poster.jpg"
        media.extract_first_frame_jpg(dst, tpath)
        if tpath.exists():
            thumb_url = f"/data/projects/{project_id}/uploads/{tpath.name}"

    parts = [kind]
    if duration:
        parts.append(f"{duration:.1f} s")
    if width and height:
        parts.append(f"{width}×{height}")
    rec = AssetRecord(
        id=asset_id,
        name=orig_name,
        kind=kind,  # type: ignore[arg-type]
        role="upload",
        url=url,
        thumb_url=thumb_url,
        meta=" · ".join(parts),
        width=width,
        height=height,
        duration=duration,
        created_at=time.time(),
    )
    doc.assets.insert(0, rec)
    storage.save_project(doc)
    return rec


@router.delete("/{asset_id}")
async def delete_asset(project_id: str, asset_id: str) -> dict:
    try:
        doc = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
    doc.assets = [a for a in doc.assets if a.id != asset_id]
    storage.save_project(doc)
    return {"deleted": asset_id}
