# Interactive Video Studio

**Human-Friendly Motion Graphics & Asset Authoring Tool** (AI618 HCI Project — Team 18: Jeju-jip).

Externalize motion intent as fast, inspectable, editable previews first, then commit through a shared approval gate to generative video realism (V2V / I2V).

## AI Provider Stack (Cloud API + Local GPU)

All 4 studio slots automatically prefer cloud APIs when keys are present in `.env`, or fall back to local GPU models cached in `/home/deb-kit2/PretrainedPool` (`IVS_HF_CACHE` / `HF_HOME`, lazy-loaded on first use):

| Studio Slot | Cloud API Provider (when key set) | Local GPU Fallback | Device |
|---|---|---|---|
| **Mode A · Motion Agent (LLM)** | `gemini` (`gemini-3.5-flash-lite`) | `qwen_local` (`Qwen/Qwen2.5-Coder-7B-Instruct`) | `cuda:4` |
| **Mode B · Keyframe Gen & Edit** | `gemini_image` (`gemini-3.1-flash-lite-image`) | `flux2_klein` (`black-forest-labs/FLUX.2-klein-4B`) | `cuda:5` |
| **Mode A · V2V Realism Renderer** | `fal_wan_v2v` (Wan 2.2 V2V) or `fal_kling_v2v` (Kling Pro V2V) | `wan_vace_v2v` (`Wan-AI/Wan2.1-VACE-1.3B-diffusers`) | `cuda:6` |
| **Mode B · Multi-Keyframe I2V** | `fal_ltx25_i2v` (LTX-2.5 Fast / Pro w/ `end_image_url` stitching) | `wan_vace_i2v` (`Wan-AI/Wan2.1-VACE-1.3B-diffusers`) | `cuda:6` |

You can hot-swap any slot at runtime between Cloud APIs (`gemini`, `gemini_image`, `fal_wan_v2v`, `fal_kling_v2v`, `fal_ltx25_i2v`, `anthropic`, `openai`), local GPU models, or instant offline mocks (`mock`) via the top-right gear (`⚙`) button.

## Features

- **Mode A · Motion Graphics → V2V**
  - **Hybrid Motion Engine**: real-time **2D Canvas Composer** (shapes, text cards, particles, uploaded images/SVGs, camera) + **Sandboxed Parameterized JS Code Scenes** (`<iframe sandbox="allow-scripts">`) that respond live to direct manipulation.
  - **Direct Manipulation**: `Move` (bounding box + 8 handles + ghost origin), `Shape` (draggable Cubic Bezier handles), `Draw path` (freehand trajectory sketching), and `Timing` (equal-time-step easing dots).
  - **Motion Controls**: `None · Bounce · Walk · Spin · Orbit · Float · Pulse` presets, Stretch, Orbit, Speed, Loop, interactive Cubic Bezier easing curve, draggable timeline trim handles & keyframe diamonds.
  - **AI Motion Agent Bar & V2V Gate**: compose/edit motion scenes or convert them to code with Qwen2.5-Coder-7B, deterministically export edited frames to MP4, and render realistic V2V video (MP4 & GIF download) with Wan2.1-VACE-1.3B.

- **Mode B · Keyframe Images → I2V**
  - **Editable Storyboard**: generate realistic storyboards from a brief with FLUX.2-klein-4B, upload custom keyframes, organize by chapters, and scrub/reorder frames.
  - **Direct Keyframe Controls**: `Select` subject region, `Move` subject with ghost origin & displacement vector, `Edit region` popover, scene prompt editor, `Keep character identity` multi-reference conditioning, draggable time anchors with anchor→frame connectors, and `+ Add in-between`.
  - **Real Keyframe Editing, Crossfade & Multi-Keyframe I2V**: FLUX.2-klein-4B edits/harmonizes individual frames and synthesizes in-betweens in ~1–2 s; FFmpeg rebuilds timed crossfade drafts; LTX-2.5 (`fal_ltx25_i2v`) or Wan2.1-VACE-1.3B (`wan_vace_i2v`) renders continuous multi-keyframe video conditioned directly on your time-anchored frames.

- **HCI User Study Mode** (`Study` button in the top bar — implements AI618 Slides 20–21)
  - **Counterbalanced Within-Subject A/B**: switch cleanly between **Baseline (Prompt-Only)** (direct canvas/inspector/timeline editing locked, same Motion Agent → same V2V) and **Ours (Direct Visual)** with matched starting clips and configurable **Max Render Budget**.
  - **Matched Task Presets**: `T1a` (*Rising Sun Arc*, 5 s) & `T1b` (*Sky Lantern Drift*, 5 s) controlled editing twins with a live animated emerald **Target Path + Target Ghost** guide and automatic objective **Path RMSE (%)** + **Timing Error (s)** scoring; `T2` (*Solar Energy Explainer*, 6 s) open-ended creative brief; and `B1` (*Mode B Keyframe Storyboard Pilot*, 5 s).
  - **Telemetry, Questionnaire & CSV Export**: logs elapsed time, full renders, render latency confounds, direct edits, AI prompts, undos/redos, and preview replays; captures post-trial **NASA-TLX**, **CSI**, **Perceived Control/Ownership**, **10-item SUS**, and **Qualitative Debrief** notes; exports ready-to-analyze **Trials CSV** (`/api/study/export.csv`), **Events CSV** (`/api/study/events.csv`), and **JSON** (`/api/study/export.json`).

## Quick Start

### Option A: Plug in Google Gemini (Flash-Lite) + fal.ai Cloud Video (Recommended)

1. Create a local `.env` file in the project root (`.env` is gitignored and loaded automatically) with your Google AI Studio key (`https://aistudio.google.com/apikey`) and/or fal.ai key (`https://fal.ai/dashboard/keys`):
   ```env
   GEMINI_API_KEY=AIza...
   FAL_KEY=your_fal_api_key
   # Optional: adjust max LTX-2.5 beats per Mode B render (default 6)
   IVS_FAL_MAX_I2V_SEGMENTS=6
   ```
2. Launch the studio:
   ```bash
   ./run.sh
   ```
   - `GEMINI_API_KEY` automatically activates **Gemini Flash-Lite** (`gemini-3.5-flash-lite`) for Mode A Motion Agent (works on Gemini's Free Tier). Mode B Keyframes stays on fast free local **FLUX.2-klein-4B** (`cuda:5`, ~2 s/edit) by default since Gemini image models require a billed AI Studio tier, and you can switch to `gemini_image` anytime via `⚙` or `IVS_KEYFRAME_PROVIDER=gemini_image`.
   - `FAL_KEY` automatically activates **fal.ai Wan 2.2 V2V** (`fal_wan_v2v`, honors Structure strength; switchable to **Kling Pro V2V** `fal_kling_v2v` in `⚙`) and **fal.ai LTX-2.5 Multi-Keyframe I2V** (`fal_ltx25_i2v`, uses Fast 720p for `Fast`/`Balanced` and Pro 1080p for `High quality`).
   - **Cost safeguard**: `IVS_FAL_MAX_I2V_SEGMENTS=6` caps LTX-2.5 calls per render by evenly sampling hero anchors on large storyboards (e.g., the 32-frame Orvelle demo). Adjust in `.env` as needed.

### Option B: Fully Local GPU Stack (GPUs 4–6) or Mock Mode

```bash
./run.sh          # Local GPUs for any slot without a cloud API key
./run.sh --mock   # Instant CPU-only mock mode (zero GPU VRAM, zero API cost)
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
