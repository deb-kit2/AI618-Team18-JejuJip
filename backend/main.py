"""FastAPI entry point for Interactive Video Studio."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend import config, storage
from backend.routers import assets, keyframes, motion, projects, providers, render, study


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.ensure_dirs()
    storage.ensure_starter_projects()
    yield


app = FastAPI(
    title="Interactive Video Studio",
    description="Human-Friendly Motion Graphics & Asset Authoring Studio (Mode A Motion -> V2V & Mode B Keyframes -> I2V)",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def no_stale_frontend(request, call_next):
    """Make the browser revalidate the UI files so edits show up on a normal reload."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith(("/css/", "/js/")):
        response.headers["Cache-Control"] = "no-cache"
    return response


# API Routers
app.include_router(projects.router)
app.include_router(assets.router)
app.include_router(motion.router)
app.include_router(keyframes.router)
app.include_router(render.router)
app.include_router(providers.router)
app.include_router(study.router)


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok", "version": app.version}


# Static media mounts
config.ensure_dirs()
app.mount("/data", StaticFiles(directory=str(config.DATA_DIR)), name="data")
if config.LEGACY_ASSETS_DIR.exists():
    app.mount("/demo-assets", StaticFiles(directory=str(config.LEGACY_ASSETS_DIR)), name="demo-assets")

# Frontend static files
if config.FRONTEND_DIR.exists():
    app.mount("/css", StaticFiles(directory=str(config.FRONTEND_DIR / "css")), name="css")
    app.mount("/js", StaticFiles(directory=str(config.FRONTEND_DIR / "js")), name="js")


@app.get("/")
async def index():
    return FileResponse(config.FRONTEND_DIR / "index.html")
