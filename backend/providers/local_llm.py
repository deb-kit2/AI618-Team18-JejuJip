"""Local GPU Motion Agent powered by Qwen2.5-Coder-7B-Instruct on dedicated CUDA device."""

from __future__ import annotations

import asyncio
import copy
import json
import re
import threading
import time
from typing import Any

import torch

from backend import config
from backend.providers.base import MotionAgentProvider, ProviderMeta
from backend.providers.mock_motion import generate_code_sandbox_from_layers
from backend.schemas import (
    MotionLayer,
    MotionLayerProps,
    MotionLayerStyle,
    MotionSceneState,
    RectPct,
)

_LOCK = threading.Lock()
_MODEL: Any = None
_TOKENIZER: Any = None

EDIT_SYSTEM_PROMPT = """You are an Interactive Motion Graphics Director.
Given a user's edit request and a summary of existing layers, output ONLY a compact valid JSON patch object (NO markdown, NO prose, NO comments):
{
  "summary": "concise 1-sentence summary",
  "bg_color": "#hex or null",
  "bg_color2": "#hex or null",
  "prompt": "updated V2V realism prompt or null",
  "add_layers": [
    {
      "id": "short_slug",
      "name": "Layer Name",
      "kind": "shape",
      "color": "#F5CB42",
      "start": 0.0,
      "end": 5.0,
      "box": {"x": 14, "y": 14, "w": 16, "h": 16},
      "path": [[16, 20], [40, 12], [65, 14], [84, 22]],
      "props": {"stretch": 1.0, "orbit": 0, "speed": 1.0, "preset": "spin", "easing": "inout", "bez": [0.42, 0, 0.58, 1]},
      "style": {"shape": "star", "fill": "#F5CB42", "fill2": "#B87A14", "glow": 14, "text": "Title"}
    }
  ],
  "update_layers": [
    {"id": "existing_layer_id", "start": 0.4, "end": 4.2, "box": {"x": 20, "y": 20, "w": 18, "h": 18}, "path": [[16, 64], [34, 14], [64, 12], [82, 34]], "props": {"speed": 1.0, "preset": "float", "easing": "out"}}
  ],
  "remove_layer_ids": []
}
Rules:
- Output minified single-line JSON (no indentation or extra blank lines) for maximum speed.
- Only include layers you are adding or modifying! Never repeat unchanged layers.
- Coordinates are 0..100 percentages. `path` has 4 [x, y] points.
- Valid `kind`: "shape" | "text" | "particles".
- Valid `preset`: "none" | "bounce" | "walk" | "spin" | "orbit" | "float" | "pulse".
- Valid `shape`: "circle" | "rect" | "rounded" | "star" | "triangle" | "ring" | "arrow" | "drop" | "bottle" | "ribbon" | "blob".
"""

COMPOSE_SYSTEM_PROMPT = """You are an Interactive Motion Graphics Director composing a brand-new motion-graphic scene.
Output ONLY a compact valid JSON object (NO markdown, NO comments):
{
  "summary": "concise 1-sentence description",
  "bg_color": "#0F1518",
  "bg_color2": "#1D2C34",
  "prompt": "realistic V2V style prompt (<= 160 chars)",
  "layers": [
    {
      "id": "slug",
      "name": "Short Name",
      "kind": "shape" | "text" | "particles" | "camera",
      "color": "#hex",
      "start": 0.0,
      "end": 5.0,
      "box": {"x": 20, "y": 30, "w": 18, "h": 22},
      "path": [[24, 42], [44, 18], [62, 18], [78, 42]],
      "props": {"stretch": 1.0, "orbit": 0, "speed": 1.0, "preset": "bounce", "easing": "inout", "bez": [0.42, 0, 0.58, 1]},
      "style": {"shape": "circle", "fill": "#F29B38", "fill2": "#B85C14", "glow": 12, "text": "Title"}
    }
  ]
}
Keep 3 to 4 expressive layers plus a final camera layer. Output minified single-line JSON (no pretty-printing). All coords in 0..100%.
"""

CODE_SYSTEM_PROMPT = """You are a senior creative coder writing a parameterized HTML5 Canvas 2D motion scene.
Output ONLY a single JavaScript code block (no extra prose outside the code block):
```javascript
// SUMMARY: concise 1-sentence description of the visual style
export function render(ctx, t, dur, state) {
  ...
}
```
Rules for `render(ctx, t, dur, state)`:
- `const W = ctx.canvas.width, H = ctx.canvas.height;`
- Loop over `state.layers`: skip `!L.visible || L.kind === 'camera' || t < L.start || t > L.end`.
- Use `const ev = state.evalLayer(L, t)` which returns `{cx, cy, w, h, rotation, opacity, u, rawU}` in 0..100% coordinates so direct UI manipulation stays live!
- Use rich gradients, specular highlights, shadows, and clean Canvas 2D paths. No external imports.
"""


def _load_llm() -> tuple[Any, Any]:
    global _MODEL, _TOKENIZER
    if _MODEL is not None and _TOKENIZER is not None:
        return _MODEL, _TOKENIZER

    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = config.LOCAL_LLM_DEVICE if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if device.startswith("cuda") else torch.float32
    tok = AutoTokenizer.from_pretrained(config.LOCAL_LLM_MODEL, cache_dir=str(config.HF_CACHE_DIR))
    model = AutoModelForCausalLM.from_pretrained(
        config.LOCAL_LLM_MODEL,
        dtype=dtype,
        cache_dir=str(config.HF_CACHE_DIR),
    )
    model.to(device)
    model.eval()
    _TOKENIZER = tok
    _MODEL = model
    return _MODEL, _TOKENIZER


def is_loaded() -> bool:
    return _MODEL is not None


def _extract_json(raw: str) -> dict[str, Any]:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("Model output did not contain a JSON object")
    end = cleaned.rfind("}")
    blob = cleaned[start : end + 1] if end > start else cleaned[start:]
    blob_clean = re.sub(r",\s*([}\]])", r"\1", blob)

    # Attempt direct parse, then strict=False, then auto-close truncated JSON brackets
    candidates = [blob, blob_clean]
    # Balance unclosed brackets if truncated near max_new_tokens
    trimmed = re.sub(r",?\s*\"[^\"]*\"?\s*:?\s*[^,}\]]*$", "", blob_clean.rstrip())
    stack: list[str] = []
    in_str = False
    esc_flag = False
    for ch in trimmed:
        if esc_flag:
            esc_flag = False
            continue
        if ch == "\\" and in_str:
            esc_flag = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if not in_str:
            if ch == "{":
                stack.append("}")
            elif ch == "[":
                stack.append("]")
            elif ch in ("}", "]") and stack and stack[-1] == ch:
                stack.pop()
    if stack:
        candidates.append(re.sub(r",\s*([}\]])", r"\1", trimmed + "".join(reversed(stack))))

    for candidate in candidates:
        for strict in (True, False):
            try:
                return json.loads(candidate, strict=strict)
            except json.JSONDecodeError:
                continue
    raise ValueError(f"Could not parse JSON from model reply ({len(blob)} chars)")


def _extract_js_code(raw: str) -> tuple[str, str]:
    fence = re.search(r"```(?:javascript|js)?\s*([\s\S]*?)```", raw)
    code = (fence.group(1) if fence else raw).strip()
    summary = "Generated parameterized Canvas 2D code scene with Qwen2.5-Coder-7B"
    m = re.search(r"^//\s*SUMMARY:\s*(.+)$", code, flags=re.MULTILINE)
    if m:
        summary = m.group(1).strip()
    return code, summary


def _brief_scene(scene: MotionSceneState) -> dict[str, Any]:
    return {
        "dur": scene.dur,
        "width": scene.width,
        "height": scene.height,
        "bg_color": scene.bg_color,
        "bg_color2": scene.bg_color2,
        "prompt": scene.prompt,
        "layers": [
            {
                "id": l.id,
                "name": l.name,
                "kind": l.kind,
                "color": l.color,
                "start": l.start,
                "end": l.end,
                "box": l.box.model_dump(),
                "path": l.path,
                "preset": l.props.preset,
                "easing": l.props.easing,
                "bez": l.props.bez,
                "speed": l.props.speed,
                "shape": l.style.shape,
            }
            for l in scene.layers
        ],
    }


VALID_KINDS = {"shape", "text", "image", "particles", "camera", "code_element"}
VALID_PRESETS = {"none", "bounce", "walk", "spin", "orbit", "float", "pulse"}
VALID_EASINGS = {"linear", "in", "out", "inout", "cubic"}
VALID_SHAPES = {"circle", "rect", "rounded", "star", "triangle", "ring", "arrow", "drop", "bottle", "ribbon", "blob"}


def _num(val: Any, default: float) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _int(val: Any, default: int) -> int:
    if val is None:
        return default
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def _clean_dict(d: Any) -> dict[str, Any]:
    if not isinstance(d, dict):
        return {}
    return {k: v for k, v in d.items() if v is not None}


def _build_layer_from_dict(item: dict[str, Any], dur: float, prev: MotionLayer | None = None, idx: int = 0) -> MotionLayer:
    lid = str(item.get("id") or (prev.id if prev else f"lyr_{int(time.time()*1000)%10000}_{idx}"))
    kind = item.get("kind") or (prev.kind if prev else "shape")
    if kind not in VALID_KINDS:
        kind = "shape"

    start = max(0.0, min(dur - 0.1, _num(item.get("start"), prev.start if prev else 0.0)))
    end = max(start + 0.1, min(dur, _num(item.get("end"), prev.end if prev else dur)))

    raw_box = {**(prev.box.model_dump() if prev else {}), **_clean_dict(item.get("box"))}
    box = RectPct(
        x=_num(raw_box.get("x"), 20.0),
        y=_num(raw_box.get("y"), 30.0),
        w=max(4.0, _num(raw_box.get("w"), 18.0)),
        h=max(4.0, _num(raw_box.get("h"), 18.0)),
    )

    raw_path = item.get("path")
    if isinstance(raw_path, list) and len(raw_path) == 4 and all(isinstance(p, list) and len(p) == 2 and p[0] is not None and p[1] is not None for p in raw_path):
        path = [[_num(p[0], 50.0), _num(p[1], 50.0)] for p in raw_path]
    elif prev and prev.path:
        path = prev.path
    else:
        cx, cy = box.x + box.w / 2, box.y + box.h / 2
        path = [[cx, cy], [cx, cy], [cx, cy], [cx, cy]]

    easing_defaults = {
        "linear": [0.0, 0.0, 1.0, 1.0],
        "in": [0.42, 0.0, 1.0, 1.0],
        "out": [0.0, 0.0, 0.58, 1.0],
        "inout": [0.42, 0.0, 0.58, 1.0],
    }
    raw_props_patch = _clean_dict(item.get("props"))
    rp = {**(prev.props.model_dump() if prev else {}), **raw_props_patch}
    preset = rp.get("preset") or "none"
    if preset not in VALID_PRESETS:
        preset = "none"
    easing = rp.get("easing") or "inout"
    if easing not in VALID_EASINGS:
        easing = "inout"
    bez = raw_props_patch.get("bez")
    if not (isinstance(bez, list) and len(bez) == 4 and all(x is not None for x in bez)):
        if "easing" in raw_props_patch and easing in easing_defaults:
            bez = easing_defaults[easing]
        elif prev and isinstance(prev.props.bez, list) and len(prev.props.bez) == 4:
            bez = prev.props.bez
        else:
            bez = easing_defaults.get(easing, [0.42, 0.0, 0.58, 1.0])

    props = MotionLayerProps(
        stretch=max(0.5, min(2.0, _num(rp.get("stretch"), 1.0))),
        orbit=max(0.0, min(90.0, _num(rp.get("orbit"), 0.0))),
        speed=max(0.5, min(2.0, _num(rp.get("speed"), 1.0))),
        rotation=_num(rp.get("rotation"), 0.0),
        opacity=max(0.0, min(1.0, _num(rp.get("opacity"), 1.0))),
        loop=bool(rp.get("loop", False)),
        preset=preset,  # type: ignore[arg-type]
        easing=easing,  # type: ignore[arg-type]
        bez=[_num(x, 0.5) for x in bez],
    )

    rs = {**(prev.style.model_dump() if prev else {}), **_clean_dict(item.get("style"))}
    shp = rs.get("shape") or "circle"
    if shp not in VALID_SHAPES:
        shp = "circle"
    style = MotionLayerStyle(
        shape=shp,  # type: ignore[arg-type]
        fill=str(rs.get("fill") or item.get("color") or "#38C6CD"),
        fill2=rs.get("fill2"),
        stroke=rs.get("stroke"),
        stroke_width=_num(rs.get("stroke_width"), 0.0),
        glow=_num(rs.get("glow"), 10.0),
        text=str(rs.get("text") or item.get("name") or "Title"),
        font_size=_int(rs.get("font_size"), 34),
        font_weight=_int(rs.get("font_weight"), 700),
        image_url=prev.style.image_url if prev else None,
    )

    raw_base = item.get("base")
    if isinstance(raw_base, list) and len(raw_base) >= 2 and all(x is not None for x in raw_base):
        base = sorted(max(start, min(end, _num(x, start))) for x in raw_base)
    elif prev and prev.base and len(prev.base) >= 2:
        old_span = max(0.05, prev.end - prev.start)
        new_span = max(0.05, end - start)
        base = [round(start + max(0.0, min(1.0, (b - prev.start) / old_span)) * new_span, 2) for b in prev.base]
    else:
        base = [start, round((start + end) / 2, 2), end]

    return MotionLayer(
        id=lid,
        name=str(item.get("name") or (prev.name if prev else lid))[:32],
        kind=kind,  # type: ignore[arg-type]
        thumb=prev.thumb if prev else None,
        icon=prev.icon if prev else ("camera" if kind == "camera" else "text" if kind == "text" else "sparkle"),
        color=str(item.get("color") or style.fill or "#38C6CD"),
        start=round(start, 2),
        end=round(end, 2),
        base=base,
        box=box,
        box0=prev.box0 if prev else copy.deepcopy(box),
        path=path,
        props=props,
        style=style,
        visible=bool(item.get("visible", prev.visible if prev else True)),
        locked=bool(item.get("locked", prev.locked if prev else False)),
    )


class QwenLocalMotionAgentProvider(MotionAgentProvider):
    meta = ProviderMeta(
        id="qwen_local",
        label=f"Qwen2.5-Coder-7B (Local {config.LOCAL_LLM_DEVICE})",
        kind="local_gpu",
        note=f"{config.LOCAL_LLM_MODEL} on {config.LOCAL_LLM_DEVICE} · cached in {config.HF_CACHE_DIR}",
    )

    @property
    def available(self) -> bool:
        return torch.cuda.is_available()

    def _generate_text(self, model: Any, tok: Any, sys_p: str, user_p: str, max_tokens: int) -> str:
        messages = [{"role": "system", "content": sys_p}, {"role": "user", "content": user_p}]
        text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = tok([text], return_tensors="pt").to(model.device)
        with torch.inference_mode():
            gen_ids = model.generate(
                **inputs,
                max_new_tokens=max_tokens,
                do_sample=False,
                pad_token_id=tok.eos_token_id,
            )
        new_tokens = gen_ids[0][inputs.input_ids.shape[1] :]
        return tok.decode(new_tokens, skip_special_tokens=True)

    def _run_sync(
        self, prompt: str, current_scene: MotionSceneState, action: str, selected_layer_id: str | None
    ) -> tuple[MotionSceneState, str]:
        with _LOCK:
            model, tok = _load_llm()
            scene = copy.deepcopy(current_scene)

            if action == "to_code":
                user_p = json.dumps(
                    {
                        "instruction": prompt or "Write a polished procedural Canvas 2D render function for these layers.",
                        "scene": _brief_scene(scene),
                    }
                )
                reply = self._generate_text(model, tok, CODE_SYSTEM_PROMPT, user_p, max_tokens=1600)
                code, summary = _extract_js_code(reply)
                scene.renderer = "code_sandbox"
                scene.code = code if "function render" in code else generate_code_sandbox_from_layers(scene)
            elif action == "compose":
                user_p = json.dumps({"user_prompt": prompt, "dur": scene.dur, "width": scene.width, "height": scene.height})
                reply = self._generate_text(model, tok, COMPOSE_SYSTEM_PROMPT, user_p, max_tokens=1200)
                data = _extract_json(reply)
                summary = str(data.get("summary") or "Composed new scene with Qwen2.5-Coder-7B")
                if isinstance(data.get("bg_color"), str) and data["bg_color"].startswith("#"):
                    scene.bg_color = data["bg_color"]
                if isinstance(data.get("bg_color2"), str) and data["bg_color2"].startswith("#"):
                    scene.bg_color2 = data["bg_color2"]
                if isinstance(data.get("prompt"), str) and data["prompt"].strip():
                    scene.prompt = data["prompt"].strip()[:200]
                raw_layers = data.get("layers") or []
                if isinstance(raw_layers, list) and raw_layers:
                    scene.layers = [_build_layer_from_dict(it, scene.dur, idx=i) for i, it in enumerate(raw_layers) if isinstance(it, dict)]
            else:
                # Compact patch mode for fast, reliable interactive editing
                user_p = json.dumps(
                    {
                        "user_prompt": prompt,
                        "selected_layer_id": selected_layer_id,
                        "scene": _brief_scene(scene),
                    }
                )
                reply = self._generate_text(model, tok, EDIT_SYSTEM_PROMPT, user_p, max_tokens=800)
                data = _extract_json(reply)
                summary = str(data.get("summary") or "Edited motion scene with Qwen2.5-Coder-7B")

                if isinstance(data.get("bg_color"), str) and data["bg_color"].startswith("#"):
                    scene.bg_color = data["bg_color"]
                if isinstance(data.get("bg_color2"), str) and data["bg_color2"].startswith("#"):
                    scene.bg_color2 = data["bg_color2"]
                if isinstance(data.get("prompt"), str) and data["prompt"].strip():
                    scene.prompt = data["prompt"].strip()[:200]

                # Remove requested layers
                rm_ids = set(data.get("remove_layer_ids") or [])
                if rm_ids:
                    scene.layers = [l for l in scene.layers if l.id not in rm_ids or l.kind == "camera"]

                # Update existing layers in-place
                by_id = {l.id: i for i, l in enumerate(scene.layers)}
                for upd in data.get("update_layers") or []:
                    if not isinstance(upd, dict) or not upd.get("id"):
                        continue
                    idx = by_id.get(str(upd["id"]))
                    if idx is not None:
                        scene.layers[idx] = _build_layer_from_dict(upd, scene.dur, prev=scene.layers[idx])

                # Insert new layers before camera
                for i, added in enumerate(data.get("add_layers") or []):
                    if not isinstance(added, dict):
                        continue
                    new_l = _build_layer_from_dict(added, scene.dur, idx=i)
                    cam_idx = next((j for j, l in enumerate(scene.layers) if l.kind == "camera"), len(scene.layers))
                    scene.layers.insert(cam_idx, new_l)

        scene.agent_history.append({"ts": time.time(), "prompt": prompt, "summary": summary, "provider": self.meta.id})
        return scene, summary

    async def generate_or_edit_scene(
        self,
        prompt: str,
        current_scene: MotionSceneState,
        action: str = "edit",
        selected_layer_id: str | None = None,
    ) -> tuple[MotionSceneState, str]:
        return await asyncio.to_thread(self._run_sync, prompt, current_scene, action, selected_layer_id)
