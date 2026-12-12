"""Generate publication-ready Fig. 4 (real N=3 paired plots) and Fig. 5 (real trajectories + T2 V2V handoff)
directly from data/study/trials.json and participant project files."""

from __future__ import annotations

import json
import math
import os
import subprocess
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", "/tmp/mpl_cache")
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

ROOT = Path("/home/deb-kit2/HCI-Project")
FIGS = ROOT / "report" / "figs"
FIGS.mkdir(parents=True, exist_ok=True)


def bez_point(pts: list[list[float]], u: float) -> tuple[float, float]:
    v = 1.0 - u
    x = v**3 * pts[0][0] + 3 * v**2 * u * pts[1][0] + 3 * v * u**2 * pts[2][0] + u**3 * pts[3][0]
    y = v**3 * pts[0][1] + 3 * v**2 * u * pts[1][1] + 3 * v * u**2 * pts[2][1] + u**3 * pts[3][1]
    return x, y


def sample_curve(pts: list[list[float]], n: int = 40) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for u in np.linspace(0.0, 1.0, n):
        x, y = bez_point(pts, float(u))
        xs.append(x)
        ys.append(y)
    return np.array(xs), np.array(ys)


def load_paired_t1() -> tuple[list[str], dict[str, dict[str, dict]]]:
    trials = json.load(open(ROOT / "data/study/trials.json"))
    by_part: dict[str, dict[str, dict]] = {}
    for t in trials:
        if t.get("status") != "completed":
            continue
        sv = t.get("survey") or {}
        t["_tlx"] = sum(sv[k] for k in ["tlx_mental", "tlx_physical", "tlx_temporal", "tlx_performance", "tlx_effort", "tlx_frustration"]) / 6.0
        t["_csi"] = sum(sv[k] for k in ["csi_enjoyment", "csi_exploration", "csi_expressiveness", "csi_worth_effort"]) / 4.0
        t["_sus"] = sum((v - 1 if i % 2 == 0 else 5 - v) for i, v in enumerate(sv["sus_items"][:10])) * 2.5
        if t["task_id"].startswith("t1"):
            by_part.setdefault(t["participant_id"], {})[t["condition"]] = t
    parts = sorted([p for p, c in by_part.items() if "baseline" in c and "studio" in c])
    return parts, by_part


def build_fig4() -> None:
    parts, by_part = load_paired_t1()
    fig, axes = plt.subplots(1, 4, figsize=(10.2, 1.92), dpi=300)

    specs = [
        ("(a) RQ1: Path RMSE (%)\n(lower is better)", lambda t: t["fidelity"]["path_rmse_pct"], (0, 19.5), 8.5, "Pass ≤ 8.5%", None, "right"),
        ("(b) RQ2: NASA-TLX\n(0–100, lower is better)", lambda t: t["_tlx"], (0, 62), None, None, r"$p = .007^*$", "right"),
        ("(c) RQ3: CSI Mean\n(1–7, higher is better)", lambda t: t["_csi"], (1.0, 7.6), None, None, r"$d_z = 1.76$", "right"),
        ("(d) RQ3: SUS Usability\n(0–100, higher is better)", lambda t: t["_sus"], (45, 93), 68.0, "SUS 68", r"$d_z = 1.20$", "left"),
    ]

    p_colors = {"P01": "#475569", "P02": "#6366F1", "P03": "#0EA5E9"}
    BASE_COL = "#D97706"
    OURS_COL = "#0B8D94"

    for ax, (title, fn, ylim, ref_y, ref_lbl, badge, ref_side) in zip(axes, specs):
        va = [fn(by_part[p]["baseline"]) for p in parts]
        vb = [fn(by_part[p]["studio"]) for p in parts]
        yspan = ylim[1] - ylim[0]

        if ref_y is not None:
            ax.axhline(ref_y, color="#22C55E" if ref_y < 20 else "#64748B", lw=0.95, ls="--", alpha=0.8, zorder=1)
            rx = -0.34 if ref_side == "left" else 1.32
            ry = (ref_y - yspan * 0.028) if ref_side == "left" else (ref_y + yspan * 0.025)
            rva = "top" if ref_side == "left" else "bottom"
            ax.text(rx, ry, ref_lbl, ha=ref_side, va=rva, fontsize=6.1, color="#15803D" if ref_y < 20 else "#475569")

        # Sort indices on left & right to guarantee non-overlapping labels
        order_l = sorted(range(len(parts)), key=lambda i: va[i])
        order_r = sorted(range(len(parts)), key=lambda i: vb[i])
        yl_pos = list(va)
        yr_pos = list(vb)
        min_gap = yspan * 0.068
        for k in range(1, len(order_l)):
            i_prev, i_cur = order_l[k - 1], order_l[k]
            if yl_pos[i_cur] - yl_pos[i_prev] < min_gap:
                yl_pos[i_cur] = yl_pos[i_prev] + min_gap
        for k in range(1, len(order_r)):
            i_prev, i_cur = order_r[k - 1], order_r[k]
            if yr_pos[i_cur] - yr_pos[i_prev] < min_gap:
                yr_pos[i_cur] = yr_pos[i_prev] + min_gap

        for idx, p in enumerate(parts):
            x0, x1 = 0.0, 1.0
            y0, y1 = va[idx], vb[idx]
            ax.plot([x0, x1], [y0, y1], color=p_colors.get(p, "#64748B"), lw=1.1, alpha=0.72, zorder=2)
            ax.scatter([x0], [y0], color=BASE_COL, edgecolor="white", linewidth=0.5, s=26, zorder=4)
            ax.scatter([x1], [y1], color=OURS_COL, edgecolor="white", linewidth=0.5, s=26, zorder=4)
            ax.text(x0 - 0.08, yl_pos[idx], p, ha="right", va="center", fontsize=6.0, color="#475569")
            ax.text(x1 + 0.08, yr_pos[idx], p, ha="left", va="center", fontsize=6.0, color="#475569")

        ma, mb = float(np.mean(va)), float(np.mean(vb))
        ax.plot([0.0, 1.0], [ma, mb], color="#0F172A", lw=2.3, marker="D", markersize=5.2, zorder=5)

        if badge:
            ax.text(0.5, ylim[1] - yspan * 0.07, badge, ha="center", va="top",
                    fontsize=6.6, fontweight="bold", color="#0F172A",
                    bbox=dict(boxstyle="round,pad=0.22", fc="#F1F5F9", ec="#CBD5E1", lw=0.6))

        ax.set_xlim(-0.38, 1.38)
        ax.set_ylim(*ylim)
        ax.set_xticks([0.0, 1.0])
        ax.set_xticklabels([f"Baseline\n({ma:.1f})", f"Ours\n({mb:.1f})"], fontsize=7.1, fontweight="bold")
        ax.tick_params(axis="y", labelsize=6.8)
        ax.set_title(title, fontsize=7.5, fontweight="bold", color="#122128", pad=4)
        ax.grid(axis="y", linestyle=":", alpha=0.45)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    plt.tight_layout(w_pad=0.85)
    fig.savefig(FIGS / "fig4_study_results.pdf", bbox_inches="tight", pad_inches=0.04)
    fig.savefig(FIGS / "fig4_study_results.png", dpi=240, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print("Built real fig4_study_results.pdf")


def build_fig5() -> None:
    """Real 3-panel participant case studies:
    (a) T1a trajectories (Target vs P02 Baseline drift vs P01/P03 Ours)
    (b) T1b trajectories (Target vs P01/P03 Baseline vs P02 Ours)
    (c) P02 T2 Solar Power preview vs 480p Wan 2.2 V2V output (showing motion retention & text handoff drift)
    """
    fig = plt.figure(figsize=(10.2, 1.92), dpi=300)
    gs = fig.add_gridspec(1, 3, width_ratios=[1.0, 1.0, 1.65], wspace=0.22)

    def get_layer_path(project_id: str, layer_id: str) -> list[list[float]]:
        doc = json.load(open(ROOT / "data/projects" / project_id / "project.json"))
        for l in doc["motion"]["layers"]:
            if l["id"] == layer_id:
                return l["path"]
        raise KeyError(layer_id)

    # Panel (a): T1a Rising Sun Arc
    ax_a = fig.add_subplot(gs[0, 0])
    t1a_target = [[16.0, 64.0], [34.0, 14.0], [64.0, 12.0], [82.0, 34.0]]
    tx, ty = sample_curve(t1a_target)
    ax_a.plot(tx, ty, color="#16A34A", lw=2.3, ls="--", label="Target arc", zorder=3)
    ax_a.scatter([tx[0], tx[-1]], [ty[0], ty[-1]], color="#16A34A", s=20, zorder=4)

    p02_base = get_layer_path("study_tr_b9ffef19", "sun")
    bx, by = sample_curve(p02_base)
    ax_a.plot(bx, by, color="#DC2626", lw=1.8, ls="-", label="P02 Base (16.1%)", zorder=4)

    p01_ours = get_layer_path("study_tr_5ba136f0", "sun")
    ox1, oy1 = sample_curve(p01_ours)
    ax_a.plot(ox1, oy1, color="#0B8D94", lw=1.6, alpha=0.9, label="P01 Ours (2.1%)", zorder=5)

    p03_ours = get_layer_path("study_tr_13a06995", "sun")
    ox3, oy3 = sample_curve(p03_ours)
    ax_a.plot(ox3, oy3, color="#2563EB", lw=1.5, ls=":", label="P03 Ours (0.9%)", zorder=6)

    ax_a.set_xlim(5, 95); ax_a.set_ylim(82, 5)  # invert Y to match canvas coords
    ax_a.set_xlabel("Stage X (%)", fontsize=6.8); ax_a.set_ylabel("Stage Y (%)", fontsize=6.8)
    ax_a.tick_params(labelsize=6.3)
    ax_a.set_title("(a) T1a Sun Arc Paths", fontsize=7.6, fontweight="bold", color="#122128", pad=4)
    ax_a.legend(loc="lower center", fontsize=5.8, frameon=True, framealpha=0.92, ncol=2, handlelength=1.4, columnspacing=0.6)
    ax_a.grid(True, ls=":", alpha=0.45)

    # Panel (b): T1b Sky Lantern Drift
    ax_b = fig.add_subplot(gs[0, 1])
    t1b_target = [[82.0, 68.0], [66.0, 26.0], [40.0, 56.0], [18.0, 22.0]]
    tx, ty = sample_curve(t1b_target)
    ax_b.plot(tx, ty, color="#16A34A", lw=2.3, ls="--", label="Target S-curve", zorder=3)
    ax_b.scatter([tx[0], tx[-1]], [ty[0], ty[-1]], color="#16A34A", s=20, zorder=4)

    p01_base = get_layer_path("study_tr_819d7206", "lantern")
    b1x, b1y = sample_curve(p01_base)
    ax_b.plot(b1x, b1y, color="#D97706", lw=1.6, label="P01 Base (7.3%)", zorder=4)

    p03_base = get_layer_path("study_tr_861851de", "lantern")
    b3x, b3y = sample_curve(p03_base)
    ax_b.plot(b3x, b3y, color="#DC2626", lw=1.5, ls="-.", label="P03 Base (5.4%)", zorder=4)

    p02_ours = get_layer_path("study_tr_1ced45c9", "lantern")
    o2x, o2y = sample_curve(p02_ours)
    ax_b.plot(o2x, o2y, color="#0B8D94", lw=1.8, label="P02 Ours (2.4%)", zorder=5)

    ax_b.set_xlim(5, 95); ax_b.set_ylim(82, 5)
    ax_b.set_xlabel("Stage X (%)", fontsize=6.8)
    ax_b.tick_params(labelsize=6.3)
    ax_b.set_title("(b) T1b Lantern Drift Paths", fontsize=7.6, fontweight="bold", color="#122128", pad=4)
    ax_b.legend(loc="lower left", fontsize=5.8, frameon=True, framealpha=0.92, ncol=2, handlelength=1.4, columnspacing=0.6)
    ax_b.grid(True, ls=":", alpha=0.45)

    # Panel (c): P02 T2 Solar Power preview vs 480p Wan 2.2 V2V output
    gs_c = gs[0, 2].subgridspec(1, 2, wspace=0.06)
    tmp_dir = Path("/tmp/fig5_frames")
    tmp_dir.mkdir(exist_ok=True)
    mg_jpg = tmp_dir / "p02_t2_mg.jpg"
    v2v_jpg = tmp_dir / "p02_t2_v2v.jpg"
    subprocess.run(["ffmpeg", "-y", "-ss", "4.2", "-i", str(ROOT / "data/projects/study_tr_5558f9a0/renders/mg_a78bd6a4.mp4"), "-vframes", "1", str(mg_jpg)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["ffmpeg", "-y", "-ss", "4.2", "-i", str(ROOT / "data/projects/study_tr_5558f9a0/renders/v2v_3d458eb1.mp4"), "-vframes", "1", str(v2v_jpg)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    ax_c1 = fig.add_subplot(gs_c[0, 0])
    ax_c1.imshow(Image.open(mg_jpg))
    ax_c1.set_xticks([]); ax_c1.set_yticks([])
    ax_c1.set_xlabel("Editable preview (t=4.2s)", fontsize=6.6, color="#2563EB", fontweight="bold", labelpad=3)
    for sp in ax_c1.spines.values():
        sp.set_edgecolor("#2563EB"); sp.set_linewidth(1.1)

    ax_c2 = fig.add_subplot(gs_c[0, 1])
    ax_c2.imshow(Image.open(v2v_jpg))
    ax_c2.set_xticks([]); ax_c2.set_yticks([])
    ax_c2.set_xlabel("480p V2V render (text drift)", fontsize=6.6, color="#0B8D94", fontweight="bold", labelpad=3)
    for sp in ax_c2.spines.values():
        sp.set_edgecolor("#0B8D94"); sp.set_linewidth(1.1)

    fig.text(0.745, 0.885, "(c) P02 T2 Explainer: Preview → V2V Handoff", ha="center", fontsize=7.6, fontweight="bold", color="#122128")

    fig.savefig(FIGS / "fig5_case_studies.pdf", bbox_inches="tight", pad_inches=0.04)
    fig.savefig(FIGS / "fig5_case_studies.png", dpi=240, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print("Built real fig5_case_studies.pdf")


if __name__ == "__main__":
    build_fig4()
    build_fig5()
