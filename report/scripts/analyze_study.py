"""Statistical analysis & figure generator for Interactive Video Studio HCI Study Mode.

Usage:
  # Before study data is collected (creates clean placeholder Fig. 4):
  python report/scripts/analyze_study.py --placeholder

  # After exporting Trials CSV from Study Mode (/api/study/export.csv):
  python report/scripts/analyze_study.py --csv data/study/ivs_study_trials.csv
"""

from __future__ import annotations

import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
FIGS = ROOT / "report" / "figs"
FIGS.mkdir(parents=True, exist_ok=True)


def build_placeholder_fig4() -> None:
    fig, axes = plt.subplots(1, 4, figsize=(10.4, 1.90), dpi=300)
    titles = [
        "(a) RQ1: Path RMSE (%)\n& Timing Error (s)",
        "(b) RQ2: Full Renders\n& Correction Time",
        "(c) RQ2: Workload\n(NASA-TLX, 0–100)",
        "(d) RQ3: Agency & Usability\n(CSI / Control / SUS)",
    ]
    for ax, ttl in zip(axes, titles):
        ax.set_xlim(0, 1); ax.set_ylim(0, 1)
        ax.set_facecolor("#F8FAFC")
        for sp in ax.spines.values():
            sp.set_edgecolor("#94A3B8")
            sp.set_linestyle("--")
            sp.set_linewidth(0.9)
        ax.set_xticks([0.3, 0.7])
        ax.set_xticklabels(["Baseline", "Ours"], fontsize=7.5)
        ax.set_yticks([])
        ax.set_title(ttl, fontsize=7.8, fontweight="bold", color="#122128", pad=4)
        # Illustrative ghost paired lines to preview chart geometry
        for y0, y1 in [(0.74, 0.34), (0.66, 0.28), (0.80, 0.42)]:
            ax.plot([0.3, 0.7], [y0, y1], color="#CBD5E1", lw=1.0, ls=":")
            ax.scatter([0.3, 0.7], [y0, y1], color=["#E2B47A", "#7CC7CB"], s=16, zorder=3)
        ax.text(
            0.5, 0.50,
            "Pending study data",
            ha="center", va="center", fontsize=7.0, fontweight="bold", color="#B91C1C",
            bbox=dict(boxstyle="round,pad=0.28", fc="#FFF5F5", ec="#FCA5A5", lw=0.7),
        )
    plt.tight_layout(w_pad=0.9)
    fig.savefig(FIGS / "fig4_study_results.pdf", bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print("Built placeholder fig4_study_results.pdf")


def _f(val: str) -> float | None:
    s = (val or "").strip()
    if not s:
        return None
    if s in ("True", "False"):  # success flags -> success rate
        return 1.0 if s == "True" else 0.0
    try:
        return float(s)
    except ValueError:
        return None


def _paired_stats(a: list[float], b: list[float]) -> tuple[float, float, float, float, float]:
    """Return (mean_a, sd_a, mean_b, sd_b, cohen_dz). Also prints scipy p-value if available."""
    arr_a = np.array(a, dtype=float)
    arr_b = np.array(b, dtype=float)
    diff = arr_b - arr_a
    sd_d = float(np.std(diff, ddof=1)) if len(diff) > 1 else 0.0
    dz = float(np.mean(diff) / sd_d) if sd_d > 1e-9 else 0.0
    return (
        float(np.mean(arr_a)),
        float(np.std(arr_a, ddof=1)) if len(arr_a) > 1 else 0.0,
        float(np.mean(arr_b)),
        float(np.std(arr_b, ddof=1)) if len(arr_b) > 1 else 0.0,
        dz,
    )


MODE_B_METRICS = [
    ("bt1_pos_err_pct", "Position Error (\\%)"),
    ("t1_timing_err_s", "Timing Error (s)"),
    ("t1_success", "Success Rate"),
    ("elapsed_s", "Elapsed Time (s)"),
    ("full_renders", "Full Renders (\\#)"),
    ("direct_edits", "Direct Edits (\\#)"),
    ("agent_prompts", "AI Prompts (\\#)"),
    ("tlx_mean", "NASA-TLX (0--100)"),
    ("csi_mean", "CSI Mean (1--7)"),
    ("perceived_control", "Perceived Control (1--7)"),
    ("perceived_ownership", "Creative Ownership (1--7)"),
    ("sus_score", "SUS Score (0--100)"),
]


def analyze_mode_b(rows: list[dict]) -> None:
    """Paired Baseline vs Ours table for the Mode B controlled tasks (BT1a/BT1b)."""
    by_part: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        if r.get("status") == "completed" and r.get("task_id", "").startswith("bt1"):
            by_part[r["participant_id"]][r["condition"]] = r
    parts = sorted(p for p, c in by_part.items() if "baseline" in c and "studio" in c)
    print(f"\n{len(parts)} complete paired Mode B (BT1) participants: {parts}")
    if not parts:
        return
    try:
        from scipy import stats as sp_stats
    except ImportError:
        sp_stats = None
    print("=== Paired LaTeX Rows for the Mode B table ===")
    for col, label in MODE_B_METRICS:
        va, vb = [], []
        for p in parts:
            x = _f(by_part[p]["baseline"].get(col, ""))
            y = _f(by_part[p]["studio"].get(col, ""))
            if x is not None and y is not None:
                va.append(x); vb.append(y)
        if not va:
            continue
        ma, sda, mb, sdb, dz = _paired_stats(va, vb)
        stat_str, p_str = "--", "--"
        if sp_stats and len(va) >= 2 and len(set(a - b for a, b in zip(va, vb))) > 1:
            t_res = sp_stats.ttest_rel(vb, va)
            stat_str = f"t={t_res.statistic:.2f}"
            p_str = f"{t_res.pvalue:.3f}" if t_res.pvalue >= 0.001 else "<.001"
        print(f"{label} & {ma:.2f} ({sda:.2f}) & {mb:.2f} ({sdb:.2f}) & {stat_str} & {p_str} & {dz:.2f} \\\\")


def analyze_csv(csv_path: Path) -> None:
    rows = list(csv.DictReader(csv_path.open("r", encoding="utf-8")))
    analyze_mode_b(rows)
    t1_by_part: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        if r.get("status") != "completed":
            continue
        if r.get("task_id", "").startswith("t1"):
            t1_by_part[r["participant_id"]][r["condition"]] = r

    paired_parts = sorted([p for p, conds in t1_by_part.items() if "baseline" in conds and "studio" in conds])
    print(f"Loaded {len(rows)} rows; {len(paired_parts)} complete paired T1 participants: {paired_parts}")
    if not paired_parts:
        print("No complete Baseline+Ours pairs found yet; keeping placeholder Fig. 4.")
        build_placeholder_fig4()
        return

    try:
        from scipy import stats as sp_stats
    except ImportError:
        sp_stats = None

    metrics = [
        ("t1_path_rmse_pct", "Path RMSE (\\%)"),
        ("t1_timing_err_s", "Timing Error (s)"),
        ("elapsed_s", "Elapsed Time (s)"),
        ("full_renders", "Full Renders (\\#)"),
        ("direct_edits", "Direct Edits (\\#)"),
        ("agent_prompts", "AI Prompts (\\#)"),
        ("total_render_latency_ms", "Render Latency (ms)"),
        ("tlx_mean", "NASA-TLX (0--100)"),
        ("csi_mean", "CSI Mean (1--7)"),
        ("perceived_control", "Perceived Control (1--7)"),
        ("perceived_ownership", "Creative Ownership (1--7)"),
        ("sus_score", "SUS Score (0--100)"),
    ]

    print("\n=== Paired LaTeX Rows for Table 3 ===")
    metric_pairs: dict[str, tuple[list[float], list[float]]] = {}
    for col, label in metrics:
        va, vb = [], []
        for p in paired_parts:
            x = _f(t1_by_part[p]["baseline"].get(col, ""))
            y = _f(t1_by_part[p]["studio"].get(col, ""))
            if x is not None and y is not None:
                va.append(x); vb.append(y)
        if not va:
            continue
        metric_pairs[col] = (va, vb)
        ma, sda, mb, sdb, dz = _paired_stats(va, vb)
        p_str = "--"
        stat_str = "--"
        if sp_stats and len(va) >= 2:
            t_res = sp_stats.ttest_rel(vb, va)
            stat_str = f"t={t_res.statistic:.2f}"
            p_str = f"{t_res.pvalue:.3f}" if t_res.pvalue >= 0.001 else "<.001"
        print(f"{label} & {ma:.2f} ({sda:.2f}) & {mb:.2f} ({sdb:.2f}) & {stat_str} & {p_str} & {dz:.2f} \\\\")

    # Generate publication-ready paired slope + mean plot (Fig. 4)
    fig, axes = plt.subplots(1, 4, figsize=(10.4, 2.45), dpi=300)
    plot_specs = [
        ("t1_path_rmse_pct", "(a) RQ1: Path RMSE (%)", "Lower is better"),
        ("full_renders", "(b) RQ2: Full Renders (#)", "Budget = 3"),
        ("tlx_mean", "(c) RQ2: NASA-TLX", "Lower is better"),
        ("sus_score", "(d) RQ3: SUS Usability", "Higher is better"),
    ]
    for ax, (col, ttl, sub) in zip(axes, plot_specs):
        va, vb = metric_pairs.get(col, ([], []))
        for x, y in zip(va, vb):
            ax.plot([0, 1], [x, y], color="#94A3B8", lw=0.9, alpha=0.75)
            ax.scatter([0, 1], [x, y], color=["#D97706", "#0B8D94"], s=20, zorder=3)
        if va:
            ax.plot([0, 1], [np.mean(va), np.mean(vb)], color="#0F172A", lw=2.2, marker="D", markersize=5, zorder=4)
        ax.set_xlim(-0.35, 1.35)
        ax.set_xticks([0, 1])
        ax.set_xticklabels(["Baseline", "Ours"], fontsize=8)
        ax.set_title(f"{ttl}\n({sub})", fontsize=7.6, fontweight="bold", color="#122128")
        ax.grid(axis="y", linestyle=":", alpha=0.5)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
    plt.tight_layout(w_pad=0.9)
    fig.savefig(FIGS / "fig4_study_results.pdf", bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print("Updated fig4_study_results.pdf with live study results!")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--placeholder", action="store_true")
    ap.add_argument("--csv", type=Path, default=None)
    args = ap.parse_args()
    if args.csv and args.csv.exists():
        analyze_csv(args.csv)
    else:
        build_placeholder_fig4()


if __name__ == "__main__":
    main()
