"""External LLM Motion Agent adapters (Google Gemini, Anthropic Claude, OpenAI).

All adapters reuse our compact JSON-patch editing + fenced-JS `to_code` contract
so responses are fast, deterministic, and never corrupt unmodified layers.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import time
from typing import Any

from backend import config
from backend.providers.base import MotionAgentProvider, ProviderMeta
from backend.providers.local_llm import (
    CODE_SYSTEM_PROMPT,
    COMPOSE_SYSTEM_PROMPT,
    EDIT_SYSTEM_PROMPT,
    _brief_scene,
    _build_layer_from_dict,
    _extract_js_code,
    _extract_json,
)
from backend.providers.mock_motion import generate_code_sandbox_from_layers
from backend.schemas import MotionSceneState

GEMINI_TEXT_FALLBACKS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
]


def _apply_agent_reply(
    reply: str,
    current_scene: MotionSceneState,
    action: str,
    prompt: str,
    provider_id: str,
) -> tuple[MotionSceneState, str]:
    """Parse an LLM reply (JSON patch / compose JSON / fenced JS code) into an updated MotionSceneState."""
    scene = copy.deepcopy(current_scene)

    if action == "to_code":
        code, summary = _extract_js_code(reply)
        scene.renderer = "code_sandbox"
        scene.code = code if "function render" in code else generate_code_sandbox_from_layers(scene)
    elif action == "compose":
        data = _extract_json(reply)
        summary = str(data.get("summary") or f"Composed new scene with {provider_id}")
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
        data = _extract_json(reply)
        summary = str(data.get("summary") or f"Edited motion scene with {provider_id}")
        if isinstance(data.get("bg_color"), str) and data["bg_color"].startswith("#"):
            scene.bg_color = data["bg_color"]
        if isinstance(data.get("bg_color2"), str) and data["bg_color2"].startswith("#"):
            scene.bg_color2 = data["bg_color2"]
        if isinstance(data.get("prompt"), str) and data["prompt"].strip():
            scene.prompt = data["prompt"].strip()[:200]

        rm_ids = set(data.get("remove_layer_ids") or [])
        if rm_ids:
            scene.layers = [l for l in scene.layers if l.id not in rm_ids or l.kind == "camera"]

        by_id = {l.id: i for i, l in enumerate(scene.layers)}
        for upd in data.get("update_layers") or []:
            if not isinstance(upd, dict) or not upd.get("id"):
                continue
            idx = by_id.get(str(upd["id"]))
            if idx is not None:
                scene.layers[idx] = _build_layer_from_dict(upd, scene.dur, prev=scene.layers[idx])

        for i, added in enumerate(data.get("add_layers") or []):
            if not isinstance(added, dict):
                continue
            new_l = _build_layer_from_dict(added, scene.dur, idx=i)
            cam_idx = next((j for j, l in enumerate(scene.layers) if l.kind == "camera"), len(scene.layers))
            scene.layers.insert(cam_idx, new_l)

    scene.agent_history.append({"ts": time.time(), "prompt": prompt, "summary": summary, "provider": provider_id})
    return scene, summary


def _build_prompts(prompt: str, scene: MotionSceneState, action: str, selected_layer_id: str | None) -> tuple[str, str]:
    if action == "to_code":
        sys_p = CODE_SYSTEM_PROMPT
        user_p = json.dumps(
            {
                "instruction": prompt or "Write a polished procedural Canvas 2D render function for these layers.",
                "scene": _brief_scene(scene),
            }
        )
    elif action == "compose":
        sys_p = COMPOSE_SYSTEM_PROMPT
        user_p = json.dumps({"user_prompt": prompt, "dur": scene.dur, "width": scene.width, "height": scene.height})
    else:
        sys_p = EDIT_SYSTEM_PROMPT
        user_p = json.dumps(
            {
                "user_prompt": prompt,
                "selected_layer_id": selected_layer_id,
                "scene": _brief_scene(scene),
            }
        )
    return sys_p, user_p


class GeminiMotionAgentProvider(MotionAgentProvider):
    meta = ProviderMeta(
        id="gemini",
        label="Google Gemini (API)",
        kind="api",
        note=f"Model: {config.GEMINI_MODEL} · set GEMINI_API_KEY in .env or shell. Fast JSON-patch edits & JS Canvas code gen.",
    )

    def __init__(self, model: str | None = None) -> None:
        self._explicit_model = model
        self._resolved_model: str | None = None

    def _model_candidates(self) -> list[str]:
        primary = self._explicit_model or os.environ.get("IVS_GEMINI_MODEL") or config.GEMINI_MODEL
        ordered = [self._resolved_model, primary, *GEMINI_TEXT_FALLBACKS]
        seen: set[str] = set()
        out: list[str] = []
        for m in ordered:
            if m and m not in seen:
                seen.add(m)
                out.append(m)
        return out

    @property
    def available(self) -> bool:
        return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))

    def _call_sync(self, prompt: str, current_scene: MotionSceneState, action: str, selected_layer_id: str | None) -> tuple[MotionSceneState, str]:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured. Add it to .env or export GEMINI_API_KEY.")

        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        sys_p, user_p = _build_prompts(prompt, current_scene, action, selected_layer_id)
        cfg_kwargs: dict[str, Any] = {
            "system_instruction": sys_p,
            "temperature": 0.25 if action != "to_code" else 0.35,
        }
        if action != "to_code":
            cfg_kwargs["response_mime_type"] = "application/json"

        last_err: Exception | None = None
        reply = ""
        for model_name in self._model_candidates():
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=user_p,
                    config=types.GenerateContentConfig(**cfg_kwargs),
                )
                reply = resp.text or ""
                self._resolved_model = model_name
                break
            except Exception as exc:
                msg = str(exc).lower()
                if "404" in msg or "not found" in msg or "not_found" in msg or "deprecated" in msg:
                    last_err = exc
                    continue
                raise
        else:
            raise RuntimeError(f"No configured Gemini text model succeeded: {last_err}")

        return _apply_agent_reply(reply, current_scene, action, prompt, f"gemini ({self._resolved_model})")

    async def generate_or_edit_scene(
        self, prompt: str, current_scene: MotionSceneState, action: str = "edit", selected_layer_id: str | None = None
    ) -> tuple[MotionSceneState, str]:
        return await asyncio.to_thread(self._call_sync, prompt, current_scene, action, selected_layer_id)


class AnthropicMotionAgentProvider(MotionAgentProvider):
    meta = ProviderMeta(
        id="anthropic",
        label="Anthropic Claude (API)",
        kind="api",
        note="Requires ANTHROPIC_API_KEY in .env or shell. Edits structured motion graphs & JS code scenes.",
    )

    def __init__(self, model: str = "claude-sonnet-4-20250514") -> None:
        self.model = os.environ.get("IVS_ANTHROPIC_MODEL", model)

    @property
    def available(self) -> bool:
        return bool(os.environ.get("ANTHROPIC_API_KEY"))

    async def generate_or_edit_scene(
        self, prompt: str, current_scene: MotionSceneState, action: str = "edit", selected_layer_id: str | None = None
    ) -> tuple[MotionSceneState, str]:
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not configured")
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=api_key)
        sys_p, user_p = _build_prompts(prompt, current_scene, action, selected_layer_id)
        resp = await client.messages.create(
            model=self.model,
            max_tokens=2048,
            system=sys_p,
            messages=[{"role": "user", "content": user_p}],
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        return _apply_agent_reply(text, current_scene, action, prompt, "anthropic")


class OpenAIMotionAgentProvider(MotionAgentProvider):
    meta = ProviderMeta(
        id="openai",
        label="OpenAI GPT (API)",
        kind="api",
        note="Requires OPENAI_API_KEY in .env or shell. Edits structured motion graphs & JS code scenes.",
    )

    def __init__(self, model: str = "gpt-4.1") -> None:
        self.model = os.environ.get("IVS_OPENAI_MODEL", model)

    @property
    def available(self) -> bool:
        return bool(os.environ.get("OPENAI_API_KEY"))

    async def generate_or_edit_scene(
        self, prompt: str, current_scene: MotionSceneState, action: str = "edit", selected_layer_id: str | None = None
    ) -> tuple[MotionSceneState, str]:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key)
        sys_p, user_p = _build_prompts(prompt, current_scene, action, selected_layer_id)
        kw: dict[str, Any] = {}
        if action != "to_code":
            kw["response_format"] = {"type": "json_object"}
        resp = await client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": sys_p}, {"role": "user", "content": user_p}],
            **kw,
        )
        text = resp.choices[0].message.content or "{}"
        return _apply_agent_reply(text, current_scene, action, prompt, "openai")
