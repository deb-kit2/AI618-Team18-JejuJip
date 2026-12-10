"""Generate all publication-grade figures for the AI618 CVPR report.

Captures live high-DPI Playwright screenshots of Interactive Video Studio (Mode A, Mode B,
and HCI Study Mode) and composites vector diagrams + real V2V/I2V/FLUX visual strips.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path("/home/deb-kit2/HCI-Project")
FIGS = ROOT / "report" / "figs"
FIGS.mkdir(parents=True, exist_ok=True)
ASSETS = ROOT / "InteractiveVideoStudio" / "assets"
TUNE_BENCH = Path("/home/deb-kit2/.gemini/antigravity/brain/53444088-b0a7-4bb8-b014-3b6f6042a773/scratch/tune_bench")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _sample_video(mp4: Path, fracs: list[float]) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(mp4))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1)
    out: list[np.ndarray] = []
    for f in fracs:
        idx = int(np.clip(round(f * (total - 1)), 0, max(0, total - 1)))
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, bgr = cap.read()
        if ok and bgr is not None:
            out.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    cap.release()
    return out


def _load_rgb(path: Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGB"))


def capture_live_screenshots(tmp_dir: Path) -> dict[str, Path]:
    """Boot the real FastAPI app (mock mode) and capture crisp 2x screenshots via headless Chrome."""
    port = _free_port()
    data_dir = tmp_dir / "ivs_fig_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["IVS_DATA_DIR"] = str(data_dir)
    env["IVS_USE_MOCK"] = "1"
    env["PYTHONPATH"] = str(ROOT)

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 18.0
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1.0) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.2)
    else:
        proc.terminate()
        raise RuntimeError("FastAPI server failed to boot for figure capture")

    shots: dict[str, Path] = {}
    try:
        with sync_playwright() as p:
            chrome = "/usr/bin/google-chrome"
            kw = {"executable_path": chrome} if os.path.exists(chrome) else {}
            browser = p.chromium.launch(**kw)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
            page = ctx.new_page()

            # 1. Mode A: Sun & Character 2D Composer with Shape Bezier handles visible
            page.goto(f"{base_url}/?project=demo-bounce", wait_until="networkidle")
            page.wait_for_selector("#aCanvas")
            page.wait_for_timeout(500)
            page.locator('#toolSeg button[data-v="shape"]').click()
            page.wait_for_timeout(400)
            p_a = tmp_dir / "shot_modeA.png"
            page.screenshot(path=str(p_a))
            shots["modeA"] = p_a

            # 2. Mode B: Orvelle/Life 32-keyframe storyboard on Frame 21 with Edit Region box
            page.goto(f"{base_url}/?project=demo-orvelle&mode=keyframes", wait_until="networkidle")
            page.wait_for_selector("#bImg")
            page.wait_for_timeout(600)
            page.locator('#toolSeg button[data-v="region"]').click()
            page.wait_for_timeout(350)
            p_b = tmp_dir / "shot_modeB.png"
            page.screenshot(path=str(p_b))
            shots["modeB"] = p_b

            # 3. Study Mode: Active Baseline T1a trial with animated emerald Target Path + Target Ghost
            page.goto(base_url, wait_until="networkidle")
            page.wait_for_selector("#openStudy")
            page.click("#openStudy")
            page.wait_for_selector("#startStudyForm")
            page.fill("#stPart", "P01")
            page.select_option("#stOrder", "AB")
            page.select_option("#stCond", "baseline")
            page.select_option("#stTask", "t1a_sun_arc")
            page.fill("#stBudget", "3")
            page.click("#stStartBtn")
            page.wait_for_selector("#studyBanner:not([hidden])")
            page.wait_for_timeout(500)
            p_sb = tmp_dir / "shot_study_baseline.png"
            page.screenshot(path=str(p_sb))
            shots["study_baseline"] = p_sb

            # 4. Study Mode: Post-Trial Finish & Survey modal (NASA-TLX, CSI, 10-item SUS)
            page.click("#sbFinishBtn")
            page.wait_for_selector("#studySurveyForm")
            page.wait_for_timeout(400)
            p_sv = tmp_dir / "shot_study_survey.png"
            page.screenshot(path=str(p_sv))
            shots["study_survey"] = p_sv

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    return shots


def build_fig1_teaser() -> None:
    """Page 1 Full-Width Teaser: Two Editable Routes -> Shared Approval Gate -> Generative Video Realism."""
    W_FIG, H_FIG = 10.5, 2.65
    fig = plt.figure(figsize=(W_FIG, H_FIG), dpi=300)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_xlim(0, W_FIG)
    ax.set_ylim(0, H_FIG)
    ax.axis("off")

    TEAL = "#0B8D94"
    TEAL_SOFT = "#E3F4F4"
    BLUE = "#2B69E0"
    BLUE_SOFT = "#EAF1FC"
    AMBER = "#B86A14"
    AMBER_SOFT = "#FEF3E2"
    DARK = "#122128"
    MUTED = "#4B5E68"
    BORDER = "#C8D5DC"

    def rbox(x, y, w, h, fc, ec, lw=1.0, rad=0.07):
        box = patches.FancyBboxPatch(
            (x, y), w, h, boxstyle=f"round,pad=0.015,rounding_size={rad}",
            facecolor=fc, edgecolor=ec, linewidth=lw, zorder=2
        )
        ax.add_patch(box)

    def place_img(img_arr, x, y, w, h, border_col="#334155"):
        im_ax = fig.add_axes([x / W_FIG, y / H_FIG, w / W_FIG, h / H_FIG], zorder=6)
        im_ax.imshow(img_arr)
        im_ax.set_xticks([])
        im_ax.set_yticks([])
        for sp in im_ax.spines.values():
            sp.set_edgecolor(border_col)
            sp.set_linewidth(1.0)

    # Outer lane bands
    rbox(0.05, 1.37, 10.40, 1.23, "#F8FBFC", BORDER, lw=0.95)
    rbox(0.05, 0.05, 10.40, 1.23, "#F8FBFC", BORDER, lw=0.95)

    # Route pill headers (cleanly sized with comfortable margin)
    rbox(0.15, 2.33, 2.72, 0.21, BLUE_SOFT, BLUE, lw=0.8, rad=0.05)
    ax.text(1.51, 2.435, "ROUTE A · Motion Graphics → V2V", ha="center", va="center", fontsize=7.3, fontweight="bold", color=BLUE, zorder=4)

    rbox(0.15, 1.01, 2.72, 0.21, TEAL_SOFT, TEAL, lw=0.8, rad=0.05)
    ax.text(1.51, 1.115, "ROUTE B · Keyframe Images → I2V", ha="center", va="center", fontsize=7.3, fontweight="bold", color=TEAL, zorder=4)

    # Stage 1: Direct Intent Authoring
    rbox(0.15, 1.44, 2.18, 0.83, "#FFFFFF", "#B8CCE8", lw=0.9)
    ax.text(1.24, 2.13, "1. Direct Motion & Paths", ha="center", va="center", fontsize=7.3, fontweight="bold", color=DARK, zorder=4)
    ax.text(1.24, 1.75, "2D Canvas + JS Code Sandbox\nMove · Bezier Shape · Draw Path\nPresets · Easing · AI Motion Agent", ha="center", va="center", fontsize=6.2, color=MUTED, linespacing=1.32, zorder=4)

    rbox(0.15, 0.12, 2.18, 0.83, "#FFFFFF", "#A7D7DA", lw=0.9)
    ax.text(1.24, 0.81, "1. Edit Realistic Keyframes", ha="center", va="center", fontsize=7.3, fontweight="bold", color=DARK, zorder=4)
    ax.text(1.24, 0.43, "Storyboards + Time Anchors\nSelect/Move Subject · Region Edit\nKeep Identity · Add In-Between", ha="center", va="center", fontsize=6.2, color=MUTED, linespacing=1.32, zorder=4)

    # Stage 2: Editable Preview
    rbox(2.58, 1.44, 2.74, 0.83, "#FFFFFF", "#B8CCE8", lw=0.9)
    ax.text(3.95, 2.16, "2. Fast Inspectable Preview (60 fps)", ha="center", va="center", fontsize=6.9, fontweight="bold", color=DARK, zorder=4)

    rbox(2.58, 0.12, 2.74, 0.83, "#FFFFFF", "#A7D7DA", lw=0.9)
    ax.text(3.95, 0.84, "2. Localized Edits + Timed Crossfade", ha="center", va="center", fontsize=6.9, fontweight="bold", color=DARK, zorder=4)

    # Shared Approval Gate (centered between Stage 2 and Stage 3)
    rbox(5.60, 0.16, 1.56, 2.33, AMBER_SOFT, AMBER, lw=1.25, rad=0.09)
    ax.text(6.38, 2.30, "SHARED", ha="center", va="center", fontsize=6.8, fontweight="bold", color=AMBER, zorder=5)
    ax.text(6.38, 2.13, "APPROVAL GATE", ha="center", va="center", fontsize=7.4, fontweight="bold", color=DARK, zorder=5)
    ax.text(6.38, 1.38, "Replay & Scrub\n\nContent-Hash\nDirty Tracking\n\nSide-by-Side\nCompare\n\nUndo / Revise", ha="center", va="center", fontsize=6.3, color="#5C3A0E", linespacing=1.22, zorder=5)
    rbox(5.72, 0.25, 1.32, 0.29, TEAL, TEAL, lw=0.8, rad=0.06)
    ax.text(6.38, 0.395, "Approve & Render →", ha="center", va="center", fontsize=6.4, fontweight="bold", color="white", zorder=6)

    # Stage 3: Generative Video Realism
    rbox(7.44, 1.44, 2.90, 0.83, "#FFFFFF", "#B8CCE8", lw=0.9)
    ax.text(8.89, 2.16, "3. Realistic V2V Video (MP4 / GIF)", ha="center", va="center", fontsize=6.9, fontweight="bold", color=DARK, zorder=4)

    rbox(7.44, 0.12, 2.90, 0.83, "#FFFFFF", "#A7D7DA", lw=0.9)
    ax.text(8.89, 0.84, "3. Multi-Keyframe I2V (LTX / VACE)", ha="center", va="center", fontsize=6.9, fontweight="bold", color=DARK, zorder=4)

    # Crisp flow arrows
    for yy in (1.85, 0.53):
        ax.annotate("", xy=(2.56, yy), xytext=(2.35, yy), arrowprops=dict(arrowstyle="-|>,head_width=0.18,head_length=0.24", color=MUTED, lw=1.2), zorder=5)
        ax.annotate("", xy=(5.58, yy), xytext=(5.34, yy), arrowprops=dict(arrowstyle="-|>,head_width=0.18,head_length=0.24", color=AMBER, lw=1.3), zorder=5)
        ax.annotate("", xy=(7.42, yy), xytext=(7.18, yy), arrowprops=dict(arrowstyle="-|>,head_width=0.18,head_length=0.24", color=TEAL, lw=1.3), zorder=5)

    # Embed real preview & render filmstrips cleanly INSIDE boxes 2 and 3
    p_orig = _sample_video(ASSETS / "video" / "perfume_original.mp4", [0.12, 0.45, 0.80])
    p_edit = _sample_video(ASSETS / "video" / "perfume_edited.mp4", [0.12, 0.45, 0.80])

    def crop_4_3(im):
        h, w = im.shape[:2]
        th = int(w * 0.72)
        y0 = max(0, (h - th) // 2)
        return im[y0 : y0 + th, :]

    for i, fr in enumerate(p_orig):
        place_img(crop_4_3(fr), 2.66 + i * 0.88, 1.49, 0.82, 0.58, BLUE)
    for i, fr in enumerate(p_edit):
        place_img(crop_4_3(fr), 7.53 + i * 0.93, 1.49, 0.86, 0.58, BLUE)

    kf_imgs = [
        _load_rgb(ASSETS / "kf" / "kf21.jpg"),
        _load_rgb(TUNE_BENCH / "flux_region_tuned.jpg") if (TUNE_BENCH / "flux_region_tuned.jpg").exists() else _load_rgb(ASSETS / "kf" / "kf22.jpg"),
        _load_rgb(TUNE_BENCH / "flux_move_tuned.jpg") if (TUNE_BENCH / "flux_move_tuned.jpg").exists() else _load_rgb(ASSETS / "kf" / "kf23.jpg"),
    ]
    i2v_frs = _sample_video(ASSETS / "video" / "life-video-32frame-5.mp4", [0.65, 0.70, 0.76])

    for i, fr in enumerate(kf_imgs):
        place_img(fr, 2.66 + i * 0.88, 0.18, 0.82, 0.54, TEAL)
    for i, fr in enumerate(i2v_frs):
        place_img(fr, 7.53 + i * 0.93, 0.18, 0.86, 0.54, TEAL)

    fig.savefig(FIGS / "fig1_teaser.pdf", dpi=300)
    fig.savefig(FIGS / "fig1_teaser.png", dpi=240)
    plt.close(fig)
    print("Built fig1_teaser.pdf")


def _draw_badge(draw: ImageDraw.ImageDraw, x: int, y: int, label: str, fill=(11, 141, 148), radius: int = 26) -> None:
    draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=fill, outline=(255, 255, 255), width=4)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 28)
    except Exception:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), label, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text((x - tw // 2, y - th // 2 - 2), label, fill=(255, 255, 255), font=font)


def build_fig2_interface(shots: dict[str, Path]) -> None:
    """Page 3 Full-Width Annotated UI Figure: Side-by-side Mode A + Mode B live screenshots with callouts."""
    im_a = Image.open(shots["modeA"]).convert("RGB")
    im_b = Image.open(shots["modeB"]).convert("RGB")
    # Shots are 2880x1800 (2x Retina of 1440x900)
    w, h = im_a.size

    da = ImageDraw.Draw(im_a)
    # Mode A numbered callouts placed cleanly in margins without covering labels
    _draw_badge(da, 1185, 65, "1", fill=(43, 105, 224))    # Mode A/B switcher
    _draw_badge(da, 2815, 130, "2", fill=(11, 141, 148))   # Approve & Render gate + Study/Providers
    _draw_badge(da, 615, 325, "3", fill=(43, 105, 224))    # Layer list & rail
    _draw_badge(da, 1020, 615, "4", fill=(43, 105, 224))   # Interactive Bezier canvas overlay
    _draw_badge(da, 835, 1140, "5", fill=(184, 106, 20))   # AI Motion Agent bar
    _draw_badge(da, 2790, 560, "6", fill=(43, 105, 224))   # Motion presets & Cubic Bezier easing
    _draw_badge(da, 1690, 1465, "7", fill=(43, 105, 224))  # Timeline trim & keyframe diamonds

    db = ImageDraw.Draw(im_b)
    # Mode B numbered callouts
    _draw_badge(db, 1160, 825, "8", fill=(11, 141, 148))   # Localized Edit Region overlay
    _draw_badge(db, 2790, 665, "9", fill=(11, 141, 148))   # Keep Identity + Update Selected Frame
    _draw_badge(db, 1610, 1465, "10", fill=(11, 141, 148)) # Time anchors + anchor->frame connectors

    # Compose side-by-side at crisp print resolution
    target_w = 1350
    target_h = int(target_w * h / w)
    ia_s = im_a.resize((target_w, target_h), Image.Resampling.LANCZOS)
    ib_s = im_b.resize((target_w, target_h), Image.Resampling.LANCZOS)

    pad = 24
    cap_h = 46
    canvas = Image.new("RGB", (target_w * 2 + pad * 3, target_h + cap_h + pad * 2), (255, 255, 255))
    cd = ImageDraw.Draw(canvas)
    try:
        cap_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 26)
    except Exception:
        cap_font = ImageFont.load_default()

    canvas.paste(ia_s, (pad, pad))
    cd.rectangle([pad, pad, pad + target_w, pad + target_h], outline=(195, 208, 216), width=2)
    cd.text((pad + 12, pad + target_h + 10), "(a) Mode A: Motion Graphics → V2V (Bezier Shape, Easing & AI Agent)", fill=(18, 33, 40), font=cap_font)

    x2 = pad * 2 + target_w
    canvas.paste(ib_s, (x2, pad))
    cd.rectangle([x2, pad, x2 + target_w, pad + target_h], outline=(195, 208, 216), width=2)
    cd.text((x2 + 12, pad + target_h + 10), "(b) Mode B: Keyframe Images → I2V (Localized Region Edit & Time Anchors)", fill=(18, 33, 40), font=cap_font)

    canvas.save(FIGS / "fig2_interface.png", optimize=True)
    print("Built fig2_interface.png")


def build_fig3_pipeline_strips() -> None:
    """Page 4 Visual Evidence: (a) Mode A Motion Graphic -> V2V fidelity strip; (b) Mode B Localized FLUX Edit fix."""
    fig = plt.figure(figsize=(10.2, 3.65), dpi=300)
    gs = fig.add_gridspec(2, 1, height_ratios=[0.95, 1.0], hspace=0.34)

    # Panel (a): 4 preview frames + visual spacer + 4 V2V frames
    gs_a = gs[0].subgridspec(1, 9, width_ratios=[1, 1, 1, 1, 0.22, 1, 1, 1, 1], wspace=0.06)
    p_orig = _sample_video(ASSETS / "video" / "perfume_original.mp4", [0.08, 0.30, 0.62, 0.88])
    p_edit = _sample_video(ASSETS / "video" / "perfume_edited.mp4", [0.08, 0.30, 0.62, 0.88])
    times_a = ["t = 0.8s", "t = 3.0s", "t = 6.2s", "t = 8.8s"]

    def crop_4_4(im):
        h, w = im.shape[:2]
        th = int(w * 0.95)
        y0 = max(0, (h - th) // 2)
        return im[y0 : y0 + th, :]

    for i in range(4):
        ax1 = fig.add_subplot(gs_a[0, i])
        ax1.imshow(crop_4_4(p_orig[i]))
        ax1.set_xticks([]); ax1.set_yticks([])
        ax1.set_title(times_a[i], fontsize=7.2, pad=2, color="#334155")
        for sp in ax1.spines.values():
            sp.set_edgecolor("#2B69E0"); sp.set_linewidth(1.1)

        ax2 = fig.add_subplot(gs_a[0, 5 + i])
        ax2.imshow(crop_4_4(p_edit[i]))
        ax2.set_xticks([]); ax2.set_yticks([])
        ax2.set_title(times_a[i], fontsize=7.2, pad=2, color="#334155")
        for sp in ax2.spines.values():
            sp.set_edgecolor("#0B8D94"); sp.set_linewidth(1.1)

    ax_mid = fig.add_subplot(gs_a[0, 4])
    ax_mid.axis("off")
    ax_mid.text(0.5, 0.5, "→", ha="center", va="center", fontsize=15, fontweight="bold", color="#0B8D94")

    fig.text(0.295, 0.955, "(a-1) Editable Motion-Graphic Preview (Mode A)", ha="center", fontsize=8.1, fontweight="bold", color="#2B69E0")
    fig.text(0.725, 0.955, "(a-2) Approved V2V Realistic Render (Motion Preserved)", ha="center", fontsize=8.1, fontweight="bold", color="#0B8D94")

    # Panel (b): Mode B Localized Keyframe Editing
    gs_b = gs[1].subgridspec(1, 4, wspace=0.08)
    b_imgs = [
        ("Original Keyframe (t = 10.1s)", _load_rgb(ASSETS / "kf" / "kf21.jpg"), "#64748B"),
        ("Full-Frame Edit (Color Bleed)", _load_rgb(TUNE_BENCH / "flux_region_edit.jpg"), "#C23B3B"),
        ("Soft-Masked Region Edit (2.3s)", _load_rgb(TUNE_BENCH / "flux_region_tuned.jpg"), "#0B8D94"),
        ("Background-Filled Move (2.1s)", _load_rgb(TUNE_BENCH / "flux_move_tuned.jpg"), "#0B8D94"),
    ]
    for i, (ttl, im, col) in enumerate(b_imgs):
        axb = fig.add_subplot(gs_b[0, i])
        axb.imshow(im)
        axb.set_xticks([]); axb.set_yticks([])
        axb.set_title(ttl, fontsize=7.1, fontweight="bold" if i >= 2 else "normal", pad=2.5, color=col if i >= 1 else "#122128")
        for sp in axb.spines.values():
            sp.set_edgecolor(col); sp.set_linewidth(1.2 if i >= 2 else 0.9)

    fig.text(0.51, 0.485, "(b) Mode B Local Keyframe Editing (FLUX.2-klein with Soft Masking & Background Fill)", ha="center", fontsize=8.1, fontweight="bold", color="#122128")

    fig.savefig(FIGS / "fig3_pipeline_strips.pdf", bbox_inches="tight", pad_inches=0.04)
    fig.savefig(FIGS / "fig3_pipeline_strips.png", dpi=240, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print("Built fig3_pipeline_strips.pdf")


def build_fig5_case_studies_placeholder() -> None:
    """Page 5 Compact Placeholder for Participant Case Studies (filled after user study)."""
    fig, axes = plt.subplots(1, 3, figsize=(10.2, 1.65), dpi=300)
    specs = [
        ("(a) T1 Controlled Edit: Baseline vs. Ours", "Participant trajectories vs.\nground-truth T1a/T1b emerald arc"),
        ("(b) T2 Creative Authoring Highlight", "Participant 6s Solar Energy\nexplainer preview + V2V render"),
        ("(c) B1 Mode B Keyframe Pilot", "Localized keyframe edit + time\nanchor shift → LTX-2.5 I2V"),
    ]
    for ax, (title, body) in zip(axes, specs):
        ax.set_xlim(0, 1); ax.set_ylim(0, 1)
        ax.set_facecolor("#F6F9FA")
        for sp in ax.spines.values():
            sp.set_edgecolor("#94A3B8")
            sp.set_linestyle("--")
            sp.set_linewidth(0.95)
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_title(title, fontsize=7.7, fontweight="bold", color="#122128", pad=4)
        ax.text(0.5, 0.60, body, ha="center", va="center", fontsize=6.8, color="#475569", linespacing=1.35)
        ax.text(0.5, 0.18, "[TBD: Insert participant outputs post-study]", ha="center", va="center", fontsize=6.6, fontweight="bold", color="#B91C1C")
    plt.tight_layout(w_pad=0.9)
    fig.savefig(FIGS / "fig5_case_studies.pdf", bbox_inches="tight", pad_inches=0.03)
    plt.close(fig)
    print("Built fig5_case_studies.pdf (placeholder)")


def build_figA1_study_apparatus(shots: dict[str, Path]) -> None:
    """Appendix Full-Width Screenshot: Study Mode Apparatus (Baseline Lock + Target Guide & Survey Modal)."""
    im1 = Image.open(shots["study_baseline"]).convert("RGB")
    im2 = Image.open(shots["study_survey"]).convert("RGB")
    w, h = im1.size
    tw = 1350
    th = int(tw * h / w)
    i1 = im1.resize((tw, th), Image.Resampling.LANCZOS)
    i2 = im2.resize((tw, th), Image.Resampling.LANCZOS)

    pad = 24
    cap_h = 46
    canvas = Image.new("RGB", (tw * 2 + pad * 3, th + cap_h + pad * 2), (255, 255, 255))
    cd = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 25)
    except Exception:
        font = ImageFont.load_default()

    canvas.paste(i1, (pad, pad))
    cd.rectangle([pad, pad, pad + tw, pad + th], outline=(195, 208, 216), width=2)
    cd.text((pad + 10, pad + th + 10), "(a) Active Baseline Trial (T1a): Study Banner, Locked Controls & Animated Target Guide", fill=(18, 33, 40), font=font)

    x2 = pad * 2 + tw
    canvas.paste(i2, (x2, pad))
    cd.rectangle([x2, pad, x2 + tw, pad + th], outline=(195, 208, 216), width=2)
    cd.text((x2 + 10, pad + th + 10), "(b) Post-Trial Evaluation Survey: Live Objective Fidelity, NASA-TLX, CSI & 10-Item SUS", fill=(18, 33, 40), font=font)

    canvas.save(FIGS / "figA1_study_apparatus.png", optimize=True)
    print("Built figA1_study_apparatus.png")


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        shots = capture_live_screenshots(Path(td))
        build_fig1_teaser()
        build_fig2_interface(shots)
        build_fig3_pipeline_strips()
        build_fig5_case_studies_placeholder()
        build_figA1_study_apparatus(shots)
    print("All visual figures built in", FIGS)


if __name__ == "__main__":
    main()
