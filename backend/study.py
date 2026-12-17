"""HCI Study Mode: matched task presets (T1a, T1b, T2, B1), objective path/timing fidelity evaluation,
trial/event persistence, and CSV/JSON data export for AI618 Team 18 evaluation (Slides 20-21)."""

from __future__ import annotations

import csv
import io
import json
import math
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend import config, storage, vision
from backend.schemas import (
    ChapterItem,
    FrameRegion,
    KeyframeItem,
    KeyframeStoryboardState,
    MotionLayer,
    MotionLayerProps,
    MotionLayerStyle,
    MotionSceneState,
    ProjectDocument,
    RectPct,
)


# ---------- Schemas ----------

TaskId = Literal[
    "t1a_sun_arc", "t1b_lantern_drift", "t2_solar_explainer", "b1_keyframe_pilot",
    "bt1a_teen_reframe", "bt1b_toddler_reframe",
]

class StudyTargetSpec(BaseModel):
    """Ground-truth target path and timing specification for controlled T1a/T1b tasks."""
    layer_id: str
    layer_name: str
    path: list[list[float]]  # 4 cubic-bezier points [[x,y], ...] in % coords
    start: float
    end: float
    preset: str = "none"
    easing: str = "inout"
    bez: list[float] = Field(default_factory=lambda: [0.42, 0.0, 0.58, 1.0])
    box_w: float = 14.0
    box_h: float = 24.0
    success_rmse_threshold: float = 8.0   # % of stage diagonal
    success_timing_threshold: float = 0.45  # seconds


class StudyKeyframeTarget(BaseModel):
    """Ground truth for controlled Mode B tasks (BT1a/BT1b): where the subject must end up in one
    keyframe's image, and when that keyframe must appear. Scored on the final image via Gemini detection."""
    frame_id: str
    frame_name: str
    subject: str            # detection phrase, e.g. "the teenage boy in a red sweater"
    cx: float               # target subject centre, % of frame width
    cy: float               # target subject centre, % of frame height
    w: float                # target box size (= the subject's size in the source image), %
    h: float
    t: float                # target time anchor, seconds
    success_pos_threshold: float = 8.0     # centre distance, % units
    success_timing_threshold: float = 0.25  # seconds


class StudyTaskPreset(BaseModel):
    id: TaskId
    code: str
    title: str
    category: Literal["T1_controlled", "T2_creative", "B1_pilot", "BT1_controlled"]
    mode: Literal["motion", "keyframes"]
    duration: float
    brief: str
    instructions: list[str]
    supports_baseline: bool = True
    target: StudyTargetSpec | None = None
    kf_target: StudyKeyframeTarget | None = None


class StudyEvent(BaseModel):
    ts: float
    elapsed_s: float
    kind: str  # trial_start, direct_edit, agent_prompt, undo, redo, preview_play, render_start, render_complete, render_failed, target_toggle, trial_finish
    detail: dict[str, Any] = Field(default_factory=dict)


class StudySurvey(BaseModel):
    # NASA-TLX (0..100 raw scale, step 5, or 1..20 mapped cleanly)
    tlx_mental: float = Field(default=50.0, ge=0.0, le=100.0)
    tlx_physical: float = Field(default=20.0, ge=0.0, le=100.0)
    tlx_temporal: float = Field(default=40.0, ge=0.0, le=100.0)
    tlx_performance: float = Field(default=30.0, ge=0.0, le=100.0)  # 0=perfect, 100=failure (standard TLX)
    tlx_effort: float = Field(default=45.0, ge=0.0, le=100.0)
    tlx_frustration: float = Field(default=30.0, ge=0.0, le=100.0)
    # Creativity Support Index (CSI) 4 key subscales (1..7)
    csi_enjoyment: int = Field(default=5, ge=1, le=7)
    csi_exploration: int = Field(default=5, ge=1, le=7)
    csi_expressiveness: int = Field(default=5, ge=1, le=7)
    csi_worth_effort: int = Field(default=5, ge=1, le=7)
    # Perceived Control & Creative Ownership (1..7)
    perceived_control: int = Field(default=5, ge=1, le=7)
    perceived_ownership: int = Field(default=5, ge=1, le=7)
    # Full 10-item System Usability Scale (SUS, 1..5 Likert; odd positive, even negative)
    sus_items: list[int] = Field(default_factory=lambda: [4, 2, 4, 2, 4, 2, 4, 2, 4, 2])
    # Qualitative debrief (Slide 21: "where did intent drift or recover?")
    debrief_notes: str = ""

    def tlx_mean(self) -> float:
        vals = [
            self.tlx_mental,
            self.tlx_physical,
            self.tlx_temporal,
            self.tlx_performance,
            self.tlx_effort,
            self.tlx_frustration,
        ]
        return round(sum(vals) / len(vals), 2)

    def csi_mean(self) -> float:
        vals = [self.csi_enjoyment, self.csi_exploration, self.csi_expressiveness, self.csi_worth_effort]
        return round(sum(vals) / len(vals), 2)

    def sus_score(self) -> float:
        items = self.sus_items[:10]
        if len(items) < 10:
            items = items + [3] * (10 - len(items))
        total = 0.0
        for idx, val in enumerate(items):
            v = max(1, min(5, int(val)))
            total += (v - 1) if (idx % 2 == 0) else (5 - v)
        return round(total * 2.5, 1)


class StudyFidelityMetrics(BaseModel):
    # Mode A (T1a/T1b): motion path & timing
    path_rmse_pct: float | None = None
    endpoint_err_pct: float | None = None
    start_time_err_s: float | None = None
    end_time_err_s: float | None = None
    preset_match: bool | None = None
    # Mode B (BT1a/BT1b): subject position in the final keyframe image & time anchor
    pos_err_pct: float | None = None
    subject_found: bool | None = None
    subject_box: dict[str, float] | None = None
    frame_t: float | None = None
    frame_version: int | None = None
    eval_error: str | None = None
    # Shared
    timing_err_s: float
    success: bool


class StudyTrial(BaseModel):
    id: str
    participant_id: str
    counterbalance_order: Literal["AB", "BA", "pilot"] = "AB"
    condition: Literal["baseline", "studio"]
    task_id: TaskId
    mode: Literal["motion", "keyframes"]
    project_id: str
    render_budget: int = 3
    status: Literal["active", "completed", "aborted"] = "active"
    started_at: float
    finished_at: float | None = None
    elapsed_s: float = 0.0
    # Counters (RQ2)
    direct_edits: int = 0
    agent_prompts: int = 0
    undos: int = 0
    redos: int = 0
    preview_plays: int = 0
    full_renders: int = 0
    failed_renders: int = 0
    total_render_latency_ms: int = 0
    # Active provider snapshot (confound logging, Slide 21)
    providers_snapshot: dict[str, str] = Field(default_factory=dict)
    # Objective RQ1 fidelity metrics (for T1a/T1b)
    fidelity: StudyFidelityMetrics | None = None
    # Post-trial subjective measures (RQ2/RQ3)
    survey: StudySurvey | None = None
    # Full event trace
    events: list[StudyEvent] = Field(default_factory=list)


class StartStudyTrialRequest(BaseModel):
    participant_id: str = Field(default="P01", min_length=1, max_length=32)
    counterbalance_order: Literal["AB", "BA", "pilot"] = "AB"
    condition: Literal["baseline", "studio"] = "studio"
    task_id: TaskId = "t1a_sun_arc"
    render_budget: int = Field(default=3, ge=1, le=20)


class LogStudyEventRequest(BaseModel):
    kind: str
    elapsed_s: float | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class FinishStudyTrialRequest(BaseModel):
    elapsed_s: float | None = None
    survey: StudySurvey | None = None
    status: Literal["completed", "aborted"] = "completed"


# ---------- Matched Study Task Presets (Slide 20) ----------

STUDY_TASKS: dict[str, StudyTaskPreset] = {
    "t1a_sun_arc": StudyTaskPreset(
        id="t1a_sun_arc",
        code="T1a",
        title="Controlled Edit A · Rising Sun Arc (5s)",
        category="T1_controlled",
        mode="motion",
        duration=5.0,
        brief=(
            "Correct the 5-second clip so the golden Sun rises from the lower-left horizon "
            "(around x=16%, y=64%) at t=0.4s, arcs cleanly over the top-center sky (y=16%), "
            "and settles at the upper-right (x=82%, y=34%) by t=4.2s with an ease-out arrival."
        ),
        instructions=[
            "Inspect the green dashed Target Path and animated target ghost on the canvas.",
            "Fix the Sun layer's trajectory, start/end timing (0.4s -> 4.2s), and motion feel to match the target.",
            "Replay the motion preview until satisfied, then click Approve & Render within your render budget.",
        ],
        supports_baseline=True,
        target=StudyTargetSpec(
            layer_id="sun",
            layer_name="Sun",
            path=[[16.0, 64.0], [34.0, 14.0], [64.0, 12.0], [82.0, 34.0]],
            start=0.4,
            end=4.2,
            preset="float",
            easing="out",
            bez=[0.0, 0.0, 0.58, 1.0],
            box_w=13.0,
            box_h=22.0,
            success_rmse_threshold=8.5,
            success_timing_threshold=0.5,
        ),
    ),
    "t1b_lantern_drift": StudyTaskPreset(
        id="t1b_lantern_drift",
        code="T1b",
        title="Controlled Edit B · Sky Lantern Drift (5s)",
        category="T1_controlled",
        mode="motion",
        duration=5.0,
        brief=(
            "Correct the 5-second clip so the glowing Lantern starts at the lower-right shore "
            "(around x=82%, y=68%) at t=0.6s, sweeps smoothly upward in an S-curve toward the "
            "upper-left moon (x=18%, y=22%) by t=4.4s with a gentle ease-in-out drift."
        ),
        instructions=[
            "Matched counterbalanced twin of T1a (same duration, object count, and path length).",
            "Correct the Lantern layer's path, start/end timing (0.6s -> 4.4s), and smooth drift to match the target ghost.",
            "Verify timing in preview, then click Approve & Render within your render budget.",
        ],
        supports_baseline=True,
        target=StudyTargetSpec(
            layer_id="lantern",
            layer_name="Lantern",
            path=[[82.0, 68.0], [66.0, 26.0], [40.0, 56.0], [18.0, 22.0]],
            start=0.6,
            end=4.4,
            preset="float",
            easing="inout",
            bez=[0.42, 0.0, 0.58, 1.0],
            box_w=12.0,
            box_h=21.0,
            success_rmse_threshold=8.5,
            success_timing_threshold=0.5,
        ),
    ),
    "t2_solar_explainer": StudyTaskPreset(
        id="t2_solar_explainer",
        code="T2",
        title="Creative Authoring · Solar Energy Explainer (6s)",
        category="T2_creative",
        mode="motion",
        duration=6.0,
        brief=(
            "Create a 6-second animated explainer showing how sunlight hits a solar panel "
            "and charges a glowing battery indicator, complete with a clear title card and "
            "directed light-pulse motion."
        ),
        instructions=[
            "Use shapes, paths, presets, title layers, and/or the Motion Agent to compose a clear 6s visual story.",
            "Replay and refine timing until the explanation reads cleanly at a glance.",
            "Click Approve & Render when ready to turn your approved motion into realistic video.",
        ],
        supports_baseline=True,
        target=None,
    ),
    "b1_keyframe_pilot": StudyTaskPreset(
        id="b1_keyframe_pilot",
        code="B1",
        title="Mode B Pilot · Keyframe Storyboard Edit (5s)",
        category="B1_pilot",
        mode="keyframes",
        duration=5.0,
        brief=(
            "Revise the 4-keyframe autumn walk storyboard before rendering I2V: reposition a subject "
            "or edit a localized garment region, adjust keyframe time anchors to hold longer on the "
            "family beat, preview the crossfade draft, then approve the I2V render."
        ),
        instructions=[
            "Select Frame 3 (Autumn adventure), move the subject or use Edit Region (e.g. 'red scarf' or 'blue coat'), and click Update selected frame.",
            "Drag a keyframe time anchor on the timeline (or add an in-between) and inspect Preview -> Crossfade draft.",
            "Once pacing and framing feel right, click Approve & Render to generate I2V video.",
        ],
        supports_baseline=False,
        target=None,
    ),
    "bt1a_teen_reframe": StudyTaskPreset(
        id="bt1a_teen_reframe",
        code="BT1a",
        title="Mode B Controlled Edit A · Kite Day Reframe (7s)",
        category="BT1_controlled",
        mode="keyframes",
        duration=7.0,
        brief=(
            "In keyframe 4 (Growing up), the teenage boy must stand in the right part of the frame, "
            "inside the green target box (centre around x=70%), not left of centre. "
            "Also hold the previous beat longer: keyframe 4 must appear at t=5.2s instead of 3.8s."
        ),
        instructions=[
            "Select keyframe 4 (Growing up) and compare it with the green dashed target box on the image.",
            "Move the boy into the target box and regenerate the keyframe image.",
            "Change keyframe 4's time anchor to 5.2s, check the crossfade preview, then click Approve & Render.",
        ],
        supports_baseline=True,
        kf_target=StudyKeyframeTarget(
            frame_id="kf04", frame_name="Growing up",
            subject="the teenage boy in a red sweater",
            cx=70.0, cy=54.0, w=17.5, h=53.7, t=5.2,
        ),
    ),
    "bt1b_toddler_reframe": StudyTaskPreset(
        id="bt1b_toddler_reframe",
        code="BT1b",
        title="Mode B Controlled Edit B · First Steps Reframe (7s)",
        category="BT1_controlled",
        mode="keyframes",
        duration=7.0,
        brief=(
            "In keyframe 4 (Standing up), the toddler must stand in the right part of the meadow, "
            "inside the green target box (centre around x=80%), not in the middle. "
            "Also hold the previous beat longer: keyframe 4 must appear at t=5.2s instead of 3.8s."
        ),
        instructions=[
            "Matched counterbalanced twin of BT1a (same frame count, move distance, and retiming).",
            "Select keyframe 4 (Standing up), move the toddler into the green target box, and regenerate the keyframe image.",
            "Change keyframe 4's time anchor to 5.2s, check the crossfade preview, then click Approve & Render.",
        ],
        supports_baseline=True,
        kf_target=StudyKeyframeTarget(
            frame_id="kf04", frame_name="Standing up",
            subject="the toddler in a red romper",
            cx=80.0, cy=55.4, w=15.0, h=36.3, t=5.2,
        ),
    ),
}


def list_task_presets() -> list[StudyTaskPreset]:
    return list(STUDY_TASKS.values())


# ---------- Deterministic Study Scene Builders ----------

def _build_t1a_scene() -> MotionSceneState:
    """Deliberately mis-timed & off-path starting scene for T1a (Rising Sun Arc)."""
    dur = 5.0
    layers = [
        MotionLayer(
            id="horizon", name="Coastal Hill", kind="shape", color="#4D7E8F",
            start=0.0, end=dur, base=[0.0, dur],
            box=RectPct(x=0, y=70, w=100, h=30), box0=RectPct(x=0, y=70, w=100, h=30),
            path=[[50, 85], [50, 85], [50, 85], [50, 85]],
            props=MotionLayerProps(preset="none", easing="linear", bez=[0, 0, 1, 1]),
            style=MotionLayerStyle(shape="rounded", fill="#2D5263", fill2="#1A323E", radius=0),
            locked=True,
        ),
        MotionLayer(
            id="sun", name="Sun", kind="shape", color="#F29B38",
            # Deliberate errors: starts too late (1.4s), ends too early (3.2s), wrong flat low path, wrong preset
            start=1.4, end=3.2, base=[1.4, 2.3, 3.2],
            box=RectPct(x=24, y=50, w=13, h=22), box0=RectPct(x=24, y=50, w=13, h=22),
            path=[[30, 62], [44, 62], [58, 56], [68, 58]],
            props=MotionLayerProps(stretch=1.0, orbit=0, speed=1.0, preset="bounce", easing="linear", bez=[0, 0, 1, 1]),
            style=MotionLayerStyle(shape="circle", fill="#F7B334", fill2="#D96B1B", glow=20),
        ),
        MotionLayer(
            id="cloud", name="Drift Cloud", kind="shape", color="#DCE9F0",
            start=0.0, end=dur, base=[0.0, 2.5, dur],
            box=RectPct(x=56, y=20, w=20, h=11), box0=RectPct(x=56, y=20, w=20, h=11),
            path=[[68, 25], [60, 24], [52, 24], [44, 25]],
            props=MotionLayerProps(preset="float", easing="linear", bez=[0, 0, 1, 1]),
            style=MotionLayerStyle(shape="blob", fill="#EBF3F7", fill2="#C5D8E3"),
        ),
        MotionLayer(
            id="camera", name="Camera", kind="camera", icon="camera", color="#93A2AC",
            start=0.0, end=dur, base=[0.0, 2.5, dur],
            box=RectPct(x=3, y=3, w=94, h=94), box0=RectPct(x=3, y=3, w=94, h=94),
            path=[[50, 50], [50, 50], [50, 50], [50, 50]],
        ),
    ]
    return MotionSceneState(
        renderer="canvas2d",
        width=960,
        height=540,
        fps=20,
        dur=dur,
        bg_type="gradient",
        bg_color="#1B3654",
        bg_color2="#F0A26B",
        layers=layers,
        structure=0.72,
        prompt="Golden sunrise over a calm coastal silhouette, warm atmospheric haze, realistic 35mm film",
        seed=11001,
    )


def _build_t1b_scene() -> MotionSceneState:
    """Matched counterbalanced starting scene for T1b (Sky Lantern Drift)."""
    dur = 5.0
    layers = [
        MotionLayer(
            id="lake", name="Night Lake", kind="shape", color="#2B4666",
            start=0.0, end=dur, base=[0.0, dur],
            box=RectPct(x=0, y=72, w=100, h=28), box0=RectPct(x=0, y=72, w=100, h=28),
            path=[[50, 86], [50, 86], [50, 86], [50, 86]],
            props=MotionLayerProps(preset="none", easing="linear", bez=[0, 0, 1, 1]),
            style=MotionLayerStyle(shape="rounded", fill="#16283D", fill2="#0C1724", radius=0),
            locked=True,
        ),
        MotionLayer(
            id="lantern", name="Lantern", kind="shape", color="#F0833A",
            # Deliberate errors matched to T1a: starts late (1.6s), ends early (3.4s), short low path, wrong preset
            start=1.6, end=3.4, base=[1.6, 2.5, 3.4],
            box=RectPct(x=64, y=52, w=12, h=21), box0=RectPct(x=64, y=52, w=12, h=21),
            path=[[70, 62], [56, 60], [46, 56], [38, 52]],
            props=MotionLayerProps(stretch=1.0, orbit=0, speed=1.0, preset="spin", easing="linear", bez=[0, 0, 1, 1]),
            style=MotionLayerStyle(shape="rounded", fill="#FFA94D", fill2="#D9531E", radius=16, glow=22),
        ),
        MotionLayer(
            id="moon", name="Crescent Moon", kind="shape", color="#E6E1C5",
            start=0.0, end=dur, base=[0.0, 2.5, dur],
            box=RectPct(x=12, y=12, w=10, h=18), box0=RectPct(x=12, y=12, w=10, h=18),
            path=[[17, 21], [17, 20], [17, 20], [17, 21]],
            props=MotionLayerProps(preset="pulse", easing="inout", bez=[0.42, 0, 0.58, 1]),
            style=MotionLayerStyle(shape="circle", fill="#F4EED2", fill2="#C9C097", glow=14),
        ),
        MotionLayer(
            id="camera", name="Camera", kind="camera", icon="camera", color="#93A2AC",
            start=0.0, end=dur, base=[0.0, 2.5, dur],
            box=RectPct(x=3, y=3, w=94, h=94), box0=RectPct(x=3, y=3, w=94, h=94),
            path=[[50, 50], [50, 50], [50, 50], [50, 50]],
        ),
    ]
    return MotionSceneState(
        renderer="canvas2d",
        width=960,
        height=540,
        fps=20,
        dur=dur,
        bg_type="gradient",
        bg_color="#0D1628",
        bg_color2="#263B59",
        layers=layers,
        structure=0.72,
        prompt="Warm glowing paper sky lantern drifting over a twilight mountain lake, soft reflections, cinematic film",
        seed=11002,
    )


def _build_t2_scene() -> MotionSceneState:
    """Clean 6-second explainer starter for T2 (Solar Energy Explainer)."""
    dur = 6.0
    layers = [
        MotionLayer(
            id="sun_src", name="Sunlight", kind="shape", color="#F5B335",
            start=0.0, end=dur, base=[0.0, 3.0, dur],
            box=RectPct(x=8, y=14, w=14, h=24), box0=RectPct(x=8, y=14, w=14, h=24),
            path=[[15, 26], [15, 26], [15, 26], [15, 26]],
            props=MotionLayerProps(preset="pulse", easing="inout", bez=[0.42, 0, 0.58, 1]),
            style=MotionLayerStyle(shape="circle", fill="#FFD15C", fill2="#F0941F", glow=20),
        ),
        MotionLayer(
            id="panel", name="Solar Panel", kind="shape", color="#2B6DA8",
            start=0.0, end=dur, base=[0.0, 3.0, dur],
            box=RectPct(x=36, y=46, w=26, h=26), box0=RectPct(x=36, y=46, w=26, h=26),
            path=[[49, 59], [49, 59], [49, 59], [49, 59]],
            props=MotionLayerProps(preset="none", easing="linear", bez=[0, 0, 1, 1]),
            style=MotionLayerStyle(shape="rounded", fill="#255D91", fill2="#14395C", stroke="#7AC2F5", stroke_width=2.5, radius=10),
        ),
        MotionLayer(
            id="battery", name="Battery", kind="shape", color="#27A876",
            start=0.0, end=dur, base=[0.0, 3.0, dur],
            box=RectPct(x=74, y=44, w=16, h=30), box0=RectPct(x=74, y=44, w=16, h=30),
            path=[[82, 59], [82, 59], [82, 59], [82, 59]],
            props=MotionLayerProps(preset="none", easing="linear", bez=[0, 0, 1, 1]),
            style=MotionLayerStyle(shape="rounded", fill="#2BB67E", fill2="#166B4A", stroke="#A2F2CE", stroke_width=2.5, radius=10),
        ),
        MotionLayer(
            id="title", name="Explainer Title", kind="text", icon="text", color="#0B8D94",
            start=0.0, end=dur, base=[0.0, 1.5, dur],
            box=RectPct(x=24, y=6, w=58, h=12), box0=RectPct(x=24, y=6, w=58, h=12),
            path=[[53, 12], [53, 12], [53, 12], [53, 12]],
            props=MotionLayerProps(preset="none", easing="out", bez=[0, 0, 0.58, 1]),
            style=MotionLayerStyle(fill="#14232A", text="How Solar Power Works", font_size=34, font_weight=800),
        ),
        MotionLayer(
            id="camera", name="Camera", kind="camera", icon="camera", color="#93A2AC",
            start=0.0, end=dur, base=[0.0, 3.0, dur],
            box=RectPct(x=3, y=3, w=94, h=94), box0=RectPct(x=3, y=3, w=94, h=94),
            path=[[50, 50], [50, 50], [50, 50], [50, 50]],
        ),
    ]
    return MotionSceneState(
        renderer="canvas2d",
        width=960,
        height=540,
        fps=20,
        dur=dur,
        bg_type="gradient",
        bg_color="#F3F8FC",
        bg_color2="#DCE9F2",
        layers=layers,
        structure=0.68,
        prompt="Clean modern 3D miniature educational diorama of solar panels and a glowing green glass battery in crisp daylight",
        seed=12001,
    )


# Mode B controlled storyboards: 5 life-story keyframes each, the task frame is #4 (deliberately early at 3.8s).
_BT1_TIMES = [0.3, 1.6, 2.9, 3.8, 6.6]
_BT1_PICKS = {
    "bt1a_teen_reframe": [7, 8, 9, 10, 11],    # Wobble, Kite day, Running free, Growing up*, Turning season
    "bt1b_toddler_reframe": [1, 2, 3, 5, 6],   # Birth, First crawl, Spring dawn, Standing up*, First steps
}


def _build_bt1_keyframes(task_id: str) -> KeyframeStoryboardState:
    frames = []
    for idx, (orig_i, t) in enumerate(zip(_BT1_PICKS[task_id], _BT1_TIMES), start=1):
        _, name, prompt = storage.LIFE_KF_DATA[orig_i]
        orig_id = f"kf{orig_i + 1:02d}"
        frames.append(
            KeyframeItem(
                id=f"kf{idx:02d}",
                src=f"/demo-assets/kf/{orig_id}.jpg",
                thumb=f"/demo-assets/thumb/{orig_id}.jpg",
                t=t, t0=t, name=name, prompt=prompt, keep=True,
            )
        )
    return KeyframeStoryboardState(
        width=960, height=540, fps=20, dur=7.0,
        chapters=[
            ChapterItem(**{"from": 0.0, "to": 3.5, "name": "Before", "color": "#5A6DB5"}),
            ChapterItem(**{"from": 3.5, "to": 7.0, "name": "After", "color": "#E07A4A"}),
        ],
        frames=frames,
    )


def create_study_project(trial_id: str, preset: StudyTaskPreset, participant_id: str, condition: str) -> ProjectDocument:
    now = time.time()
    pid = f"study_{trial_id}"
    if preset.id == "t1a_sun_arc":
        motion = _build_t1a_scene()
        keyframes = storage._build_mini_keyframes()
    elif preset.id == "t1b_lantern_drift":
        motion = _build_t1b_scene()
        keyframes = storage._build_mini_keyframes()
    elif preset.id == "t2_solar_explainer":
        motion = _build_t2_scene()
        keyframes = storage._build_mini_keyframes()
    elif preset.id in _BT1_PICKS:
        motion = storage._build_bounce_motion(dur=5.0, width=960, height=540)
        keyframes = _build_bt1_keyframes(preset.id)
    else:  # b1_keyframe_pilot
        motion = storage._build_bounce_motion(dur=5.0, width=960, height=540)
        keyframes = storage._build_mini_keyframes()

    doc = ProjectDocument(
        id=pid,
        name=f"[{participant_id} · {preset.code} · {condition}] {preset.title}",
        description=preset.brief,
        default_mode=preset.mode,
        created_at=now,
        updated_at=now,
        motion=motion,
        keyframes=keyframes,
        assets=[],
    )
    return storage.save_project(doc)


# ---------- Objective RQ1 Fidelity Evaluation (Path RMSE + Timing Error) ----------

def _bez_point(pts: list[list[float]], u: float) -> tuple[float, float]:
    v = 1.0 - u
    x = v * v * v * pts[0][0] + 3 * v * v * u * pts[1][0] + 3 * v * u * u * pts[2][0] + u * u * u * pts[3][0]
    y = v * v * v * pts[0][1] + 3 * v * v * u * pts[1][1] + 3 * v * u * u * pts[2][1] + u * u * u * pts[3][1]
    return (x, y)


def _bez_ease(bez: list[float], x: float) -> float:
    x1, y1, x2, y2 = (bez + [0.42, 0.0, 0.58, 1.0])[:4]
    cx = 3.0 * x1
    bx = 3.0 * (x2 - x1) - cx
    ax = 1.0 - cx - bx
    cy = 3.0 * y1
    by = 3.0 * (y2 - y1) - cy
    ay = 1.0 - cy - by
    x = max(0.0, min(1.0, x))
    lo, hi, t = 0.0, 1.0, x
    for _ in range(20):
        sx = ((ax * t + bx) * t + cx) * t
        if abs(sx - x) < 1e-5:
            break
        if sx < x:
            lo = t
        else:
            hi = t
        t = (lo + hi) * 0.5
    return ((ay * t + by) * t + cy) * t


def _sample_trajectory(
    path: list[list[float]] | None,
    box: RectPct,
    start: float,
    end: float,
    bez: list[float],
    dur: float,
    speed: float = 1.0,
    n_samples: int = 25,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    span = max(0.05, end - start)
    cx0 = box.x + box.w * 0.5
    cy0 = box.y + box.h * 0.5
    for i in range(n_samples):
        t = (i / max(1, n_samples - 1)) * dur
        raw_u = max(0.0, min(1.0, ((t - start) / span) * max(0.1, speed)))
        u = _bez_ease(bez, raw_u)
        if path and len(path) == 4:
            pts.append(_bez_point(path, u))
        else:
            pts.append((cx0, cy0))
    return pts


def evaluate_t1_fidelity(doc: ProjectDocument, preset: StudyTaskPreset) -> StudyFidelityMetrics | None:
    """Compute objective RQ1 path RMSE (%) & timing error (s) against the ground-truth T1 target."""
    if not preset.target:
        return None
    tgt = preset.target
    layer = next((l for l in doc.motion.layers if l.id == tgt.layer_id), None)
    if layer is None:
        layer = next((l for l in doc.motion.layers if tgt.layer_name.lower() in l.name.lower()), None)
    if layer is None:
        return StudyFidelityMetrics(
            path_rmse_pct=100.0,
            endpoint_err_pct=100.0,
            start_time_err_s=preset.duration,
            end_time_err_s=preset.duration,
            timing_err_s=preset.duration,
            preset_match=False,
            success=False,
        )

    tgt_box = RectPct(x=tgt.path[0][0] - tgt.box_w / 2, y=tgt.path[0][1] - tgt.box_h / 2, w=tgt.box_w, h=tgt.box_h)
    tgt_pts = _sample_trajectory(tgt.path, tgt_box, tgt.start, tgt.end, tgt.bez, preset.duration)
    act_pts = _sample_trajectory(
        layer.path,
        layer.box,
        layer.start,
        layer.end,
        layer.props.bez,
        preset.duration,
        speed=layer.props.speed,
    )

    sq_errs = [(a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 for a, b in zip(act_pts, tgt_pts)]
    rmse = math.sqrt(sum(sq_errs) / max(1, len(sq_errs)))
    end_err = math.hypot(act_pts[-1][0] - tgt_pts[-1][0], act_pts[-1][1] - tgt_pts[-1][1])
    start_err = abs(layer.start - tgt.start)
    end_t_err = abs(layer.end - tgt.end)
    timing_err = (start_err + end_t_err) * 0.5
    preset_match = layer.props.preset == tgt.preset

    success = rmse <= tgt.success_rmse_threshold and timing_err <= tgt.success_timing_threshold
    return StudyFidelityMetrics(
        path_rmse_pct=round(rmse, 2),
        endpoint_err_pct=round(end_err, 2),
        start_time_err_s=round(start_err, 3),
        end_time_err_s=round(end_t_err, 3),
        timing_err_s=round(timing_err, 3),
        preset_match=preset_match,
        success=success,
    )


def evaluate_kf_fidelity(doc: ProjectDocument, preset: StudyTaskPreset) -> StudyFidelityMetrics | None:
    """Mode B RQ1 fidelity: subject position error in the final keyframe image (Gemini detection) + time-anchor error."""
    tgt = preset.kf_target
    if not tgt:
        return None
    frame = next((f for f in doc.keyframes.frames if f.id == tgt.frame_id), None)
    if frame is None:
        return StudyFidelityMetrics(timing_err_s=preset.duration, success=False, subject_found=False,
                                    eval_error="target keyframe was deleted")
    timing_err = abs(frame.t - tgt.t)
    box = None
    err = None
    try:
        box = vision.detect_subject(storage.resolve_media_path(frame.src), tgt.subject)
    except Exception as exc:  # keep the trial usable; the error is recorded for re-scoring
        err = f"{type(exc).__name__}: {exc}"[:240]
    pos_err = math.hypot(box["cx"] - tgt.cx, box["cy"] - tgt.cy) if box else None
    success = (
        pos_err is not None
        and pos_err <= tgt.success_pos_threshold
        and timing_err <= tgt.success_timing_threshold
    )
    return StudyFidelityMetrics(
        pos_err_pct=round(pos_err, 2) if pos_err is not None else None,
        subject_found=None if err else box is not None,
        subject_box=box,
        frame_t=round(frame.t, 3),
        frame_version=frame.version,
        eval_error=err,
        timing_err_s=round(timing_err, 3),
        success=success,
    )


def evaluate_fidelity(doc: ProjectDocument, preset: StudyTaskPreset) -> StudyFidelityMetrics | None:
    if preset.kf_target:
        return evaluate_kf_fidelity(doc, preset)
    if preset.target:
        return evaluate_t1_fidelity(doc, preset)
    return None


# ---------- Persistent Study Store ----------

def _study_dir() -> Path:
    d = config.DATA_DIR / "study"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _trials_file() -> Path:
    return _study_dir() / "trials.json"


def load_all_trials() -> list[StudyTrial]:
    f = _trials_file()
    if not f.exists():
        return []
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
        return [StudyTrial.model_validate(item) for item in raw]
    except Exception:
        return []


def save_all_trials(trials: list[StudyTrial]) -> None:
    f = _trials_file()
    tmp = f.with_suffix(".json.tmp")
    payload = [t.model_dump(mode="json") for t in trials]
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(f)


def get_trial(trial_id: str) -> StudyTrial | None:
    for t in load_all_trials():
        if t.id == trial_id:
            return t
    return None


def upsert_trial(trial: StudyTrial) -> StudyTrial:
    trials = load_all_trials()
    for i, existing in enumerate(trials):
        if existing.id == trial.id:
            trials[i] = trial
            save_all_trials(trials)
            return trial
    trials.insert(0, trial)
    save_all_trials(trials)
    return trial


def delete_trial(trial_id: str) -> bool:
    trials = load_all_trials()
    kept = [t for t in trials if t.id != trial_id]
    if len(kept) == len(trials):
        return False
    save_all_trials(kept)
    return True


def create_trial(req: StartStudyTrialRequest, providers_snapshot: dict[str, str]) -> tuple[StudyTrial, ProjectDocument, StudyTaskPreset]:
    if req.task_id not in STUDY_TASKS:
        raise ValueError(f"Unknown study task: {req.task_id}")
    preset = STUDY_TASKS[req.task_id]
    if req.condition == "baseline" and not preset.supports_baseline:
        raise ValueError(f"Task {preset.code} does not support Baseline prompt-only mode.")

    trial_id = f"tr_{uuid.uuid4().hex[:8]}"
    doc = create_study_project(trial_id, preset, req.participant_id, req.condition)
    now = time.time()
    trial = StudyTrial(
        id=trial_id,
        participant_id=req.participant_id.strip(),
        counterbalance_order=req.counterbalance_order,
        condition=req.condition,
        task_id=req.task_id,
        mode=preset.mode,
        project_id=doc.id,
        render_budget=req.render_budget,
        status="active",
        started_at=now,
        providers_snapshot=dict(providers_snapshot),
        events=[
            StudyEvent(
                ts=now,
                elapsed_s=0.0,
                kind="trial_start",
                detail={"task_id": req.task_id, "condition": req.condition, "providers": providers_snapshot},
            )
        ],
    )
    upsert_trial(trial)
    return trial, doc, preset


def append_event(trial_id: str, req: LogStudyEventRequest) -> StudyTrial:
    trial = get_trial(trial_id)
    if trial is None:
        raise FileNotFoundError(f"Study trial not found: {trial_id}")
    now = time.time()
    elapsed = req.elapsed_s if req.elapsed_s is not None else max(0.0, now - trial.started_at)
    ev = StudyEvent(ts=now, elapsed_s=round(elapsed, 2), kind=req.kind, detail=req.detail)
    trial.events.append(ev)
    trial.elapsed_s = round(max(trial.elapsed_s, elapsed), 2)

    if req.kind == "direct_edit":
        trial.direct_edits += 1
    elif req.kind == "agent_prompt":
        trial.agent_prompts += 1
    elif req.kind == "undo":
        trial.undos += 1
    elif req.kind == "redo":
        trial.redos += 1
    elif req.kind == "preview_play":
        trial.preview_plays += 1
    elif req.kind == "render_complete":
        trial.full_renders += 1
        trial.total_render_latency_ms += int(req.detail.get("latency_ms") or 0)
    elif req.kind == "render_failed":
        trial.failed_renders += 1

    return upsert_trial(trial)


def finish_trial(trial_id: str, req: FinishStudyTrialRequest) -> StudyTrial:
    trial = get_trial(trial_id)
    if trial is None:
        raise FileNotFoundError(f"Study trial not found: {trial_id}")
    now = time.time()
    elapsed = req.elapsed_s if req.elapsed_s is not None else max(0.0, now - trial.started_at)
    trial.finished_at = now
    trial.elapsed_s = round(elapsed, 2)
    trial.status = req.status
    if req.survey is not None:
        trial.survey = req.survey

    preset = STUDY_TASKS.get(trial.task_id)
    if preset and (preset.target or preset.kf_target):
        try:
            doc = storage.load_project(trial.project_id)
            trial.fidelity = evaluate_fidelity(doc, preset)
        except FileNotFoundError:
            pass

    trial.events.append(
        StudyEvent(
            ts=now,
            elapsed_s=trial.elapsed_s,
            kind="trial_finish",
            detail={
                "status": trial.status,
                "fidelity": trial.fidelity.model_dump() if trial.fidelity else None,
            },
        )
    )
    return upsert_trial(trial)


# ---------- CSV Exporters for Statistical Analysis ----------

def export_trials_csv() -> str:
    trials = load_all_trials()
    buf = io.StringIO()
    cols = [
        "trial_id",
        "participant_id",
        "counterbalance_order",
        "condition",
        "task_id",
        "mode",
        "status",
        "elapsed_s",
        "render_budget",
        "full_renders",
        "failed_renders",
        "direct_edits",
        "agent_prompts",
        "undos",
        "redos",
        "preview_plays",
        "total_render_latency_ms",
        "mean_render_latency_ms",
        "motion_agent_provider",
        "keyframe_provider",
        "v2v_provider",
        "i2v_provider",
        "t1_path_rmse_pct",
        "t1_endpoint_err_pct",
        "t1_start_time_err_s",
        "t1_end_time_err_s",
        "t1_timing_err_s",
        "t1_preset_match",
        "t1_success",
        "bt1_pos_err_pct",
        "bt1_subject_found",
        "bt1_frame_t",
        "bt1_frame_version",
        "bt1_eval_error",
        "tlx_mean",
        "tlx_mental",
        "tlx_physical",
        "tlx_temporal",
        "tlx_performance",
        "tlx_effort",
        "tlx_frustration",
        "csi_mean",
        "csi_enjoyment",
        "csi_exploration",
        "csi_expressiveness",
        "csi_worth_effort",
        "perceived_control",
        "perceived_ownership",
        "sus_score",
        "debrief_notes",
    ]
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    for t in trials:
        fid = t.fidelity
        sv = t.survey
        mean_lat = round(t.total_render_latency_ms / t.full_renders, 1) if t.full_renders else 0.0
        w.writerow(
            {
                "trial_id": t.id,
                "participant_id": t.participant_id,
                "counterbalance_order": t.counterbalance_order,
                "condition": t.condition,
                "task_id": t.task_id,
                "mode": t.mode,
                "status": t.status,
                "elapsed_s": t.elapsed_s,
                "render_budget": t.render_budget,
                "full_renders": t.full_renders,
                "failed_renders": t.failed_renders,
                "direct_edits": t.direct_edits,
                "agent_prompts": t.agent_prompts,
                "undos": t.undos,
                "redos": t.redos,
                "preview_plays": t.preview_plays,
                "total_render_latency_ms": t.total_render_latency_ms,
                "mean_render_latency_ms": mean_lat,
                "motion_agent_provider": t.providers_snapshot.get("motion_agent", ""),
                "keyframe_provider": t.providers_snapshot.get("keyframe_image", ""),
                "v2v_provider": t.providers_snapshot.get("v2v", ""),
                "i2v_provider": t.providers_snapshot.get("i2v", ""),
                "t1_path_rmse_pct": fid.path_rmse_pct if fid else "",
                "t1_endpoint_err_pct": fid.endpoint_err_pct if fid else "",
                "t1_start_time_err_s": fid.start_time_err_s if fid else "",
                "t1_end_time_err_s": fid.end_time_err_s if fid else "",
                "t1_timing_err_s": fid.timing_err_s if fid else "",
                "t1_preset_match": fid.preset_match if fid else "",
                "t1_success": fid.success if fid else "",
                "bt1_pos_err_pct": fid.pos_err_pct if fid else "",
                "bt1_subject_found": fid.subject_found if fid else "",
                "bt1_frame_t": fid.frame_t if fid else "",
                "bt1_frame_version": fid.frame_version if fid else "",
                "bt1_eval_error": fid.eval_error if fid else "",
                "tlx_mean": sv.tlx_mean() if sv else "",
                "tlx_mental": sv.tlx_mental if sv else "",
                "tlx_physical": sv.tlx_physical if sv else "",
                "tlx_temporal": sv.tlx_temporal if sv else "",
                "tlx_performance": sv.tlx_performance if sv else "",
                "tlx_effort": sv.tlx_effort if sv else "",
                "tlx_frustration": sv.tlx_frustration if sv else "",
                "csi_mean": sv.csi_mean() if sv else "",
                "csi_enjoyment": sv.csi_enjoyment if sv else "",
                "csi_exploration": sv.csi_exploration if sv else "",
                "csi_expressiveness": sv.csi_expressiveness if sv else "",
                "csi_worth_effort": sv.csi_worth_effort if sv else "",
                "perceived_control": sv.perceived_control if sv else "",
                "perceived_ownership": sv.perceived_ownership if sv else "",
                "sus_score": sv.sus_score() if sv else "",
                "debrief_notes": sv.debrief_notes if sv else "",
            }
        )
    return buf.getvalue()


def export_events_csv() -> str:
    trials = load_all_trials()
    buf = io.StringIO()
    cols = ["trial_id", "participant_id", "condition", "task_id", "ts", "elapsed_s", "kind", "detail_json"]
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    for t in trials:
        for ev in t.events:
            w.writerow(
                {
                    "trial_id": t.id,
                    "participant_id": t.participant_id,
                    "condition": t.condition,
                    "task_id": t.task_id,
                    "ts": round(ev.ts, 3),
                    "elapsed_s": ev.elapsed_s,
                    "kind": ev.kind,
                    "detail_json": json.dumps(ev.detail, separators=(",", ":")),
                }
            )
    return buf.getvalue()
