"""JSON project persistence, safe media resolution, and starter demo project templates."""

from __future__ import annotations

import copy
import json
import shutil
import time
import uuid
from pathlib import Path

from backend import config
from backend.schemas import (
    AssetRecord,
    ChapterItem,
    CreateProjectRequest,
    FrameRegion,
    KeyframeItem,
    KeyframeStoryboardState,
    MotionLayer,
    MotionLayerProps,
    MotionLayerStyle,
    MotionSceneState,
    ProjectDocument,
    ProjectSummary,
    RectPct,
)

# Procedural Canvas 2D Code Scene for the "Orvelle · Première Goutte" starter project.
# Every layer (Gold drop, Orbit rings, Gold ripple, Perfume bottle, Silk ribbon, Rose petals, Camera)
# responds in real time to direct manipulation in the Studio UI.
ORVELLE_CODE_SCENE = """// Orvelle · Première Goutte — Parameterized Procedural Motion Scene (Canvas 2D)
// Direct manipulation (Move, Shape, Timing, Stretch, Orbit, Speed, Easing, Visibility)
// drives every element live via `state.evalLayer(layer, t)`.
export function render(ctx, t, dur, state) {
  const W = ctx.canvas.width;
  const H = ctx.canvas.height;

  // Deep obsidian studio backdrop with warm radial key light
  const bg = ctx.createLinearGradient(0, 0, 0, H);
  bg.addColorStop(0, state.bg_color || '#090B0E');
  bg.addColorStop(0.62, state.bg_color2 || '#171411');
  bg.addColorStop(1, '#07080A');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  const keyLight = ctx.createRadialGradient(W * 0.5, H * 0.36, W * 0.04, W * 0.5, H * 0.42, W * 0.85);
  keyLight.addColorStop(0, 'rgba(232, 182, 82, 0.22)');
  keyLight.addColorStop(0.55, 'rgba(180, 120, 44, 0.07)');
  keyLight.addColorStop(1, 'rgba(0, 0, 0, 0)');
  ctx.fillStyle = keyLight;
  ctx.fillRect(0, 0, W, H);

  // Glossy black marble tabletop horizon
  const tableY = H * 0.72;
  const marble = ctx.createLinearGradient(0, tableY, 0, H);
  marble.addColorStop(0, '#1B1917');
  marble.addColorStop(0.15, '#111010');
  marble.addColorStop(1, '#050506');
  ctx.fillStyle = marble;
  ctx.fillRect(0, tableY, W, H - tableY);
  ctx.strokeStyle = 'rgba(230, 184, 88, 0.28)';
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.moveTo(0, tableY);
  ctx.lineTo(W, tableY);
  ctx.stroke();

  // Camera transform
  const cam = state.layers.find(l => l.id === 'camera' && l.visible);
  ctx.save();
  if (cam) {
    const c = state.evalLayer(cam, t);
    const zoom = 1 + Math.max(0, (100 - cam.box.w) / 100) * 0.55 + (t / Math.max(0.1, dur)) * 0.04;
    ctx.translate(W / 2, H / 2);
    ctx.scale(zoom, zoom);
    ctx.translate(-W * (c.cx / 100), -H * (c.cy / 100));
  }

  for (const L of state.layers) {
    if (!L.visible || L.kind === 'camera') continue;
    if (t < L.start || t > L.end) continue;
    const ev = state.evalLayer(L, t);
    const cx = (ev.cx / 100) * W;
    const cy = (ev.cy / 100) * H;
    const bw = (ev.w / 100) * W;
    const bh = (ev.h / 100) * H;
    const p = ev.u;

    ctx.save();
    ctx.globalAlpha = ev.opacity;

    if (L.id === 'ripple') {
      ctx.translate(cx, cy);
      for (let r = 0; r < 4; r++) {
        const phase = (p * 1.4 + r * 0.22) % 1;
        const rx = bw * (0.14 + phase * 0.44);
        const ry = bh * (0.06 + phase * 0.16);
        ctx.strokeStyle = `rgba(235, 186, 74, ${(1 - phase) * 0.85})`;
        ctx.lineWidth = Math.max(1.2, (1 - phase) * 4.5);
        ctx.beginPath();
        ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
        ctx.stroke();
      }
    } else if (L.id === 'rings') {
      ctx.translate(cx, cy);
      const tilt = (L.props?.orbit ?? 45) * Math.PI / 180;
      for (let k = 0; k < 2; k++) {
        ctx.save();
        ctx.rotate(tilt * (k === 0 ? 0.35 : -0.45) + p * Math.PI * (k === 0 ? 1 : -0.7));
        ctx.strokeStyle = k === 0 ? 'rgba(244, 206, 114, 0.85)' : 'rgba(196, 165, 245, 0.55)';
        ctx.lineWidth = 2.6;
        ctx.shadowColor = '#E6B84C';
        ctx.shadowBlur = 12;
        ctx.beginPath();
        ctx.ellipse(0, 0, bw * (0.46 - k * 0.1), bh * (0.38 - k * 0.06), 0, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      }
    } else if (L.id === 'drop') {
      ctx.translate(cx, cy);
      ctx.rotate((ev.rotation * Math.PI) / 180);
      const st = L.props?.stretch ?? 1.4;
      const wD = bw * 0.38;
      const hD = bh * 0.52 * Math.min(1.6, 0.7 + st * 0.3);
      const grad = ctx.createRadialGradient(-wD * 0.25, hD * 0.1, wD * 0.08, 0, 0, hD * 1.1);
      grad.addColorStop(0, '#FFF8D6');
      grad.addColorStop(0.28, '#F2C357');
      grad.addColorStop(0.75, '#B67618');
      grad.addColorStop(1, '#4B2B06');
      ctx.shadowColor = 'rgba(245, 195, 75, 0.65)';
      ctx.shadowBlur = 22;
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(0, -hD);
      ctx.bezierCurveTo(wD * 1.05, -hD * 0.12, wD * 1.15, hD * 0.78, 0, hD);
      ctx.bezierCurveTo(-wD * 1.15, hD * 0.78, -wD * 1.05, -hD * 0.12, 0, -hD);
      ctx.closePath();
      ctx.fill();
      // Specular streak
      ctx.fillStyle = 'rgba(255,255,255,0.68)';
      ctx.beginPath();
      ctx.ellipse(-wD * 0.28, hD * 0.15, wD * 0.14, hD * 0.26, -0.25, 0, Math.PI * 2);
      ctx.fill();
    } else if (L.id === 'bottle') {
      ctx.translate(cx, cy);
      ctx.rotate((ev.rotation * Math.PI) / 180);
      const bW = bw * 0.56;
      const bH = bh * 0.64;
      const orb = ((L.props?.orbit ?? 15) / 90) * 0.18;
      const bodyW = bW * (1 - orb * Math.sin(p * Math.PI));

      // Floor reflection
      ctx.save();
      ctx.globalAlpha = 0.22 * ev.opacity;
      ctx.scale(1, -0.35);
      ctx.translate(0, -bH * 2.85);
      ctx.fillStyle = '#D9A23F';
      ctx.beginPath();
      ctx.roundRect(-bodyW / 2, -bH * 0.35, bodyW, bH * 0.85, 16);
      ctx.fill();
      ctx.restore();

      // Crystal outer glass
      const glass = ctx.createLinearGradient(-bodyW / 2, -bH / 2, bodyW / 2, bH / 2);
      glass.addColorStop(0, 'rgba(255,255,255,0.28)');
      glass.addColorStop(0.25, 'rgba(240,198,108,0.42)');
      glass.addColorStop(0.75, 'rgba(184,124,38,0.52)');
      glass.addColorStop(1, 'rgba(255,244,210,0.34)');
      ctx.fillStyle = glass;
      ctx.strokeStyle = 'rgba(255, 244, 214, 0.72)';
      ctx.lineWidth = 2.2;
      ctx.shadowColor = 'rgba(232, 180, 74, 0.32)';
      ctx.shadowBlur = 24;
      ctx.beginPath();
      ctx.roundRect(-bodyW / 2, -bH * 0.24, bodyW, bH * 0.74, 18);
      ctx.fill();
      ctx.stroke();

      // Liquid amber interior
      const liq = ctx.createLinearGradient(0, -bH * 0.08, 0, bH * 0.45);
      liq.addColorStop(0, 'rgba(246, 202, 92, 0.86)');
      liq.addColorStop(1, 'rgba(146, 86, 18, 0.92)');
      ctx.fillStyle = liq;
      ctx.beginPath();
      ctx.roundRect(-bodyW * 0.42, -bH * 0.06, bodyW * 0.84, bH * 0.50, 12);
      ctx.fill();

      // Neck & metallic gold cap
      const capW = bodyW * 0.34;
      ctx.fillStyle = '#E8BE5E';
      ctx.beginPath();
      ctx.roundRect(-capW * 0.55, -bH * 0.35, capW * 1.1, bH * 0.13, 4);
      ctx.fill();
      const capGrad = ctx.createLinearGradient(-capW / 2, 0, capW / 2, 0);
      capGrad.addColorStop(0, '#8E5E14');
      capGrad.addColorStop(0.35, '#FFF0B8');
      capGrad.addColorStop(0.7, '#D8A23B');
      capGrad.addColorStop(1, '#5D3B09');
      ctx.fillStyle = capGrad;
      ctx.beginPath();
      ctx.roundRect(-capW * 0.82, -bH * 0.56, capW * 1.64, bH * 0.22, 6);
      ctx.fill();

      // Label plate
      ctx.shadowBlur = 0;
      ctx.fillStyle = 'rgba(15, 14, 13, 0.86)';
      ctx.strokeStyle = 'rgba(240, 202, 114, 0.85)';
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.roundRect(-bodyW * 0.34, -bH * 0.02, bodyW * 0.68, bH * 0.24, 5);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#F7DF9C';
      ctx.font = `700 ${Math.max(10, Math.round(bodyW * 0.13))}px "Plus Jakarta Sans", sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText('ORVELLE', 0, bH * 0.1);
    } else if (L.id === 'ribbon') {
      ctx.strokeStyle = L.style?.fill || '#E57D93';
      ctx.lineWidth = Math.max(5, bh * 0.18);
      ctx.lineCap = 'round';
      ctx.shadowColor = 'rgba(229, 125, 147, 0.55)';
      ctx.shadowBlur = 14;
      ctx.beginPath();
      for (let i = 0; i <= 24; i++) {
        const s = i / 24;
        const rx = cx - bw * 0.45 + s * bw * 0.9;
        const ry = cy + Math.sin(s * Math.PI * 2.5 + p * Math.PI * 3) * bh * 0.45;
        if (i === 0) ctx.moveTo(rx, ry);
        else ctx.lineTo(rx, ry);
      }
      ctx.stroke();
    } else if (L.id === 'petals') {
      const count = 14;
      for (let i = 0; i < count; i++) {
        const seed = i * 1.618;
        const px = cx + (((i / count) - 0.5) * bw * 1.1) + Math.sin(p * 4 + seed) * 26;
        const py = cy + (((p * 1.3 + (i * 0.17)) % 1) - 0.5) * bh * 1.4;
        const rot = p * 3.5 + seed * 2;
        ctx.save();
        ctx.translate(px, py);
        ctx.rotate(rot);
        const pg = ctx.createLinearGradient(-10, -6, 10, 6);
        pg.addColorStop(0, '#E14A6A');
        pg.addColorStop(1, '#7A162C');
        ctx.fillStyle = pg;
        ctx.beginPath();
        ctx.ellipse(0, 0, 11, 6, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
    } else {
      // Fallback for user-added layers (shapes, text, images) inside code scene
      state.drawDefaultLayer(ctx, L, ev, W, H);
    }
    ctx.restore();
  }
  ctx.restore();
}
"""

ORVELLE_LAYERS_DEF = [
    dict(
        id="drop", name="Gold drop", kind="code_element", thumb="/demo-assets/layers/drop.jpg",
        color="#5E9BE6", start=0.0, end=2.4, base=[0.05, 0.6, 1.6, 2.25],
        box=RectPct(x=30, y=4, w=40, h=34), path=[[50, 6], [46, 18], [56, 30], [50, 42]],
        props=MotionLayerProps(stretch=1.8, orbit=0, speed=1.0, easing="cubic", bez=[0.55, 0, 0.85, 0.35]),
        style=MotionLayerStyle(shape="drop", fill="#E8B84A", fill2="#70430B", glow=16),
    ),
    dict(
        id="rings", name="Orbit rings", kind="code_element", thumb="/demo-assets/layers/rings.jpg",
        color="#9C83E3", start=0.0, end=1.4, base=[0.05, 0.55, 1.3],
        box=RectPct(x=10, y=6, w=80, h=30), path=[[22, 22], [32, 4], [68, 4], [78, 22]],
        props=MotionLayerProps(stretch=1.0, orbit=45, speed=1.0, preset="orbit", easing="out", bez=[0, 0, 0.58, 1]),
        style=MotionLayerStyle(shape="ring", fill="#E8C266"),
    ),
    dict(
        id="ripple", name="Gold ripple", kind="code_element", thumb="/demo-assets/layers/ripple.jpg",
        color="#E2AE3B", start=0.4, end=2.8, base=[0.5, 1.2, 2.0, 2.7],
        box=RectPct(x=2, y=56, w=96, h=32), path=[[50, 72], [50, 72], [50, 72], [50, 72]],
        props=MotionLayerProps(stretch=1.2, orbit=0, speed=1.0, easing="inout", bez=[0.42, 0, 0.58, 1]),
        style=MotionLayerStyle(shape="ring", fill="#E2AE3B"),
    ),
    dict(
        id="bottle", name="Perfume bottle", kind="code_element", thumb="/demo-assets/layers/bottle.jpg",
        color="#2FB2B4", start=1.8, end=10.0, base=[2.0, 3.4, 5.0, 7.0, 9.4],
        box=RectPct(x=14, y=22, w=72, h=58), path=[[50, 74], [56, 62], [54, 54], [50, 52]],
        props=MotionLayerProps(stretch=1.0, orbit=15, speed=1.0, preset="float", easing="cubic", bez=[0.25, 0.1, 0.25, 1]),
        style=MotionLayerStyle(shape="bottle", fill="#D9A23F"),
    ),
    dict(
        id="ribbon", name="Silk ribbon", kind="code_element", thumb="/demo-assets/layers/ribbon.jpg",
        color="#E57D93", start=6.2, end=9.2, base=[6.4, 7.6, 8.8],
        box=RectPct(x=12, y=38, w=76, h=18), path=[[16, 52], [36, 32], [64, 68], [84, 46]],
        props=MotionLayerProps(stretch=1.0, orbit=0, speed=1.0, easing="inout", bez=[0.42, 0, 0.58, 1]),
        style=MotionLayerStyle(shape="ribbon", fill="#E57D93"),
    ),
    dict(
        id="petals", name="Rose petals", kind="code_element", thumb="/demo-assets/layers/petals.jpg",
        color="#7CC495", start=5.4, end=10.0, base=[5.8, 7.6, 9.4],
        box=RectPct(x=4, y=8, w=92, h=46), path=[[82, 16], [62, 30], [38, 22], [18, 44]],
        props=MotionLayerProps(stretch=1.0, orbit=0, speed=0.8, easing="linear", bez=[0, 0, 1, 1]),
        style=MotionLayerStyle(shape="blob", fill="#E14A6A"),
    ),
    dict(
        id="camera", name="Camera", kind="camera", icon="camera",
        color="#93A2AC", start=0.0, end=10.0, base=[0.0, 2.5, 5.0, 7.5, 9.9],
        box=RectPct(x=3, y=2, w=94, h=96), path=[[50, 54], [50, 52], [50, 50], [50, 48]],
        props=MotionLayerProps(stretch=1.0, orbit=0, speed=1.0, easing="inout", bez=[0.42, 0, 0.58, 1]),
    ),
]

LIFE_CHAPTERS = [
    ("Birth", 0.0, 1.9, "#5A6DB5"),
    ("First steps", 1.9, 5.0, "#DC8FAE"),
    ("Childhood", 5.0, 6.95, "#5FA9DA"),
    ("Youth", 6.95, 8.1, "#D9A23F"),
    ("Love", 8.1, 10.0, "#E07A4A"),
    ("Family", 10.0, 12.6, "#B86A35"),
    ("Later years", 12.6, 15.0, "#7F95B2"),
]

LIFE_KF_DATA = [
    (0.48, "Starlit field", "A quiet meadow at night, one star drifting down toward the grass"),
    (0.87, "Birth", "A newborn curled inside a glowing ring of light above the meadow"),
    (1.52, "First crawl", "The baby crawls through dark grass under a starry sky"),
    (2.36, "Spring dawn", "Cherry blossoms at dawn, the baby crawling across the meadow"),
    (3.00, "Crawling on", "The baby crawls forward as petals drift through pink light"),
    (3.63, "Standing up", "The baby pushes up and stands for the first time"),
    (4.07, "First steps", "A toddler takes first unsteady steps under the cherry tree"),
    (4.41, "Wobble", "The toddler crouches to steady himself, sun on the horizon"),
    (5.33, "Kite day", "A boy runs with a red kite between blooming trees, bright noon sky"),
    (6.26, "Running free", "The boy sprints across the grass, kite trailing behind"),
    (6.72, "Growing up", "A teenager walks across the meadow, the kite gone"),
    (7.10, "Turning season", "A young man walks on as the trees turn from blossom to amber"),
    (7.48, "First sight", "At golden hour, a young woman appears across the field"),
    (7.89, "Drawing near", "The two walk toward each other, the sun low between them"),
    (8.30, "Reaching out", "They reach out, hands almost touching against the sunset"),
    (8.635, "Hands meet", "Their hands meet in front of the setting sun"),
    (8.97, "Face to face", "The couple stands face to face, smiling"),
    (9.36, "Side by side", "The couple walks hand in hand through autumn grass"),
    (9.75, "Walking on", "Walking together, a small light flickers at their feet"),
    (9.915, "A spark", "A burst of light blooms in the grass between them"),
    (10.08, "Autumn adventure", "A family walking into the sunset, a small child in a yellow jacket between them"),
    (10.41, "Family walk", "The family of three walks into the sunset"),
    (10.86, "Swing", "The parents swing the child up between them"),
    (11.31, "Lifted high", "The child flies higher, laughing, leaves in the air"),
    (11.715, "Running ahead", "The child runs ahead through falling autumn leaves"),
    (12.12, "Late autumn", "Bare trees and a park bench, the child racing ahead"),
    (12.465, "Reaching up", "The child reaches toward a streetlamp as dusk falls"),
    (12.81, "All grown", "The child is now tall, standing by the lamp as his parents walk past"),
    (13.17, "First snow", "Snow falls; the parents rest on a bench as their son walks off"),
    (13.53, "Leaving home", "The son waves and walks away into the snowy evening"),
    (14.01, "Winter night", "Under the lamplight, the ageing couple sits close in the snow"),
    (14.49, "Together, still", "An elderly couple on the bench under a full moon"),
]


def project_dir(pid: str) -> Path:
    safe = "".join(ch for ch in pid if ch.isalnum() or ch in "-_")
    if not safe:
        raise ValueError("Invalid project id")
    return config.PROJECTS_DIR / safe


def project_json_path(pid: str) -> Path:
    return project_dir(pid) / "project.json"


def resolve_media_path(url: str) -> Path:
    """Safely map /demo-assets/... or /data/... URLs to local filesystem paths."""
    clean = url.split("?", 1)[0]
    if clean.startswith("/demo-assets/"):
        rel = clean[len("/demo-assets/") :]
        target = (config.LEGACY_ASSETS_DIR / rel).resolve()
        if not str(target).startswith(str(config.LEGACY_ASSETS_DIR.resolve())):
            raise ValueError("Path traversal blocked")
        return target
    if clean.startswith("/data/"):
        rel = clean[len("/data/") :]
        target = (config.DATA_DIR / rel).resolve()
        if not str(target).startswith(str(config.DATA_DIR.resolve())):
            raise ValueError("Path traversal blocked")
        return target
    raise ValueError(f"Unsupported media URL: {url}")


def _build_orvelle_motion() -> MotionSceneState:
    layers = []
    for d in ORVELLE_LAYERS_DEF:
        item = MotionLayer(**d)
        item.box0 = copy.deepcopy(item.box)
        layers.append(item)
    return MotionSceneState(
        renderer="code_sandbox",
        width=504,
        height=896,
        fps=20,
        dur=10.0,
        bg_type="gradient",
        bg_color="#090B0E",
        bg_color2="#171411",
        layers=layers,
        code=ORVELLE_CODE_SCENE,
        code_runtime="canvas2d",
        structure=0.65,
        prompt="Luxury perfume film: crystal bottle, liquid gold, red rose petals on black marble, soft studio light",
        seed=20417,
        last_motion_video_url="/demo-assets/video/perfume_original.mp4",
        last_render_url="/demo-assets/video/perfume_edited.mp4",
    )


def _build_bounce_motion(dur: float = 5.0, width: int = 960, height: int = 540) -> MotionSceneState:
    """Novice 2D Canvas Composer scene matching ProjectPPT Slides 10-11."""
    layers = [
        MotionLayer(
            id="ground", name="Ground", kind="shape", color="#5B8EA3",
            start=0.0, end=dur, base=[0.0, dur],
            box=RectPct(x=6, y=72, w=88, h=18), box0=RectPct(x=6, y=72, w=88, h=18),
            path=[[50, 81], [50, 81], [50, 81], [50, 81]],
            props=MotionLayerProps(preset="none", easing="linear", bez=[0, 0, 1, 1]),
            style=MotionLayerStyle(shape="rounded", fill="#D5E6EE", fill2="#B7D2DF", stroke="#6E99AE", stroke_width=2, radius=10),
        ),
        MotionLayer(
            id="sun", name="Sun", kind="shape", color="#E89A3C",
            start=0.0, end=dur, base=[0.0, round(dur * 0.45, 2), dur],
            box=RectPct(x=16, y=34, w=14, h=24), box0=RectPct(x=16, y=34, w=14, h=24),
            path=[[23, 48], [44, 14], [64, 18], [76, 42]],
            props=MotionLayerProps(stretch=1.0, orbit=18, speed=1.0, preset="bounce", easing="cubic", bez=[0.25, 0.85, 0.35, 1.0]),
            style=MotionLayerStyle(shape="circle", fill="#F29B38", fill2="#D96B1B", glow=18),
        ),
        MotionLayer(
            id="character", name="Character", kind="shape", color="#B8A3E8",
            start=0.0, end=dur, base=[0.0, round(dur * 0.5, 2), dur],
            box=RectPct(x=54, y=38, w=18, h=36), box0=RectPct(x=54, y=38, w=18, h=36),
            path=[[63, 56], [56, 54], [46, 54], [38, 56]],
            props=MotionLayerProps(stretch=1.0, orbit=0, speed=1.0, preset="walk", easing="inout", bez=[0.42, 0, 0.58, 1]),
            style=MotionLayerStyle(shape="rounded", fill="#C9B7F2", fill2="#8D75C9", stroke="#6F57AD", stroke_width=2, radius=14),
        ),
        MotionLayer(
            id="title", name="Caption", kind="text", icon="text", color="#0B8D94",
            start=0.0, end=dur, base=[0.0, round(dur * 0.3, 2), dur],
            box=RectPct(x=16, y=8, w=68, h=12), box0=RectPct(x=16, y=8, w=68, h=12),
            path=[[50, 14], [50, 14], [50, 14], [50, 14]],
            props=MotionLayerProps(preset="float", easing="out", bez=[0, 0, 0.58, 1]),
            style=MotionLayerStyle(fill="#14232A", text="Direct Motion Preview", font_size=34, font_weight=800),
        ),
        MotionLayer(
            id="camera", name="Camera", kind="camera", icon="camera", color="#93A2AC",
            start=0.0, end=dur, base=[0.0, round(dur * 0.5, 2), dur],
            box=RectPct(x=3, y=3, w=94, h=94), box0=RectPct(x=3, y=3, w=94, h=94),
            path=[[50, 50], [50, 50], [50, 50], [50, 50]],
            props=MotionLayerProps(easing="inout", bez=[0.42, 0, 0.58, 1]),
        ),
    ]
    return MotionSceneState(
        renderer="canvas2d",
        width=width,
        height=height,
        fps=20,
        dur=dur,
        bg_type="gradient",
        bg_color="#F5F9FB",
        bg_color2="#E2EDF2",
        layers=layers,
        structure=0.70,
        prompt="Warm Pixar-inspired miniature stop-motion scene, soft daylight, tactile clay materials",
        seed=10421,
    )


def _build_life_keyframes() -> KeyframeStoryboardState:
    chapters = [ChapterItem(**{"from": f, "to": t, "name": n, "color": c}) for n, f, t, c in LIFE_CHAPTERS]
    frames: list[KeyframeItem] = []
    for idx, (t, name, prompt) in enumerate(LIFE_KF_DATA, start=1):
        kf_id = f"kf{idx:02d}"
        reg = FrameRegion(x=41.5, y=45.0, w=12.5, h=37.0) if idx == 21 else None
        frames.append(
            KeyframeItem(
                id=kf_id,
                src=f"/demo-assets/kf/{kf_id}.jpg",
                thumb=f"/demo-assets/thumb/{kf_id}.jpg",
                t=t,
                t0=t,
                name=name,
                prompt=prompt,
                keep=True,
                region=reg,
            )
        )
    return KeyframeStoryboardState(
        width=960,
        height=540,
        fps=20,
        dur=15.0,
        chapters=chapters,
        frames=frames,
        animatic_url="/demo-assets/video/life.mp4",
        crossfade_url="/demo-assets/video/life-video-crossfade-32.mp4",
        last_render_url="/demo-assets/video/life-video-32frame-5.mp4",
        seed=42019,
    )


def _build_mini_keyframes() -> KeyframeStoryboardState:
    """Compact 4-keyframe storyboard for fast starter testing."""
    picks = [0, 8, 20, 31]
    chapters = [
        ChapterItem(**{"from": 0.0, "to": 2.5, "name": "Opening", "color": "#5A6DB5"}),
        ChapterItem(**{"from": 2.5, "to": 5.0, "name": "Journey", "color": "#E07A4A"}),
    ]
    times = [0.4, 1.8, 3.3, 4.6]
    frames = []
    for idx, (orig_i, t) in enumerate(zip(picks, times), start=1):
        _, name, prompt = LIFE_KF_DATA[orig_i]
        orig_id = f"kf{orig_i + 1:02d}"
        frames.append(
            KeyframeItem(
                id=f"kf{idx:02d}",
                src=f"/demo-assets/kf/{orig_id}.jpg",
                thumb=f"/demo-assets/thumb/{orig_id}.jpg",
                t=t,
                t0=t,
                name=name,
                prompt=prompt,
                keep=True,
                region=FrameRegion(x=41.5, y=45.0, w=12.5, h=37.0) if idx == 3 else None,
            )
        )
    return KeyframeStoryboardState(
        width=960,
        height=540,
        fps=20,
        dur=5.0,
        chapters=chapters,
        frames=frames,
    )


def _starter_assets() -> list[AssetRecord]:
    now = time.time()
    return [
        AssetRecord(
            id="demo_perfume_orig", name="perfume_original.mp4", kind="video", role="source",
            url="/demo-assets/video/perfume_original.mp4", thumb_url="/demo-assets/video/perfume_original.jpg",
            meta="Motion graphic · 10.0 s · 504×896 · 20 fps", width=504, height=896, duration=10.0, created_at=now,
        ),
        AssetRecord(
            id="demo_perfume_v2v", name="perfume_edited.mp4", kind="video", role="render",
            url="/demo-assets/video/perfume_edited.mp4", thumb_url="/demo-assets/video/perfume_edited.jpg",
            meta="V2V reference render · 10.0 s · 504×896", width=504, height=896, duration=10.0, created_at=now,
        ),
        AssetRecord(
            id="demo_life_anim", name="life.mp4", kind="video", role="reference",
            url="/demo-assets/video/life.mp4", meta="Animatic · 15.0 s · 960×540",
            width=960, height=540, duration=15.0, created_at=now,
        ),
        AssetRecord(
            id="demo_life_xfade", name="life-video-crossfade-32.mp4", kind="video", role="draft",
            url="/demo-assets/video/life-video-crossfade-32.mp4", meta="Crossfade draft · 15.0 s · 960×540",
            width=960, height=540, duration=15.0, created_at=now,
        ),
        AssetRecord(
            id="demo_life_i2v", name="life-video-32frame-5.mp4", kind="video", role="render",
            url="/demo-assets/video/life-video-32frame-5.mp4", meta="I2V reference render · 15.0 s · 960×540",
            width=960, height=540, duration=15.0, created_at=now,
        ),
    ]


def save_project(doc: ProjectDocument) -> ProjectDocument:
    doc.updated_at = time.time()
    pdir = project_dir(doc.id)
    pdir.mkdir(parents=True, exist_ok=True)
    tmp = pdir / "project.json.tmp"
    target = pdir / "project.json"
    tmp.write_text(doc.model_dump_json(indent=2, by_alias=True), encoding="utf-8")
    tmp.replace(target)
    return doc


def load_project(pid: str) -> ProjectDocument:
    path = project_json_path(pid)
    if not path.exists():
        raise FileNotFoundError(f"Project not found: {pid}")
    return ProjectDocument.model_validate_json(path.read_text(encoding="utf-8"))


def list_projects() -> list[ProjectSummary]:
    config.ensure_dirs()
    out: list[ProjectSummary] = []
    for pdir in sorted(config.PROJECTS_DIR.iterdir()):
        pfile = pdir / "project.json"
        if not pfile.exists():
            continue
        try:
            doc = ProjectDocument.model_validate_json(pfile.read_text(encoding="utf-8"))
            out.append(
                ProjectSummary(
                    id=doc.id,
                    name=doc.name,
                    description=doc.description,
                    default_mode=doc.default_mode,
                    updated_at=doc.updated_at,
                    layer_count=len(doc.motion.layers),
                    frame_count=len(doc.keyframes.frames),
                    render_count=len(doc.renders),
                )
            )
        except Exception:
            continue
    out.sort(key=lambda x: x.updated_at, reverse=True)
    return out


def delete_project(pid: str) -> None:
    pdir = project_dir(pid)
    if pdir.exists():
        shutil.rmtree(pdir)


def create_project(req: CreateProjectRequest, forced_id: str | None = None) -> ProjectDocument:
    now = time.time()
    pid = forced_id or f"proj_{uuid.uuid4().hex[:8]}"
    aspect_dims = {"16:9": (960, 540), "9:16": (504, 896), "1:1": (720, 720)}
    w, h = aspect_dims.get(req.aspect, (960, 540))

    if req.template == "orvelle_demo":
        motion = _build_orvelle_motion()
        keyframes = _build_life_keyframes()
        assets = _starter_assets()
    elif req.template == "bounce_demo":
        motion = _build_bounce_motion(dur=req.dur, width=w, height=h)
        keyframes = _build_mini_keyframes()
        assets = []
    elif req.template == "life_demo":
        motion = _build_bounce_motion(dur=5.0, width=960, height=540)
        keyframes = _build_life_keyframes()
        assets = _starter_assets()
    elif req.template == "blank_code":
        from backend.providers.mock_motion import generate_code_sandbox_from_layers

        motion = _build_bounce_motion(dur=req.dur, width=w, height=h)
        motion.renderer = "code_sandbox"
        motion.bg_color = "#0F1518"
        motion.bg_color2 = "#1D2C34"
        motion.code = generate_code_sandbox_from_layers(motion)
        keyframes = _build_mini_keyframes()
        assets = []
    else:  # blank_canvas
        motion = MotionSceneState(
            renderer="canvas2d",
            width=w,
            height=h,
            fps=20,
            dur=req.dur,
            bg_type="gradient",
            bg_color="#F5F8FA",
            bg_color2="#DCE6EC",
            layers=[
                MotionLayer(
                    id="ball", name="Circle", kind="shape", color="#0B8D94",
                    start=0.0, end=req.dur, base=[0.0, round(req.dur * 0.5, 2), req.dur],
                    box=RectPct(x=18, y=38, w=16, h=24), box0=RectPct(x=18, y=38, w=16, h=24),
                    path=[[26, 50], [44, 24], [62, 24], [78, 50]],
                    props=MotionLayerProps(preset="bounce", easing="inout", bez=[0.42, 0, 0.58, 1]),
                    style=MotionLayerStyle(shape="circle", fill="#0B8D94", fill2="#05545A", glow=10),
                ),
                MotionLayer(
                    id="camera", name="Camera", kind="camera", icon="camera", color="#93A2AC",
                    start=0.0, end=req.dur, base=[0.0, round(req.dur * 0.5, 2), req.dur],
                    box=RectPct(x=3, y=3, w=94, h=94), box0=RectPct(x=3, y=3, w=94, h=94),
                    path=[[50, 50], [50, 50], [50, 50], [50, 50]],
                ),
            ],
        )
        keyframes = _build_mini_keyframes()
        assets = []

    doc = ProjectDocument(
        id=pid,
        name=req.name,
        description=req.description,
        default_mode=req.default_mode,
        created_at=now,
        updated_at=now,
        motion=motion,
        keyframes=keyframes,
        assets=assets,
    )
    return save_project(doc)


def ensure_starter_projects() -> None:
    config.ensure_dirs()
    if list(config.PROJECTS_DIR.glob("*/project.json")):
        return
    create_project(
        CreateProjectRequest(
            name="Orvelle · Première Goutte",
            description="Code-driven luxury perfume motion scene (Mode A) + A Life in 15 Seconds 32-keyframe storyboard (Mode B).",
            default_mode="motion",
            template="orvelle_demo",
            aspect="9:16",
            dur=10.0,
        ),
        forced_id="demo-orvelle",
    )
    create_project(
        CreateProjectRequest(
            name="Sun & Character · 2D Composer",
            description="Novice 2D canvas motion-graphic starter with Bounce/Walk presets and editable Bezier paths.",
            default_mode="motion",
            template="bounce_demo",
            aspect="16:9",
            dur=5.0,
        ),
        forced_id="demo-bounce",
    )
