"""Optional external LLM Motion Agent adapters (Anthropic Claude, OpenAI, Google Gemini).

Activated automatically whenever the corresponding API key is set in the environment
and selected in the Provider Settings modal.
"""

from __future__ import annotations

import json
import os
import re
import time

from backend.providers.base import MotionAgentProvider, ProviderMeta
from backend.schemas import MotionSceneState

SYSTEM_PROMPT = """You are an Interactive Motion Graphics Director.
Given a user's prompt and the current JSON `MotionSceneState`, return ONLY valid JSON with:
{
  "summary": "short 1-sentence description of what changed",
  "scene": { ...valid MotionSceneState JSON... }
}
Rules:
- Keep coordinates in 0..100 percentage space (`box`: {x,y,w,h}, `path`: 4 [x,y] cubic bezier points).
- Valid layer `kind`: "shape" | "text" | "image" | "particles" | "camera".
- Valid `props.preset`: "none" | "bounce" | "walk" | "spin" | "orbit" | "float" | "pulse".
- Valid `props.easing`: "linear" | "in" | "out" | "inout" | "cubic" with 4-float `bez`.
- If action == "to_code", set `renderer` to "code_sandbox" and write `code` defining `export function render(ctx, t, dur, state)`.
- Preserve existing unmodified layers unless asked to compose from scratch.
"""


def _parse_json_reply(raw: str, fallback: MotionSceneState) -> tuple[MotionSceneState, str]:
    match = re.search(r"\{[\s\S]*\}", raw)
    if not match:
        raise ValueError("LLM reply did not contain a JSON object")
    data = json.loads(match.group(0))
    scene_obj = MotionSceneState.model_validate(data["scene"])
    summary = str(data.get("summary") or "Updated motion scene via LLM")
    scene_obj.agent_history = list(fallback.agent_history) + [{"ts": time.time(), "prompt": "LLM edit", "summary": summary}]
    return scene_obj, summary


class AnthropicMotionAgentProvider(MotionAgentProvider):
    meta = ProviderMeta(
        id="anthropic",
        label="Anthropic Claude (API)",
        kind="api",
        note="Requires ANTHROPIC_API_KEY env var. Edits structured motion graphs & JS code scenes.",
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
        user_msg = json.dumps(
            {
                "action": action,
                "prompt": prompt,
                "selected_layer_id": selected_layer_id,
                "current_scene": current_scene.model_dump(mode="json"),
            }
        )
        resp = await client.messages.create(
            model=self.model,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        return _parse_json_reply(text, current_scene)


class OpenAIMotionAgentProvider(MotionAgentProvider):
    meta = ProviderMeta(
        id="openai",
        label="OpenAI GPT (API)",
        kind="api",
        note="Requires OPENAI_API_KEY env var. Edits structured motion graphs & JS code scenes.",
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
        user_msg = json.dumps(
            {
                "action": action,
                "prompt": prompt,
                "selected_layer_id": selected_layer_id,
                "current_scene": current_scene.model_dump(mode="json"),
            }
        )
        resp = await client.chat.completions.create(
            model=self.model,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
        )
        text = resp.choices[0].message.content or "{}"
        return _parse_json_reply(text, current_scene)


class GeminiMotionAgentProvider(MotionAgentProvider):
    meta = ProviderMeta(
        id="gemini",
        label="Google Gemini (API)",
        kind="api",
        note="Requires GEMINI_API_KEY or GOOGLE_API_KEY env var.",
    )

    def __init__(self, model: str = "gemini-2.5-flash") -> None:
        self.model = os.environ.get("IVS_GEMINI_MODEL", model)

    @property
    def available(self) -> bool:
        return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))

    async def generate_or_edit_scene(
        self, prompt: str, current_scene: MotionSceneState, action: str = "edit", selected_layer_id: str | None = None
    ) -> tuple[MotionSceneState, str]:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        user_msg = json.dumps(
            {
                "action": action,
                "prompt": prompt,
                "selected_layer_id": selected_layer_id,
                "current_scene": current_scene.model_dump(mode="json"),
            }
        )
        resp = client.models.generate_content(
            model=self.model,
            contents=user_msg,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
            ),
        )
        return _parse_json_reply(resp.text or "{}", current_scene)
