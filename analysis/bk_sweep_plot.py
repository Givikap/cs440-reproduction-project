"""Plot the QLDL Bk parameter sweep across all four summary views."""

import argparse
from pathlib import Path

import matplotlib.colors as mcolors
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSV = ROOT / "artifacts" / "figure4_metrics_all.csv"
DEFAULT_OUT = ROOT / "artifacts" / "bk_sweep"

BK_VALUES = [0.2, 0.4, 0.6]
LIMIT_COLORS = {5: "#0072B2", 10: "#E69F00", 20: "#009E73"}
BK_COLORS = {0.2: "#D55E00", 0.4: "#0072B2", 0.6: "#009E73"}
BASELINE_SPECS = [
    ("(a)", "(a) GCC + Shaper", "#6E6E6E", "s", "--"),
    ("(b)", "(b) DirectABC + Shaper", "#CC79A7", "^", "-."),
    ("(c)", "(c) GCC + Policer", "#D4A017", "v", ":"),
]
QLDL_COLS = [
    ("(d) bk0.2", "QLDL bk=0.2", 0.2),
    ("(d) bk0.4", "QLDL bk=0.4", 0.4),
    ("(d) bk0.6", "QLDL bk=0.6", 0.6),
]
SCENARIO_KEYS = ["id", "limit", "cross_off"]

STYLE = {
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "font.family": "sans-serif",
    "font.size": 9,
    "axes.titlesize": 10,
    "axes.labelsize": 9,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "axes.linewidth": 0.8,
}


def load_sweep_data(csv_path):
    """Load metrics CSV, compute link utilization, and return full + QLDL DataFrames."""
    df = pd.read_csv(csv_path).copy()
    df["util_%"] = df["video_mbps"] / df["limit"] * 100.0
    df["bk"] = df["column"].str.extract(r"^\(d\)\s*bk([0-9.]+)$")[0].astype(float)

    qldl = df[df["bk"].isin(BK_VALUES)].copy()
    qldl = qldl.sort_values(SCENARIO_KEYS + ["bk"]).reset_index(drop=True)
    return df, qldl


def save_figure(fig, out_dir, stem):
    """Save figure as both 300-DPI PNG and vector PDF."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        kwargs = {"bbox_inches": "tight", "pad_inches": 0.08}
        if ext == "png":
            kwargs["dpi"] = 300
        fig.savefig(out_dir / f"{stem}.{ext}", **kwargs)
    plt.close(fig)


def plot_slopegraph(df, qldl, out_dir):
    """Figure 1: Paired slopegraph + median/IQR small multiples across 18 scenarios."""
    panels = [
        ("util_%", "Link Utilization (%)", (55, 96)),
        ("drop_%", "Packet Drop Rate (%)", (-0.8, 36.5)),
        ("frame_rate", "Frame Rate (fps)", (31, 61.5)),
        ("freezes_per_min", "Freezes / min", (-0.2, 8.2)),
        ("latency_p99", "p99 Latency (ms)", (80, 420)),
    ]

    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(1, 5, figsize=(15, 3.6), sharex=True)

        med_b = df[df["column"] == "(b)"]
        med_c = df[df["column"] == "(c)"]

        for ax, (metric, title, ylim) in zip(axes, panels):
            for (_, limit, cross_off), grp in qldl.groupby(SCENARIO_KEYS):
                grp = grp.sort_values("bk")
                marker = "o" if cross_off == 15 else "s"
                ax.plot(
                    grp["bk"],
                    grp[metric],
                    color=LIMIT_COLORS[int(limit)],
                    marker=marker,
                    markersize=3.2,
                    linewidth=0.95,
                    alpha=0.40,
                    zorder=2,
                )

            stats = (
                qldl.groupby("bk")[metric]
                .agg(
                    p25=lambda s: s.quantile(0.25),
                    med="median",
                    p75=lambda s: s.quantile(0.75),
                )
                .reindex(BK_VALUES)
            )
            ax.fill_between(
                BK_VALUES,
                stats["p25"],
                stats["p75"],
                color="#111111",
                alpha=0.14,
                zorder=3,
            )
            ax.plot(
                BK_VALUES,
                stats["med"],
                color="#111111",
                linewidth=2.2,
                marker="D",
                markersize=5,
                zorder=6,
            )

            ax.axhline(
                med_b[metric].median(),
                color="#CC79A7",
                linestyle="--",
                linewidth=1.2,
                zorder=4,
            )
            ax.axhline(
                med_c[metric].median(),
                color="#B8860B",
                linestyle=":",
                linewidth=1.4,
                zorder=4,
            )

            ax.set_title(title, pad=6)
            ax.set_xticks(BK_VALUES)
            ax.set_xticklabels([f"{b:.1f}" for b in BK_VALUES])
            ax.set_xlim(0.12, 0.68)
            ax.set_ylim(*ylim)
            ax.set_xlabel("Bk threshold")
            ax.grid(True, alpha=0.25)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)

        legend_handles = [
            Line2D([], [], color=LIMIT_COLORS[5], lw=1.5, label="5 Mbps"),
            Line2D([], [], color=LIMIT_COLORS[10], lw=1.5, label="10 Mbps"),
            Line2D([], [], color=LIMIT_COLORS[20], lw=1.5, label="20 Mbps"),
            Line2D(
                [], [], color="#444444", marker="o", ms=4, lw=0, label="cross_off=15 s"
            ),
            Line2D(
                [], [], color="#444444", marker="s", ms=4, lw=0, label="cross_off=30 s"
            ),
            Line2D(
                [],
                [],
                color="#111111",
                marker="D",
                ms=5,
                lw=2.2,
                label="Median (shaded IQR)",
            ),
            Line2D(
                [],
                [],
                color="#CC79A7",
                ls="--",
                lw=1.2,
                label="(b) DirectABC+Shaper med.",
            ),
            Line2D(
                [], [], color="#B8860B", ls=":", lw=1.4, label="(c) GCC+Policer med."
            ),
        ]

        fig.legend(
            handles=legend_handles,
            loc="upper center",
            bbox_to_anchor=(0.5, 1.0),
            ncol=4,
            frameon=True,
            framealpha=0.95,
            fontsize=8,
            columnspacing=1.3,
        )
        fig.subplots_adjust(top=0.80, bottom=0.14, left=0.04, right=0.99, wspace=0.28)
        save_figure(fig, out_dir, "bk_sweep_slopegraph")


def plot_pareto(df, out_dir):
    """Figure 2: Pareto / operating-point trajectory vs. baselines (a)-(c)."""
    col_specs = [
        ("(a)", "(a) GCC + Shaper", "#6E6E6E", "s", 65),
        ("(b)", "(b) DirectABC + Shaper", "#CC79A7", "^", 75),
        ("(c)", "(c) GCC + Policer", "#D4A017", "v", 75),
        ("(d) bk0.2", "QLDL bk=0.2", BK_COLORS[0.2], "o", 85),
        ("(d) bk0.4", "QLDL bk=0.4", BK_COLORS[0.4], "o", 85),
        ("(d) bk0.6", "QLDL bk=0.6", BK_COLORS[0.6], "o", 85),
    ]

    summary = {}
    for col, *_ in col_specs:
        sub = df[df["column"] == col]
        summary[col] = {
            m: (
                float(sub[m].quantile(0.25)),
                float(sub[m].median()),
                float(sub[m].quantile(0.75)),
            )
            for m in ("util_%", "drop_%", "latency_p99")
        }

    panels = [
        ("drop_%", "Packet Drop Rate (%)", (-1.5, 25.5)),
        ("latency_p99", "p99 Frame Latency (ms)", (85, 580)),
    ]

    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(2, 1, figsize=(6.4, 7.8), sharey=True)

        for ax_idx, (ax, (x_metric, xlabel, xlim)) in enumerate(zip(axes, panels)):
            for col, label, color, marker, size in col_specs:
                xp25, xmed, xp75 = summary[col][x_metric]
                yp25, ymed, yp75 = summary[col]["util_%"]

                ax.errorbar(
                    xmed,
                    ymed,
                    xerr=[[xmed - xp25], [xp75 - xmed]],
                    yerr=[[ymed - yp25], [yp75 - ymed]],
                    fmt="none",
                    ecolor=color,
                    elinewidth=1.2,
                    capsize=3,
                    alpha=0.70,
                    zorder=3,
                )
                ax.scatter(
                    xmed,
                    ymed,
                    s=size,
                    color=color,
                    marker=marker,
                    edgecolors="black",
                    linewidths=0.8,
                    zorder=5,
                    label=label if ax_idx == 0 else None,
                )

            # Directional arrows along bk = 0.2 -> 0.4 -> 0.6
            bk_cols = ["(d) bk0.2", "(d) bk0.4", "(d) bk0.6"]
            for c_from, c_to in zip(bk_cols[:-1], bk_cols[1:]):
                x0, y0 = summary[c_from][x_metric][1], summary[c_from]["util_%"][1]
                x1, y1 = summary[c_to][x_metric][1], summary[c_to]["util_%"][1]
                ax.annotate(
                    "",
                    xy=(x1, y1),
                    xytext=(x0, y0),
                    arrowprops={
                        "arrowstyle": "-|>",
                        "color": "#222222",
                        "lw": 1.3,
                        "shrinkA": 6,
                        "shrinkB": 6,
                        "connectionstyle": "arc3,rad=0.12",
                    },
                    zorder=4,
                )

            ax.set_xlabel(xlabel)
            ax.set_ylabel("Link Utilization (%)")
            ax.set_xlim(*xlim)
            ax.set_ylim(43, 93)
            ax.grid(True, alpha=0.25)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)

        handles, labels = axes[0].get_legend_handles_labels()
        fig.legend(
            handles,
            labels,
            loc="upper center",
            bbox_to_anchor=(0.5, 1.0),
            ncol=2,
            frameon=True,
            framealpha=0.95,
            fontsize=8.5,
            columnspacing=1.5,
        )
        fig.subplots_adjust(top=0.87, bottom=0.07, left=0.12, right=0.97, hspace=0.28)
        save_figure(fig, out_dir, "bk_sweep_pareto")


def plot_cdf(df, out_dir):
    """Figure 3: CDFs across the 18 scenarios."""
    panels = [
        ("drop_%", "Packet Drop Rate (%)", (-0.5, 36)),
        ("frame_rate", "Frame Rate (fps)", (32, 60.5)),
        ("freezes_per_min", "Freezes / min", (-0.2, 11.0)),
        ("latency_p99", "p99 Frame Latency (ms)", (70, 720)),
    ]

    curves = [
        ("(d) bk0.2", "QLDL bk=0.2", BK_COLORS[0.2], "-", 2.1, 1.0),
        ("(d) bk0.4", "QLDL bk=0.4", BK_COLORS[0.4], "-", 2.1, 1.0),
        ("(d) bk0.6", "QLDL bk=0.6", BK_COLORS[0.6], "-", 2.1, 1.0),
        ("(a)", "(a) GCC + Shaper", "#6E6E6E", "--", 1.35, 0.85),
        ("(b)", "(b) DirectABC + Shaper", "#CC79A7", "-.", 1.35, 0.85),
        ("(c)", "(c) GCC + Policer", "#D4A017", ":", 1.5, 0.90),
    ]

    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(2, 2, figsize=(10.5, 7.0), sharey=True)
        axes_flat = axes.ravel()

        for idx, (ax, (metric, xlabel, xlim)) in enumerate(zip(axes_flat, panels)):
            ax.axhline(0.5, color="#888888", linestyle="--", linewidth=0.8, alpha=0.6)
            for col, label, color, ls, lw, alpha in curves:
                vals = np.sort(df.loc[df["column"] == col, metric].to_numpy())
                n = len(vals)
                xs = np.concatenate(([vals[0]], vals))
                ys = np.concatenate(([0.0], np.arange(1, n + 1) / n))
                ax.step(
                    xs,
                    ys,
                    where="post",
                    color=color,
                    linestyle=ls,
                    linewidth=lw,
                    alpha=alpha,
                    label=label if idx == 0 else None,
                    zorder=4 if col.startswith("(d)") else 3,
                )

            ax.set_xlabel(xlabel)
            ax.set_xlim(*xlim)
            ax.set_ylim(0.0, 1.03)
            ax.set_yticks([0.0, 0.25, 0.5, 0.75, 1.0])
            ax.grid(True, alpha=0.25)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            if idx % 2 == 0:
                ax.set_ylabel("CDF")

        handles, labels = axes_flat[0].get_legend_handles_labels()
        fig.legend(
            handles,
            labels,
            loc="upper center",
            bbox_to_anchor=(0.5, 1.0),
            ncol=3,
            frameon=True,
            framealpha=0.95,
            fontsize=8.5,
            columnspacing=1.5,
        )
        fig.subplots_adjust(
            top=0.89, bottom=0.08, left=0.07, right=0.98, hspace=0.28, wspace=0.10
        )
        save_figure(fig, out_dir, "bk_sweep_cdf")


def _text_color_for_bg(rgba):
    """Return high-contrast text color (white or black) for an RGBA cell color."""
    r, g, b, _ = rgba
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "white" if luminance < 0.52 else "#111111"


def plot_heatmap(qldl, out_dir):
    """Figure 4: 18-scenario x 3-Bk annotated heatmaps."""
    scenarios = (
        qldl[SCENARIO_KEYS]
        .drop_duplicates()
        .sort_values(SCENARIO_KEYS)
        .reset_index(drop=True)
    )
    row_labels = [
        f"{row.id} | {int(row.limit):2d} Mbps | off={int(row.cross_off)}s"
        for row in scenarios.itertuples()
    ]

    panel_specs = [
        ("drop_%", "Drop Rate (%)", "YlOrRd", 0.0, 35.0, "{:.1f}", True),
        ("frame_rate", "Frame Rate (fps)", "YlGn", 33.0, 60.0, "{:.1f}", False),
        ("latency_p99", "p99 Latency (ms)", "OrRd", 95.0, 400.0, "{:.0f}", True),
    ]

    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(1, 3, figsize=(11.8, 7.6), sharey=True)

        for ax_idx, (
            ax,
            (metric, title, cmap_name, vmin, vmax, fmt, lower_better),
        ) in enumerate(zip(axes, panel_specs)):
            piv = qldl.pivot(index=SCENARIO_KEYS, columns="bk", values=metric).reindex(
                pd.MultiIndex.from_frame(scenarios, names=SCENARIO_KEYS)
            )[BK_VALUES]
            data = piv.to_numpy(dtype=float)
            cmap = plt.get_cmap(cmap_name)
            norm = mcolors.Normalize(vmin=vmin, vmax=vmax)

            im = ax.imshow(data, cmap=cmap, norm=norm, aspect="auto")

            for r in range(data.shape[0]):
                row_vals = data[r]
                best_val = row_vals.min() if lower_better else row_vals.max()
                for c in range(data.shape[1]):
                    val = row_vals[c]
                    is_best = np.isclose(val, best_val, atol=1e-9)
                    rgba = cmap(norm(val))
                    ax.text(
                        c,
                        r,
                        fmt.format(val),
                        ha="center",
                        va="center",
                        color=_text_color_for_bg(rgba),
                        fontsize=8.2,
                        fontweight="bold" if is_best else "normal",
                    )

            # Subtle cell gridlines and stronger video-group dividers
            ax.set_xticks(range(len(BK_VALUES)))
            ax.set_xticklabels([f"bk={b:.1f}" for b in BK_VALUES])
            ax.set_yticks(range(len(row_labels)))
            if ax_idx == 0:
                ax.set_yticklabels(row_labels, fontfamily="monospace", fontsize=8)
            else:
                ax.tick_params(axis="y", left=False)

            ax.set_xticks(np.arange(-0.5, len(BK_VALUES), 1), minor=True)
            ax.set_yticks(np.arange(-0.5, len(row_labels), 1), minor=True)
            ax.grid(which="minor", color="white", linestyle="-", linewidth=1.2)
            ax.tick_params(which="minor", bottom=False, left=False)

            for divider in (5.5, 11.5):
                ax.axhline(divider, color="#222222", linewidth=1.8)

            ax.set_title(title, pad=8)
            cbar = fig.colorbar(
                im,
                ax=ax,
                orientation="horizontal",
                fraction=0.035,
                pad=0.06,
                aspect=24,
            )
            cbar.ax.tick_params(labelsize=7.5)

        fig.subplots_adjust(top=0.95, bottom=0.08, left=0.25, right=0.98, wspace=0.12)
        save_figure(fig, out_dir, "bk_sweep_heatmap")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        type=Path,
        default=DEFAULT_CSV,
        help="Path to figure4_metrics_all.csv",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help="Output directory for generated PNG/PDF plots",
    )
    args = parser.parse_args()

    df, qldl = load_sweep_data(args.csv)
    plot_slopegraph(df, qldl, args.out)
    plot_pareto(df, args.out)
    plot_cdf(df, args.out)
    plot_heatmap(qldl, args.out)
    print(f"Saved 4 figures (PNG + PDF) to {args.out}")


if __name__ == "__main__":
    main()
