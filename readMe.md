# Interactive Video Studio

**Human-Friendly Motion Graphics & Asset Authoring Tool** (AI618 HCI Project — Team 18: Jeju-jip).

Externalize motion intent as fast, inspectable, editable previews first, then commit through a shared approval gate to generative video realism (V2V / I2V).

## Local GPU Model Stack (Configured on GPUs 4–6)

All weights are cached in `/home/deb-kit2/PretrainedPool` (`IVS_HF_CACHE` / `HF_HOME`) and lazy-loaded on first use (or warmed up via the `⚙` **AI Model Providers** modal):

| Studio Slot | Default Local GPU Provider | Model ID | Device |
|---|---|---|---|
| **Mode A · Motion Agent (LLM)** | `qwen_local` | `Qwen/Qwen2.5-Coder-7B-Instruct` | `cuda:4` |
| **Mode B · Keyframe Gen & Edit** | `flux2_klein` | `black-forest-labs/FLUX.2-klein-4B` | `cuda:5` |
| **Mode A · V2V Realism Renderer** | `wan_vace_v2v` | `Wan-AI/Wan2.1-VACE-1.3B-diffusers` | `cuda:6` |
| **Mode B · Multi-Keyframe I2V** | `wan_vace_i2v` | `Wan-AI/Wan2.1-VACE-1.3B-diffusers` *(shared)* | `cuda:6` |

You can hot-swap any slot at runtime between local GPU models, instant offline mocks (`mock`), or external LLM APIs (`anthropic`, `openai`, `gemini`) via the top-right gear (`⚙`) button.

## Features

- **Mode A · Motion Graphics → V2V**
  - **Hybrid Motion Engine**: real-time **2D Canvas Composer** (shapes, text cards, particles, uploaded images/SVGs, camera) + **Sandboxed Parameterized JS Code Scenes** (`<iframe sandbox="allow-scripts">`) that respond live to direct manipulation.
  - **Direct Manipulation**: `Move` (bounding box + 8 handles + ghost origin), `Shape` (draggable Cubic Bezier handles), `Draw path` (freehand trajectory sketching), and `Timing` (equal-time-step easing dots).
  - **Motion Controls**: `None · Bounce · Walk · Spin · Orbit · Float · Pulse` presets, Stretch, Orbit, Speed, Loop, interactive Cubic Bezier easing curve, draggable timeline trim handles & keyframe diamonds.
  - **AI Motion Agent Bar & V2V Gate**: compose/edit motion scenes or convert them to code with Qwen2.5-Coder-7B, deterministically export edited frames to MP4, and render realistic V2V video (MP4 & GIF download) with Wan2.1-VACE-1.3B.

- **Mode B · Keyframe Images → I2V**
  - **Editable Storyboard**: generate realistic storyboards from a brief with FLUX.2-klein-4B, upload custom keyframes, organize by chapters, and scrub/reorder frames.
  - **Direct Keyframe Controls**: `Select` subject region, `Move` subject with ghost origin & displacement vector, `Edit region` popover, scene prompt editor, `Keep character identity` multi-reference conditioning, draggable time anchors with anchor→frame connectors, and `+ Add in-between`.
  - **Real Keyframe Editing, Crossfade & Multi-Keyframe I2V**: FLUX.2-klein-4B edits/harmonizes individual frames and synthesizes in-betweens in ~1–2 s; FFmpeg rebuilds timed crossfade drafts; Wan2.1-VACE-1.3B renders continuous multi-keyframe video conditioned directly on your time-anchored frames.

## Quick Start

Start with local GPU models on GPUs 4–6:

```bash
./run.sh
```

Or start in fast CPU-only mock mode (zero GPU VRAM):

```bash
./run.sh --mock
```

When SSH-ed into the Linux server, forward port `8000` (`ssh -L 8000:localhost:8000 <user>@<host>`) and open **http://localhost:8000** in your local browser.

### Environment Overrides

```bash
export IVS_HF_CACHE=/home/deb-kit2/PretrainedPool
export IVS_LOCAL_LLM_DEVICE=cuda:4
export IVS_LOCAL_FLUX_DEVICE=cuda:5
export IVS_LOCAL_VACE_DEVICE=cuda:6
export IVS_VACE_V2V_STEPS=25
export IVS_VACE_I2V_STEPS=25
```

## Testing

Fast automated API + Playwright E2E suite (uses mock providers):

```bash
PYTHONPATH=. /home/deb-kit2/Environments/HMRL/bin/pytest -v tests/
```

Live GPU end-to-end verification across all 4 slots on `cuda:4`–`cuda:6`:

```bash
PYTHONPATH=. /home/deb-kit2/Environments/HMRL/bin/python tests/verify_gpu_models.py
```
