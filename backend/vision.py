"""Gemini-based subject localisation, used to score Mode B study tasks on the final keyframe image."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from backend import config

TEXT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-2.5-flash"]

_cache: dict[tuple[str, float, str], dict[str, float] | None] = {}


def _models() -> list[str]:
    out: list[str] = []
    for m in [os.environ.get("IVS_GEMINI_MODEL"), config.GEMINI_MODEL, *TEXT_MODELS]:
        if m and m not in out:
            out.append(m)
    return out


def detect_subject(image_path: Path, subject: str) -> dict[str, float] | None:
    """Return the subject's bounding box as percentages {cx, cy, w, h} of the image, or None if not found.

    Results are cached per (file, mtime, subject) so repeated checks cost one API call.
    """
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is required for Mode B position scoring")
    key = (str(image_path), image_path.stat().st_mtime, subject)
    if key in _cache:
        return _cache[key]

    from google import genai
    from google.genai import types
    from PIL import Image

    client = genai.Client(api_key=api_key)
    prompt = (
        f'Find {subject} in this image. Reply with JSON only: {{"box_2d": [ymin, xmin, ymax, xmax]}} '
        "using coordinates normalised to 0-1000. Use the single most prominent match. "
        'If it is not in the image, reply {"box_2d": null}.'
    )
    with Image.open(image_path) as im:
        img = im.convert("RGB")
        last_err: Exception | None = None
        reply = ""
        for model in _models():
            try:
                resp = client.models.generate_content(
                    model=model,
                    contents=[img, prompt],
                    config=types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json"),
                )
                reply = resp.text or ""
                break
            except Exception as exc:  # unknown/retired model names fall through to the next candidate
                msg = str(exc).lower()
                if "404" in msg or "not found" in msg or "not_found" in msg or "deprecated" in msg:
                    last_err = exc
                    continue
                raise
        else:
            raise RuntimeError(f"No Gemini text model available for detection: {last_err}")

    box = _parse_box(reply)
    _cache[key] = box
    return box


def _parse_box(reply: str) -> dict[str, float] | None:
    try:
        data: Any = json.loads(reply)
    except json.JSONDecodeError:
        return None
    if isinstance(data, list):
        data = data[0] if data else {}
    b = data.get("box_2d") if isinstance(data, dict) else None
    if not b or len(b) != 4:
        return None
    ymin, xmin, ymax, xmax = (float(v) / 10.0 for v in b)  # 0-1000 -> percent
    return {"cx": round((xmin + xmax) / 2, 2), "cy": round((ymin + ymax) / 2, 2), "w": round(xmax - xmin, 2), "h": round(ymax - ymin, 2)}
