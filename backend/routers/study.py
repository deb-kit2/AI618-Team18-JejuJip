"""FastAPI routes for HCI Study Mode: task presets, trial lifecycle, live fidelity check, event logging & CSV/JSON export."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse

from backend import storage, study
from backend.providers.registry import registry

router = APIRouter(prefix="/api/study", tags=["study"])


@router.get("/tasks", response_model=list[study.StudyTaskPreset])
async def get_tasks() -> list[study.StudyTaskPreset]:
    return study.list_task_presets()


@router.get("/trials", response_model=list[study.StudyTrial])
async def list_trials() -> list[study.StudyTrial]:
    return study.load_all_trials()


@router.post("/trials")
async def start_trial(req: study.StartStudyTrialRequest) -> dict:
    try:
        trial, doc, preset = study.create_trial(req, providers_snapshot=registry.active)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "trial": trial.model_dump(mode="json"),
        "project": doc.model_dump(mode="json", by_alias=True),
        "preset": preset.model_dump(mode="json"),
    }


@router.get("/trials/{trial_id}", response_model=study.StudyTrial)
async def get_trial(trial_id: str) -> study.StudyTrial:
    t = study.get_trial(trial_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Study trial not found")
    return t


@router.get("/trials/{trial_id}/fidelity")
async def check_fidelity(trial_id: str) -> dict:
    t = study.get_trial(trial_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Study trial not found")
    preset = study.STUDY_TASKS.get(t.task_id)
    if not preset or not (preset.target or preset.kf_target):
        return {"fidelity": None}
    try:
        doc = storage.load_project(t.project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Study project not found")
    # Mode B scoring calls Gemini, so keep it off the event loop
    fid = await asyncio.to_thread(study.evaluate_fidelity, doc, preset)
    return {"fidelity": fid.model_dump(mode="json") if fid else None}


@router.post("/trials/{trial_id}/events", response_model=study.StudyTrial)
async def log_event(trial_id: str, req: study.LogStudyEventRequest) -> study.StudyTrial:
    try:
        return study.append_event(trial_id, req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/trials/{trial_id}/finish", response_model=study.StudyTrial)
async def finish_trial(trial_id: str, req: study.FinishStudyTrialRequest) -> study.StudyTrial:
    try:
        return await asyncio.to_thread(study.finish_trial, trial_id, req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/trials/{trial_id}")
async def delete_trial(trial_id: str) -> dict:
    if not study.delete_trial(trial_id):
        raise HTTPException(status_code=404, detail="Study trial not found")
    return {"deleted": trial_id}


@router.get("/export.csv")
async def export_trials_csv() -> PlainTextResponse:
    return PlainTextResponse(
        content=study.export_trials_csv(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="ivs_study_trials.csv"'},
    )


@router.get("/events.csv")
async def export_events_csv() -> PlainTextResponse:
    return PlainTextResponse(
        content=study.export_events_csv(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="ivs_study_events.csv"'},
    )


@router.get("/export.json")
async def export_json() -> JSONResponse:
    trials = [t.model_dump(mode="json") for t in study.load_all_trials()]
    return JSONResponse(
        content={"trials": trials},
        headers={"Content-Disposition": 'attachment; filename="ivs_study_trials.json"'},
    )
