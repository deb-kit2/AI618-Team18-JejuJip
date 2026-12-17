# Interactive Video Studio

**Human-Friendly Motion Graphics & Asset Authoring Tool** (AI618 HCI Project — Team 18: Jeju-jip).

Externalize motion intent as fast, inspectable, editable previews first, then commit through a shared approval gate to generative video realism (V2V / I2V).

## AI Provider Stack (Cloud API + Local GPU)

All 4 studio slots automatically prefer cloud APIs when keys are present in `.env`, or fall back to local GPU models cached in `/home/deb-kit2/PretrainedPool` (`IVS_HF_CACHE` / `HF_HOME`, lazy-loaded on first use):

| Studio Slot | Cloud API Provider (when key set) | Local GPU Fallback | Device |
|---|---|---|---|
| **Mode A · Motion Agent (LLM)** | `gemini` (`gemini-3.5-flash-lite`) | `qwen_local` (`Qwen/Qwen2.5-Coder-7B-Instruct`) | `cuda:4` |
| **Mode B · Keyframe Gen & Edit** | `gemini_image` (`gemini-nano-banana-3`) | `flux2_klein` (`black-forest-labs/FLUX.2-klein-4B`) | `cuda:5` |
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
  - **Matched Task Presets**: `T1a` (*Rising Sun Arc*, 5 s) & `T1b` (*Sky Lantern Drift*, 5 s) controlled editing twins with a live animated emerald **Target Path + Target Ghost** guide and automatic objective **Path RMSE (%)** + **Timing Error (s)** scoring; `T2` (*Solar Energy Explainer*, 6 s) open-ended creative brief; `B1` (*Mode B Keyframe Storyboard Pilot*, 5 s); and the Mode B controlled twins `BT1a` (*Kite Day Reframe*, 7 s) & `BT1b` (*First Steps Reframe*, 7 s) with a green **target box + target time** guide, scored on the final keyframe image (**Position Error (%)** via Gemini subject detection) + **Timing Error (s)**.
  - **Telemetry, Questionnaire & CSV Export**: logs elapsed time, full renders, render latency confounds, direct edits, AI prompts, undos/redos, and preview replays; captures post-trial **NASA-TLX**, **CSI**, **Perceived Control/Ownership**, **10-item SUS**, and **Qualitative Debrief** notes; exports ready-to-analyze **Trials CSV** (`/api/study/export.csv`), **Events CSV** (`/api/study/events.csv`), and **JSON** (`/api/study/export.json`).

## Quick Start

### Option A: Plug in Google Gemini (Flash-Lite) + fal.ai Cloud Video (Recommended)

1. Create a local `.env` file in the project root (`.env` is gitignored and loaded automatically) with your Google AI Studio key (`https://aistudio.google.com/apikey`) and/or fal.ai key (`https://fal.ai/dashboard/keys`):
   ```env
   GEMINI_API_KEY=AIza...
   FAL_KEY=your_fal_api_key
   # Optional: 480p budget defaults (already active out of the box)
   IVS_FAL_V2V_RESOLUTION=480p
   IVS_FAL_MAX_I2V_SEGMENTS=3
   ```
2. Launch the studio:
   ```bash
   ./run.sh
   ```
   - `GEMINI_API_KEY` automatically activates **Gemini 3.5 Flash-Lite** (`gemini-3.5-flash-lite`) for Mode A Motion Agent and **Nano Banana 3** (`gemini-nano-banana-3`) for Mode B Keyframe Gen/Edit (local **FLUX.2-klein-4B** remains one-click selectable in `⚙`).
   - `FAL_KEY` automatically activates **fal.ai Wan 2.2 V2V** (`fal_wan_v2v` at `480p`, honors Structure strength; switchable to **Kling Pro V2V** `fal_kling_v2v` in `⚙`) and **fal.ai LTX-2.5 Fast Multi-Keyframe I2V** (`fal_ltx25_i2v`, lowest LTX API resolution `720p`, stitched to `480p`).
   - **Cost safeguard**: `IVS_FAL_MAX_I2V_SEGMENTS=3` caps LTX-2.5 calls per render by evenly sampling hero anchors on large storyboards, and Wan 2.2 V2V runs at `480p` with frame count matched to clip duration.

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

## Running the HCI User Study

Built-in **HCI Study Mode** (`Study` button in the top bar) runs counterbalanced within-subject sessions and logs all interaction telemetry, objective T1 accuracy, and post-trial surveys automatically.

### 1. Conditions
Every participant completes **both** conditions on matched 5 s clips with the same AI models and a **maximum budget of 3 full renders per trial**:
- **`Baseline` (Prompt-Only):** Direct canvas, Bezier curve, inspector, and timeline controls are locked. Participants revise the clip solely by typing prompts into the AI Motion Agent bar, replaying the preview, and clicking **Approve & Render**.
- **`Ours` (Direct Visual + Agent):** All direct visual manipulation tools (Move, Shape, Draw path, Timing, presets, easing curve, timeline trim) are unlocked alongside the same AI Motion Agent and approval gate.

**Mode B (keyframes → I2V), tasks `BT1a`/`BT1b`:**
- **`Baseline` (Prompt-Only):** Select/Move/Edit-region tools, time-anchor dragging and numeric editing, scene-prompt updates, and inserting/deleting keyframes are locked. Participants change the storyboard only through the **Keyframe Agent** (agent bar → *Edit keyframes*), which turns a request such as *"move the boy in keyframe 4 to the right and show it at 5.2 s"* into time-anchor changes and image edits.
- **`Ours` (Direct Visual + Agent):** Select the subject, drag it to the target, **Update selected frame**, and drag or type the time anchor; the same Keyframe Agent is also available.
- Both tasks start from the same structure: 5 keyframes, the task keyframe (#4) has its subject ~30% away from the target box and appears at 3.8 s instead of 5.2 s. Success = subject centre within 8% of the target centre **and** time anchor within 0.25 s. *New storyboard* and *Upload keyframe* are hidden during trials in both conditions.

### 2. Counterbalancing Schedule (`AB` vs. `BA`)
To prevent practice or fatigue effects from skewing results, alternate condition order 50/50 across 8–12 novice participants using two complexity-matched 5 s tasks (**`T1a`**: *Rising Sun Arc* and **`T1b`**: *Sky Lantern Drift*):

| Participants | Counterbalance Order | Trial 1 (T1 A/B) | Trial 2 (T1 A/B) | Trial 3 (Creative) | Trial 4 (Pilot, 4–6 users) |
|---|---|---|---|---|---|
| **Odd** (`P01, P03, P05…`) | **`AB`** (`Baseline → Ours`) | `Baseline` + **`T1a`** | `Ours` + **`T1b`** | `Ours` + **`T2`** | `Ours` + **`B1`** (`Order = Pilot`) |
| **Even** (`P02, P04, P06…`) | **`BA`** (`Ours → Baseline`) | `Ours` + **`T1a`** | `Baseline` + **`T1b`** | `Ours` + **`T2`** | `Ours` + **`B1`** (`Order = Pilot`) |

For the Mode B experiment, run the same schedule with **`BT1a`/`BT1b`** in place of `T1a`/`T1b` (odd participants: `Baseline` + `BT1a`, then `Ours` + `BT1b`; even participants: `Ours` + `BT1a`, then `Baseline` + `BT1b`).

*(Note: `Counterbalance Order` in the modal tags the trial as `AB`, `BA`, or `Pilot` in the CSV; select each trial's `Condition` and `Task` explicitly when launching it.)*

### 3. Step-by-Step Session Procedure (~15–20 min per participant)
1. **Verify setup:** Start `./run.sh`, open `http://localhost:8000`, and check **`⚙`** to confirm the study providers are active (`gemini`, `gemini_image`, `fal_wan_v2v`, `fal_ltx25_i2v`). Jot down the participant's age, gender, and prior animation/AI experience.
2. **Start a trial:** Click **`Study`** → enter `Participant ID` (e.g. `P01`), `Counterbalance Order` (`AB` or `BA`), `Condition`, `Task Preset`, and `Max Render Budget = 3` → click **Start Study Trial**.
3. **Complete & render:** Let the participant review the brief (`Brief` button), edit the motion (matching the green **Target Path + Target Ghost** for `T1a`/`T1b`, or the green **target box + target time** on keyframe 4 for `BT1a`/`BT1b`), preview freely, and click **Approve & Render** when ready.
   - *Tip for `B1` (Mode B Pilot):* Encourage participants to use **Rebuild draft** (free timed crossfade) to inspect pacing before committing an LTX-2.5 I2V render.
4. **Submit survey:** Click **Finish & Survey** in the study banner → have the participant complete NASA-TLX, CSI, Perceived Control/Ownership, 10-item SUS, and short debrief notes → click **Submit Trial & Save Data**.
5. **Debrief interview (3–5 min):** After the participant's final trial, ask:
   - How did fixing motion feel with prompts alone vs. direct visual editing?
   - Did the preview or final rendered video ever drift from what you intended, and why?
   - How did you diagnose and recover from drift (editing preview, Structure strength, keyframes, or re-prompting)?
   - How did the fast preview and explicit **Approve & Render** step change when you rendered?
   - *(For `B1`)* When would you choose Mode A (motion graphics → V2V) vs. Mode B (keyframes → I2V)?

### 4. Exporting & Analyzing Study Data
All trials and rendered clips are persisted under `data/study/trials.json` and `data/projects/study_tr_*/`. Open **`Study` → Sessions & Export** to download **Trials CSV** (`/api/study/export.csv`), **Events CSV** (`/api/study/events.csv`), or **JSON**, then run:

```bash
python report/scripts/analyze_study.py --csv path/to/ivs_study_trials.csv
```

This computes paired statistics ($M$, $SD$, $t$-test, $p$-value, Cohen's $d_z$), regenerates `report/figs/fig4_study_results.pdf`, and prints a separate paired table for the Mode B tasks (`bt1_pos_err_pct`, timing error, success rate, …). Mode B position scoring runs when a trial is finished and needs `GEMINI_API_KEY`; if it fails, the reason is stored in `bt1_eval_error`.

## Testing

Fast automated API + Playwright E2E suite (uses mock providers):

```bash
PYTHONPATH=. /home/deb-kit2/Environments/HMRL/bin/pytest -v tests/
```

Live GPU end-to-end verification across all 4 slots on `cuda:4`–`cuda:6`:

```bash
PYTHONPATH=. /home/deb-kit2/Environments/HMRL/bin/python tests/verify_gpu_models.py
```
