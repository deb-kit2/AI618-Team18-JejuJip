"""Pydantic v2 schemas for Interactive Video Studio."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


# ---------- Shared ----------

class RectPct(BaseModel):
    """Bounding box in percentage coordinates (0..100 of stage width/height)."""
    x: float = 20.0
    y: float = 20.0
    w: float = 30.0
    h: float = 30.0


class OriginPct(BaseModel):
    x: float
    y: float


class AssetRecord(BaseModel):
    id: str
    name: str
    kind: Literal["image", "video", "audio", "svg"]
    role: Literal["source", "render", "draft", "reference", "upload"] = "upload"
    url: str
    thumb_url: str | None = None
    meta: str = ""
    width: int | None = None
    height: int | None = None
    duration: float | None = None
    created_at: float


# ---------- Mode A: Motion Graphics -> V2V ----------

class MotionLayerProps(BaseModel):
    stretch: float = 1.0
    orbit: float = 0.0
    speed: float = 1.0
    rotation: float = 0.0
    opacity: float = 1.0
    loop: bool = False
    preset: Literal["none", "bounce", "walk", "spin", "orbit", "float", "pulse"] = "none"
    easing: Literal["linear", "in", "out", "inout", "cubic"] = "inout"
    bez: list[float] = Field(default_factory=lambda: [0.42, 0.0, 0.58, 1.0])


class MotionLayerStyle(BaseModel):
    shape: Literal[
        "circle", "rect", "rounded", "star", "triangle", "ring", "arrow", "drop", "bottle", "ribbon", "blob"
    ] = "circle"
    fill: str = "#38C6CD"
    fill2: str | None = None
    stroke: str | None = None
    stroke_width: float = 0.0
    radius: float = 14.0
    glow: float = 0.0
    text: str = "Title"
    font_size: int = 36
    font_weight: int = 700
    particle_count: int = 16
    particle_kind: Literal["petals", "sparkles", "bubbles", "snow"] = "sparkles"
    image_url: str | None = None


class MotionLayer(BaseModel):
    id: str
    name: str
    kind: Literal["shape", "text", "image", "particles", "camera", "code_element"] = "shape"
    thumb: str | None = None
    icon: str | None = None
    color: str = "#5E9BE6"
    start: float = 0.0
    end: float = 5.0
    base: list[float] = Field(default_factory=lambda: [0.0, 2.5, 5.0])
    box: RectPct = Field(default_factory=RectPct)
    box0: RectPct | None = None
    path: list[list[float]] | None = None  # 4 cubic-bezier control points [[x,y],...]
    props: MotionLayerProps = Field(default_factory=MotionLayerProps)
    style: MotionLayerStyle = Field(default_factory=MotionLayerStyle)
    visible: bool = True
    locked: bool = False


class MotionSceneState(BaseModel):
    renderer: Literal["canvas2d", "code_sandbox"] = "canvas2d"
    width: int = 960
    height: int = 540
    fps: int = 20
    dur: float = 5.0
    bg_type: Literal["solid", "gradient", "image"] = "gradient"
    bg_color: str = "#0F1518"
    bg_color2: str = "#1C2A32"
    bg_image: str | None = None
    layers: list[MotionLayer] = Field(default_factory=list)
    code: str | None = None  # Custom JS/Three.js module for renderer == "code_sandbox"
    code_runtime: Literal["canvas2d", "threejs"] = "canvas2d"
    structure: float = 0.65
    prompt: str = "Cinematic studio lighting, smooth physical realism, crisp reflections"
    seed: int = 20417
    quality: Literal["fast", "balanced", "quality"] = "fast"
    audio_url: str | None = None
    last_motion_video_url: str | None = None
    last_render_url: str | None = None
    last_render_gif_url: str | None = None
    last_rendered_hash: str | None = None
    last_rendered_at: float | None = None
    agent_history: list[dict[str, Any]] = Field(default_factory=list)


# ---------- Mode B: Keyframe Images -> I2V ----------

class ChapterItem(BaseModel):
    name: str
    from_t: float = Field(alias="from")
    to_t: float = Field(alias="to")
    color: str = "#5A6DB5"

    model_config = {"populate_by_name": True}


class FrameRegion(BaseModel):
    x: float
    y: float
    w: float
    h: float
    o: OriginPct | None = None


class FrameNote(BaseModel):
    k: str
    label: str


class KeyframeVersion(BaseModel):
    """One saved image of a keyframe, kept so earlier versions stay viewable after edits."""

    version: int
    src: str
    thumb: str
    prompt: str = ""
    summary: str = ""
    ts: float = 0.0


class KeyframeItem(BaseModel):
    id: str
    src: str
    thumb: str
    t: float
    t0: float
    name: str
    prompt: str
    keep: bool = True
    region: FrameRegion | None = None
    redits: list[str] = Field(default_factory=list)
    notes: list[FrameNote] = Field(default_factory=list)
    inserted: bool = False
    updated: bool = False
    version: int = 1
    history: list[KeyframeVersion] = Field(default_factory=list)


class KeyframeStoryboardState(BaseModel):
    width: int = 960
    height: int = 540
    fps: int = 20
    dur: float = 10.0
    chapters: list[ChapterItem] = Field(default_factory=list)
    frames: list[KeyframeItem] = Field(default_factory=list)
    animatic_url: str | None = None
    crossfade_url: str | None = None
    last_render_url: str | None = None
    last_render_gif_url: str | None = None
    last_rendered_hash: str | None = None
    last_rendered_at: float | None = None
    seed: int = 42019
    quality: Literal["fast", "balanced", "quality"] = "fast"


# ---------- Render History & Telemetry ----------

class RenderRecord(BaseModel):
    id: str
    job_id: str
    mode: Literal["motion", "keyframes"]
    provider: str
    output_mp4_url: str
    output_gif_url: str | None = None
    input_preview_url: str | None = None
    input_hash: str
    settings: dict[str, Any] = Field(default_factory=dict)
    created_at: float
    latency_ms: int
    status: Literal["done", "failed"] = "done"
    error: str | None = None


class TelemetryEvent(BaseModel):
    ts: float
    mode: Literal["motion", "keyframes"]
    kind: str
    detail: dict[str, Any] = Field(default_factory=dict)


class ProjectDocument(BaseModel):
    id: str
    name: str
    description: str = ""
    default_mode: Literal["motion", "keyframes"] = "motion"
    created_at: float
    updated_at: float
    motion: MotionSceneState
    keyframes: KeyframeStoryboardState
    assets: list[AssetRecord] = Field(default_factory=list)
    renders: list[RenderRecord] = Field(default_factory=list)
    telemetry: list[TelemetryEvent] = Field(default_factory=list)


# ---------- API Request / Response Payloads ----------

class ProjectSummary(BaseModel):
    id: str
    name: str
    description: str
    default_mode: Literal["motion", "keyframes"]
    updated_at: float
    layer_count: int
    frame_count: int
    render_count: int


class CreateProjectRequest(BaseModel):
    name: str = "Untitled Studio Project"
    description: str = ""
    default_mode: Literal["motion", "keyframes"] = "motion"
    template: Literal["blank_canvas", "blank_code", "orvelle_demo", "bounce_demo", "life_demo"] = "blank_canvas"
    aspect: Literal["16:9", "9:16", "1:1"] = "16:9"
    dur: float = 5.0


class MotionAgentRequest(BaseModel):
    prompt: str
    action: Literal["compose", "edit", "to_code"] = "edit"
    selected_layer_id: str | None = None
    provider: str | None = None
    scene_snapshot: MotionSceneState | None = None


class MotionAgentResponse(BaseModel):
    provider: str
    summary: str
    scene: MotionSceneState
    latency_ms: int


class KeyframeUpdateRequest(BaseModel):
    prompt: str | None = None
    keep: bool = True
    region: FrameRegion | None = None
    redits: list[str] = Field(default_factory=list)
    provider: str | None = None


class KeyframeAgentRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=600)
    selected_frame_id: str | None = None
    keyframes_snapshot: KeyframeStoryboardState | None = None


class KeyframeGenerateStoryboardRequest(BaseModel):
    prompt: str
    num_frames: int = Field(default=6, ge=2, le=16)
    dur: float = Field(default=6.0, ge=2.0, le=20.0)
    provider: str | None = None


class RenderRequest(BaseModel):
    mode: Literal["motion", "keyframes"]
    provider: str | None = None
    input_hash: str = ""
    motion_video_url: str | None = None
    structure: float | None = None
    prompt: str | None = None
    seed: int | None = None
    quality: Literal["fast", "balanced", "quality"] | None = None
    export_gif: bool = True


class JobStatus(BaseModel):
    id: str
    project_id: str
    mode: Literal["motion", "keyframes"]
    kind: Literal["v2v", "i2v", "crossfade", "keyframe_update"]
    provider: str
    status: Literal["queued", "running", "done", "failed", "cancelled"]
    progress: float = 0.0
    phase: str = "Queued"
    sub: str = ""
    created_at: float
    started_at: float | None = None
    finished_at: float | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


class ProviderInfo(BaseModel):
    slot: Literal["motion_agent", "keyframe_image", "v2v", "i2v"]
    id: str
    label: str
    kind: Literal["local_mock", "api", "local_gpu"]
    available: bool
    active: bool
    note: str = ""


class SetProviderRequest(BaseModel):
    slot: Literal["motion_agent", "keyframe_image", "v2v", "i2v"]
    provider_id: str
