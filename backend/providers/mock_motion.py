"""Deterministic local Motion Agent (works offline with zero API keys).

Parses natural-language authoring & revision prompts into clean parametric 2D Canvas
or sandboxed JS code scenes so the full Compose -> Direct Motion -> Preview -> V2V
workflow works immediately before hooking up an external LLM.
"""

from __future__ import annotations

import copy
import re
import time

from backend.providers.base import MotionAgentProvider, ProviderMeta
from backend.schemas import (
    MotionLayer,
    MotionLayerProps,
    MotionLayerStyle,
    MotionSceneState,
    RectPct,
)

COLOR_WORDS = {
    "red": "#E55353",
    "crimson": "#D63A4B",
    "orange": "#F28B30",
    "gold": "#E6B43A",
    "golden": "#E6B43A",
    "yellow": "#F5CB42",
    "green": "#3BB273",
    "emerald": "#1F9D6E",
    "teal": "#0B8D94",
    "cyan": "#38C6CD",
    "blue": "#3B82F6",
    "navy": "#1E3A8A",
    "purple": "#8B5CF6",
    "violet": "#9C83E3",
    "lavender": "#C6B7F5",
    "pink": "#EC6FA0",
    "rose": "#E57D93",
    "white": "#FFFFFF",
    "silver": "#CBD5E1",
    "black": "#111827",
}

PRESET_WORDS = {
    "bounce": "bounce",
    "bouncing": "bounce",
    "hop": "bounce",
    "jump": "bounce",
    "walk": "walk",
    "walking": "walk",
    "stroll": "walk",
    "spin": "spin",
    "spinning": "spin",
    "rotate": "spin",
    "orbit": "orbit",
    "orbiting": "orbit",
    "float": "float",
    "floating": "float",
    "drift": "float",
    "pulse": "pulse",
    "pulsing": "pulse",
    "glow": "pulse",
}

SHAPE_WORDS = {
    "sun": "circle",
    "ball": "circle",
    "orb": "circle",
    "circle": "circle",
    "planet": "circle",
    "moon": "circle",
    "drop": "drop",
    "droplet": "drop",
    "bottle": "bottle",
    "star": "star",
    "sparkle": "star",
    "ring": "ring",
    "halo": "ring",
    "arrow": "arrow",
    "triangle": "triangle",
    "mountain": "triangle",
    "ribbon": "ribbon",
    "wave": "ribbon",
    "cloud": "blob",
    "character": "rounded",
    "card": "rounded",
    "box": "rounded",
    "square": "rect",
    "ground": "rect",
    "bar": "rect",
}


def _extract_color(text: str, default: str = "#38C6CD") -> str:
    low = text.lower()
    for word, hx in COLOR_WORDS.items():
        if re.search(rf"\b{word}\b", low):
            return hx
    return default


def _extract_preset(text: str, default: str = "none") -> str:
    low = text.lower()
    for word, preset in PRESET_WORDS.items():
        if re.search(rf"\b{word}\b", low):
            return preset
    return default


def _extract_shape(text: str, default: str = "circle") -> str:
    low = text.lower()
    for word, shp in SHAPE_WORDS.items():
        if re.search(rf"\b{word}\b", low):
            return shp
    return default


def generate_code_sandbox_from_layers(scene: MotionSceneState) -> str:
    """Compile the current parametric layers into an inspectable, live-editable JS Canvas module."""
    return """// Parameterized Motion Code Scene (Canvas 2D)
// Direct manipulation in the Studio UI updates `state.layers` in real time.
// You can edit this code directly or ask the AI Agent to modify it.
export function render(ctx, t, dur, state) {
  const W = ctx.canvas.width;
  const H = ctx.canvas.height;
  const bg = ctx.createLinearGradient(0, 0, 0, H);
  bg.addColorStop(0, state.bg_color || '#0F1518');
  bg.addColorStop(1, state.bg_color2 || '#1A2B34');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  // Ambient studio floor reflection
  const floorY = H * 0.78;
  const floorGrad = ctx.createLinearGradient(0, floorY, 0, H);
  floorGrad.addColorStop(0, 'rgba(255,255,255,0.08)');
  floorGrad.addColorStop(1, 'rgba(0,0,0,0.45)');
  ctx.fillStyle = floorGrad;
  ctx.fillRect(0, floorY, W, H - floorY);

  // Camera transform
  const cam = state.layers.find(l => l.kind === 'camera' && l.visible);
  ctx.save();
  if (cam) {
    const camPos = state.evalLayer(cam, t);
    const zoom = 1 + ((100 - cam.box.w) / 100) * 0.45 + Math.sin((t / Math.max(0.1, dur)) * Math.PI) * 0.03;
    ctx.translate(W / 2, H / 2);
    ctx.scale(zoom, zoom);
    ctx.translate(-W * (camPos.cx / 100), -H * (camPos.cy / 100));
  }

  for (const L of state.layers) {
    if (!L.visible || L.kind === 'camera') continue;
    if (t < L.start || t > L.end) continue;
    const ev = state.evalLayer(L, t);
    const cx = (ev.cx / 100) * W;
    const cy = (ev.cy / 100) * H;
    const bw = (ev.w / 100) * W;
    const bh = (ev.h / 100) * H;

    ctx.save();
    ctx.globalAlpha = ev.opacity;
    ctx.translate(cx, cy);
    ctx.rotate((ev.rotation * Math.PI) / 180);

    // Subtle specular bloom
    ctx.shadowColor = L.style?.fill || L.color || '#38C6CD';
    ctx.shadowBlur = 18;

    const shp = L.style?.shape || 'circle';
    const g = ctx.createRadialGradient(-bw * 0.18, -bh * 0.22, bw * 0.05, 0, 0, Math.max(bw, bh) * 0.65);
    g.addColorStop(0, '#FFFFFF');
    g.addColorStop(0.28, L.style?.fill || L.color || '#38C6CD');
    g.addColorStop(1, L.style?.fill2 || '#0B1F26');
    ctx.fillStyle = g;

    if (L.kind === 'text') {
      ctx.font = `${L.style?.font_weight || 700} ${Math.max(14, Math.round(bh * 0.55))}px "Plus Jakarta Sans", sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillStyle = L.style?.fill || '#FFFFFF';
      ctx.fillText(L.style?.text || L.name, 0, 0);
    } else if (shp === 'ring') {
      ctx.strokeStyle = L.style?.fill || L.color;
      ctx.lineWidth = Math.max(3, bh * 0.14);
      ctx.beginPath();
      ctx.ellipse(0, 0, bw * 0.46, bh * 0.36, 0, 0, Math.PI * 2);
      ctx.stroke();
    } else if (shp === 'drop') {
      ctx.beginPath();
      ctx.moveTo(0, -bh * 0.5);
      ctx.bezierCurveTo(bw * 0.48, -bh * 0.05, bw * 0.48, bh * 0.48, 0, bh * 0.5);
      ctx.bezierCurveTo(-bw * 0.48, bh * 0.48, -bw * 0.48, -bh * 0.05, 0, -bh * 0.5);
      ctx.closePath();
      ctx.fill();
    } else if (shp === 'rect' || shp === 'rounded') {
      const r = shp === 'rounded' ? Math.min(bw, bh) * 0.2 : 4;
      ctx.beginPath();
      ctx.roundRect(-bw / 2, -bh / 2, bw, bh, r);
      ctx.fill();
    } else {
      ctx.beginPath();
      ctx.ellipse(0, 0, bw / 2, bh / 2, 0, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }
  ctx.restore();
}
"""


class MockMotionAgentProvider(MotionAgentProvider):
    meta = ProviderMeta(
        id="mock",
        label="Local Rule-Based Motion Agent",
        kind="local_mock",
        note="Instant offline scene composer & natural-language motion editor (zero API cost).",
    )

    async def generate_or_edit_scene(
        self,
        prompt: str,
        current_scene: MotionSceneState,
        action: str = "edit",
        selected_layer_id: str | None = None,
    ) -> tuple[MotionSceneState, str]:
        scene = copy.deepcopy(current_scene)
        text = prompt.strip()
        low = text.lower()

        if action == "to_code" or "code mode" in low or "convert to code" in low:
            scene.renderer = "code_sandbox"
            if not scene.code:
                scene.code = generate_code_sandbox_from_layers(scene)
            return scene, "Converted scene to live parameterized Code Sandbox (JS Canvas 2D)."

        if action == "compose":
            return self._compose_from_prompt(text, scene)

        # Action == "edit"
        changes: list[str] = []

        # 1. Adding a new element if requested
        if any(w in low for w in ("add ", "create ", "insert ", "put ", "place ")):
            is_text = any(w in low for w in ("text", "title", "caption", "label", "heading"))
            color = _extract_color(text, "#F28B30" if "sun" in low else "#38C6CD")
            preset = _extract_preset(text, "float" if is_text else "bounce")
            shape = _extract_shape(text, "circle")
            uid = f"layer_{int(time.time() * 1000) % 100000}"

            quoted = re.findall(r"[\"“](.+?)[\"”]", text)
            if is_text:
                label = quoted[0] if quoted else "Title Card"
                new_layer = MotionLayer(
                    id=uid,
                    name=label[:24],
                    kind="text",
                    icon="text",
                    color=color,
                    start=0.0,
                    end=scene.dur,
                    base=[0.0, round(scene.dur * 0.5, 2), scene.dur],
                    box=RectPct(x=20, y=14, w=60, h=14),
                    box0=RectPct(x=20, y=14, w=60, h=14),
                    path=[[50, 26], [50, 21], [50, 19], [50, 18]],
                    props=MotionLayerProps(preset=preset, easing="out", bez=[0, 0, 0.58, 1]),
                    style=MotionLayerStyle(fill=color, text=label, font_size=38, font_weight=800),
                )
            else:
                name_guess = next((w.title() for w in SHAPE_WORDS if re.search(rf"\b{w}\b", low)), "Shape")
                new_layer = MotionLayer(
                    id=uid,
                    name=name_guess,
                    kind="shape",
                    icon="sparkle",
                    color=color,
                    start=0.0,
                    end=scene.dur,
                    base=[0.0, round(scene.dur * 0.5, 2), scene.dur],
                    box=RectPct(x=16, y=38, w=18, h=18),
                    box0=RectPct(x=16, y=38, w=18, h=18),
                    path=[[22, 54], [42, 22], [66, 22], [80, 54]],
                    props=MotionLayerProps(preset=preset, easing="inout", bez=[0.42, 0, 0.58, 1]),
                    style=MotionLayerStyle(shape=shape, fill=color, fill2="#0F1518", glow=12),
                )
            cam_idx = next((i for i, l in enumerate(scene.layers) if l.kind == "camera"), len(scene.layers))
            scene.layers.insert(cam_idx, new_layer)
            changes.append(f"Added {new_layer.name} ({preset})")

        # 2. Target an existing layer (mentioned by name, or currently selected)
        target = None
        for lyr in scene.layers:
            if lyr.name.lower() in low or lyr.id.lower() in low:
                target = lyr
                break
        if target is None and selected_layer_id:
            target = next((l for l in scene.layers if l.id == selected_layer_id), None)
        if target is None and scene.layers:
            target = scene.layers[0]

        if target and not changes:
            preset = _extract_preset(text, "")
            if preset:
                target.props.preset = preset  # type: ignore[assignment]
                changes.append(f"Set {target.name} preset → {preset}")
            if "faster" in low or "speed up" in low or "quick" in low:
                target.props.speed = min(2.0, round(target.props.speed * 1.35, 2))
                changes.append(f"Increased {target.name} speed to {target.props.speed}×")
            elif "slower" in low or "slow down" in low or "gentle" in low:
                target.props.speed = max(0.5, round(target.props.speed * 0.72, 2))
                changes.append(f"Slowed {target.name} speed to {target.props.speed}×")
            if "higher" in low or "up" in low or "rise" in low:
                target.box.y = max(4.0, round(target.box.y - 12.0, 1))
                if target.path:
                    target.path = [[p[0], max(4.0, round(p[1] - 14.0, 1))] for p in target.path]
                changes.append(f"Raised {target.name} trajectory")
            elif "lower" in low or "down" in low or "drop" in low:
                target.box.y = min(84.0, round(target.box.y + 12.0, 1))
                if target.path:
                    target.path = [[p[0], min(92.0, round(p[1] + 14.0, 1))] for p in target.path]
                changes.append(f"Lowered {target.name} trajectory")
            if "left" in low:
                if target.path:
                    target.path[-1][0] = max(6.0, round(target.path[-1][0] - 20.0, 1))
                changes.append(f"Shifted {target.name} endpoint left")
            elif "right" in low:
                if target.path:
                    target.path[-1][0] = min(94.0, round(target.path[-1][0] + 20.0, 1))
                changes.append(f"Shifted {target.name} endpoint right")
            if "bigger" in low or "larger" in low or "stretch" in low:
                target.props.stretch = min(2.0, round(target.props.stretch * 1.25, 2))
                target.box.w = min(95.0, round(target.box.w * 1.2, 1))
                target.box.h = min(95.0, round(target.box.h * 1.2, 1))
                changes.append(f"Scaled {target.name} larger")
            elif "smaller" in low or "shrink" in low:
                target.box.w = max(6.0, round(target.box.w * 0.8, 1))
                target.box.h = max(6.0, round(target.box.h * 0.8, 1))
                changes.append(f"Scaled {target.name} smaller")
            if "orbit" in low:
                target.props.orbit = min(90.0, max(25.0, target.props.orbit + 30.0))
                changes.append(f"Set {target.name} orbit to {target.props.orbit:.0f}°")

            col = _extract_color(text, "")
            if col:
                target.color = col
                target.style.fill = col
                changes.append(f"Recolored {target.name} to {col}")

        # 3. Also update V2V style prompt if stylistic cue detected
        if any(w in low for w in ("cinematic", "realistic", "neon", "pastel", "vintage", "clay", "watercolor", "3d")):
            scene.prompt = text[:200]
            changes.append("Updated V2V realism style prompt")

        if not changes:
            # Always perform a visible constructive adjustment so the user sees immediate feedback
            if target and target.path:
                target.path[1][1] = max(8.0, round(target.path[1][1] - 10.0, 1))
                target.path[2][1] = min(90.0, round(target.path[2][1] + 8.0, 1))
                target.props.easing = "cubic"
                target.props.bez = [0.22, 0.9, 0.36, 1.0]
                changes.append(f"Refined {target.name} arc & easing for '{text[:40]}'")
            else:
                changes.append(f"Logged creative direction: '{text[:50]}'")

        scene.agent_history.append({"ts": time.time(), "prompt": text, "summary": "; ".join(changes)})
        return scene, "; ".join(changes)

    def _compose_from_prompt(self, prompt: str, scene: MotionSceneState) -> tuple[MotionSceneState, str]:
        low = prompt.lower()
        dur = scene.dur
        primary_col = _extract_color(prompt, "#F28B30")
        preset = _extract_preset(prompt, "bounce")
        shape = _extract_shape(prompt, "circle")

        layers: list[MotionLayer] = [
            MotionLayer(
                id="ground",
                name="Horizon ground",
                kind="shape",
                color="#4B7B8C",
                start=0.0,
                end=dur,
                base=[0.0, dur],
                box=RectPct(x=4, y=72, w=92, h=22),
                box0=RectPct(x=4, y=72, w=92, h=22),
                path=[[50, 83], [50, 83], [50, 83], [50, 83]],
                props=MotionLayerProps(preset="none", easing="linear", bez=[0, 0, 1, 1]),
                style=MotionLayerStyle(shape="rounded", fill="#2A4652", fill2="#172A33", radius=14),
            ),
            MotionLayer(
                id="hero",
                name="Hero subject",
                kind="shape",
                color=primary_col,
                start=0.0,
                end=dur,
                base=[0.0, round(dur * 0.35, 2), round(dur * 0.7, 2), dur],
                box=RectPct(x=14, y=42, w=16, h=24),
                box0=RectPct(x=14, y=42, w=16, h=24),
                path=[[18, 56], [38, 16], [62, 16], [82, 56]],
                props=MotionLayerProps(preset=preset, easing="cubic", bez=[0.25, 0.85, 0.35, 1.0]),
                style=MotionLayerStyle(shape=shape, fill=primary_col, fill2="#1C2A32", glow=16),
            ),
            MotionLayer(
                id="accent",
                name="Orbit halo",
                kind="shape",
                color="#38C6CD",
                start=round(dur * 0.1, 2),
                end=dur,
                base=[round(dur * 0.1, 2), round(dur * 0.55, 2), dur],
                box=RectPct(x=58, y=20, w=22, h=22),
                box0=RectPct(x=58, y=20, w=22, h=22),
                path=[[70, 32], [58, 14], [42, 52], [30, 34]],
                props=MotionLayerProps(preset="orbit", orbit=38, easing="inout", bez=[0.42, 0, 0.58, 1]),
                style=MotionLayerStyle(shape="ring", fill="#38C6CD", stroke="#38C6CD", stroke_width=4),
            ),
            MotionLayer(
                id="title",
                name="Title banner",
                kind="text",
                icon="text",
                color="#FFFFFF",
                start=0.0,
                end=round(dur * 0.85, 2),
                base=[0.0, round(dur * 0.25, 2), round(dur * 0.85, 2)],
                box=RectPct(x=18, y=8, w=64, h=12),
                box0=RectPct(x=18, y=8, w=64, h=12),
                path=[[50, 16], [50, 12], [50, 12], [50, 12]],
                props=MotionLayerProps(preset="float", easing="out", bez=[0, 0, 0.58, 1]),
                style=MotionLayerStyle(fill="#F8FAFC", text=(prompt[:34] or "Motion Draft"), font_size=34, font_weight=800),
            ),
            MotionLayer(
                id="camera",
                name="Camera",
                kind="camera",
                icon="camera",
                color="#93A2AC",
                start=0.0,
                end=dur,
                base=[0.0, round(dur * 0.5, 2), dur],
                box=RectPct(x=4, y=4, w=92, h=92),
                box0=RectPct(x=4, y=4, w=92, h=92),
                path=[[50, 52], [50, 50], [50, 49], [50, 48]],
                props=MotionLayerProps(easing="inout", bez=[0.42, 0, 0.58, 1]),
            ),
        ]
        scene.layers = layers
        scene.prompt = f"Realistic studio render of: {prompt[:160]}"
        if "3d" in low or "code" in low or "shader" in low:
            scene.renderer = "code_sandbox"
            scene.code = generate_code_sandbox_from_layers(scene)
        summary = f"Composed 5 editable layers ({shape}, {preset} motion) from prompt."
        scene.agent_history.append({"ts": time.time(), "prompt": prompt, "summary": summary})
        return scene, summary
