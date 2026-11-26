"""Project CRUD routes."""

from __future__ import annotations

import copy
import time
import uuid

from fastapi import APIRouter, HTTPException

from backend import storage
from backend.schemas import CreateProjectRequest, ProjectDocument, ProjectSummary

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("", response_model=list[ProjectSummary])
async def list_projects() -> list[ProjectSummary]:
    return storage.list_projects()


@router.post("", response_model=ProjectDocument)
async def create_project(req: CreateProjectRequest) -> ProjectDocument:
    return storage.create_project(req)


@router.get("/{project_id}", response_model=ProjectDocument)
async def get_project(project_id: str) -> ProjectDocument:
    try:
        return storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.put("/{project_id}", response_model=ProjectDocument)
async def update_project(project_id: str, doc: ProjectDocument) -> ProjectDocument:
    if doc.id != project_id:
        raise HTTPException(status_code=400, detail="Project ID mismatch")
    return storage.save_project(doc)


@router.post("/{project_id}/duplicate", response_model=ProjectDocument)
async def duplicate_project(project_id: str) -> ProjectDocument:
    try:
        orig = storage.load_project(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
    dup = copy.deepcopy(orig)
    dup.id = f"proj_{uuid.uuid4().hex[:8]}"
    dup.name = f"{orig.name} (Copy)"
    dup.created_at = time.time()
    return storage.save_project(dup)


@router.delete("/{project_id}")
async def delete_project(project_id: str) -> dict:
    storage.delete_project(project_id)
    return {"deleted": project_id}
