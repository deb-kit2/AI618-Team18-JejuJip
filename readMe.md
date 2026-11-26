# Interactive Video Studio

**Human-Friendly Motion Graphics & Asset Authoring Tool** (AI618 HCI Project — Team 18: Jeju-jip).

Externalize motion intent as fast, inspectable, editable previews first, then commit through a shared approval gate to generative video realism (V2V / I2V).

## Features

- **Mode A · Motion Graphics → V2V**
  - **Hybrid Motion Engine**:
    - **2D Canvas Composer**: place & edit shapes, text title cards, particle emitters, uploaded images/SVGs, and camera transforms at 60 fps.
    - **Parameterized Code Sandbox**: runs inspectable JS Canvas 2D scenes inside a sandboxed iframe (`sandbox="allow-scripts"`) that stays live-reactive to every UI handle, Bezier path, easing curve, and timeline change.
  - **Direct Manipulation Tools**: `Move` (bounding box + 8 resize handles + ghost origin), `Shape` (draggable Cubic Bezier path handles), `Draw path` (freehand trajectory sketching fitted to a Cubic Bezier), and `Timing` (equal-time-step easing dots).
  - **Explicit Motion Controls**: `None · Bounce · Walk · Spin · Orbit · Float · Pulse` presets, Stretch, Orbit, Speed, Loop, interactive Cubic Bezier easing editor, layer visibility/lock, draggable timeline trim handles & keyframe diamonds.
  - **AI Motion Agent Bar**: compose scenes, edit motion via natural language, or convert scenes to live code (offline rule-based mock included; Anthropic Claude, OpenAI, and Google Gemini adapters built in).
  - **Real Clip Export & V2V Gate**: deterministically captures the edited canvas/sandbox frames, encodes H.264 MP4 via FFmpeg, and submits to the active V2V renderer with MP4 & GIF download.

- **Mode B · Keyframe Images → I2V**
  - **Editable Storyboard**: generate realistic storyboards from a brief, upload custom keyframes, organize by chapters, and scrub/reorder frames.
  - **Direct Keyframe Controls**: `Select` subject region, `Move` subject with ghost origin & displacement vector, `Edit region` inline prompt popover, scene prompt editor, `Keep character identity` lock, draggable time anchors with anchor→frame connectors, and `+ Add in-between`.
  - **Real Keyframe Editing & Crossfade Draft**: applies real spatial relocation (OpenCV Telea inpainting + feathered compositing), localized region edits, optical-flow in-between synthesis, and FFmpeg timed crossfade preview rebuilding.
  - **I2V Render Gate**: renders smooth video conditioned on current keyframes & exact time anchors with MP4 & GIF export.

- **Pluggable Model Providers (`⚙` Settings Modal)**
  - Four independent adapter slots in `backend/providers/`:
    1. `motion_agent`: `mock`, `anthropic`, `openai`, `gemini`
    2. `keyframe_image`: `mock` (OpenCV/PIL), `flux_kontext` (stub ready to wire)
    3. `v2v`: `mock` (OpenCV/FFmpeg), `kling_v2v` (API stub), `local_v2v` (local GPU stub)
    4. `i2v`: `mock` (Optical-Flow/FFmpeg), `ltx25_local` (local LTX-2.5 GPU stub)

## Project Layout

```text
HCI-Project/
├── backend/                  # FastAPI server, FFmpeg/OpenCV pipeline, storage, pluggable providers
│   ├── main.py               # Entry point & static mounts
│   ├── schemas.py            # Pydantic v2 models
│   ├── storage.py            # JSON persistence & starter projects
│   ├── media.py              # FFmpeg H.264/GIF & crossfade utilities
│   ├── jobs.py               # Async background job tracker
│   ├── providers/            # Pluggable LLM / Keyframe / V2V / I2V adapters
│   └── routers/              # projects, assets, motion, keyframes, render, providers
├── frontend/                 # Modular Vanilla ES-module studio UI (zero Node build step)
│   ├── index.html
│   ├── css/studio.css
│   └── js/                   # state, api, modeA/, modeB/, timeline, playback, renderView, modals
├── tests/                    # Pytest API + Playwright E2E test suites
├── InteractiveVideoStudio/   # Original proposal mockup & demo media assets (preserved)
├── ProjectPPT.pdf            # Mid-term HCI proposal slides
└── run.sh                    # Quick launch script using the HMRL uv environment
```

## Quick Start

Run with the pre-configured `HMRL` Python environment:

```bash
./run.sh
```

Or run `uvicorn` directly:

```bash
/home/deb-kit2/Environments/HMRL/bin/uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Then open **http://localhost:8000** in your browser.

### Enabling Optional LLM APIs

Set any key before starting the server and switch providers from the top-right gear (`⚙`) button:

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
export OPENAI_API_KEY="sk-..."
export GEMINI_API_KEY="..."
```

## Running Tests

```bash
PYTHONPATH=. /home/deb-kit2/Environments/HMRL/bin/pytest -v tests/
```
