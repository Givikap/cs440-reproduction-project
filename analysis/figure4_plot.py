"""Plot Figure 4 from the logs of its four runs, in the paper's style."""

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from analysis.util.logs import read_run
from scripts.util.config import COMBOS

TITLES = [
    "Throughput (Mbps)",
    "Frames Per Second",
    "Packet Droprate (%)",
    "Per-Frame Latency (ms)",
]

COLORS = {
    "cross": "yellow",
    "video": "red",
    "fps": "green",
    "drops": "red",
    "encode": "skyblue",
    "decode": "purple",
    "queuing": "yellow",
    "transport": "green",
    "jitter": "red",
}

STYLE = {
    "pdf.fonttype": 42,
    "font.size": 5.5,
    "axes.titlesize": 5,
    "axes.labelsize": 5,
    "axes.titlepad": 2,
    "axes.linewidth": 0.6,
    "lines.linewidth": 0.8,
    "xtick.labelsize": 4.5,
    "ytick.labelsize": 4.5,
    "xtick.major.size": 2,
    "ytick.major.size": 2,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "xtick.major.pad": 1.5,
    "ytick.major.pad": 1.5,
    "axes.labelpad": 1,
}


def draw_column(axes, run):
    throughput, fps, drops, latency = axes

    data = read_run(run)
    limit = data["params"]["limit"]

    # Stacked, so the top of the band is what the link actually carried
    throughput.stackplot(
        data["video_mbps"].index,
        data["cross_mbps"],
        data["video_mbps"],
        colors=[COLORS["cross"], COLORS["video"]],
        alpha=0.5,
        linewidth=0,
    )
    throughput.axhline(limit, color="black", linestyle="-.", linewidth=1)

    fps.plot(data["fps"].index, data["fps"], color=COLORS["fps"])

    arrived, delivered = data["arrived"], data["delivered"]
    drop_percent = ((arrived - delivered) / arrived * 100).fillna(0)

    drops.plot(drop_percent.index, drop_percent, color=COLORS["drops"])

    frames = data["frames"]

    latency.stackplot(
        frames["time"],
        frames["encode"],
        frames["transport"],
        frames["queuing"],
        frames["jitter"],
        frames["decode"],
        colors=[
            COLORS["encode"],
            COLORS["transport"],
            COLORS["queuing"],
            COLORS["jitter"],
            COLORS["decode"],
        ],
        alpha=0.5,
        linewidth=0,
    )

    # Fixed axes like the paper's, so peaks past the top are cut off
    limits = [limit, 50, 100, 250]
    tops = [1.5 * limit, 70, 110, 450]

    for ax, tick, top in zip(axes, limits, tops):
        ax.set_ylim(0, top)
        ax.set_yticks([0, tick])


def add_legend(fig, title, handles, loc, x):
    legend = fig.legend(
        handles=handles,
        ncol=3,
        loc=loc,
        bbox_to_anchor=(x, 0.84),
        fancybox=False,
        edgecolor="black",
        framealpha=1,
        fontsize=5,
        handlelength=2,
        columnspacing=1.2,
        borderpad=0.3,
        labelspacing=0.2,
    )
    legend.get_frame().set_linewidth(0.6)

    fig.canvas.draw()
    box = legend.get_window_extent().transformed(fig.transFigure.inverted())
    fig.text(
        (box.x0 + box.x1) / 2,
        box.y1 + 0.06,
        title,
        ha="center",
        va="bottom",
        fontsize=5.5,
    )


def plot(runs, plot_path):
    with plt.rc_context(STYLE):
        fig, grid = plt.subplots(
            4,
            4,
            figsize=(7.14, 2.1),
            sharex="col",
            gridspec_kw={"height_ratios": [2, 1, 1, 2]},
        )
        fig.subplots_adjust(
            left=0.04, right=0.99, top=0.69, bottom=0.17, hspace=0.95, wspace=0.18
        )

        for axes, run, (caption, _, _) in zip(grid.T, runs, COMBOS):
            draw_column(axes, run)

            for ax, title in zip(axes, TITLES):
                ax.set_title(title)

            axes[-1].set_xlabel("Time (s)")
            axes[-1].annotate(
                caption,
                xy=(0.5, 0),
                xycoords="axes fraction",
                xytext=(0, -24),
                textcoords="offset points",
                ha="center",
                va="top",
                weight="bold",
                fontsize=7,
                fontfamily="STIXGeneral",
            )

        add_legend(
            fig,
            "Throughput Graph Legend",
            [
                Patch(color=COLORS["cross"], alpha=0.5, lw=0, label="Cross flow"),
                Patch(color=COLORS["video"], alpha=0.5, lw=0, label="Video flow"),
                Line2D([], [], color="black", linestyle="-.", label="Enforced rate"),
            ],
            loc="center right",
            x=0.49,
        )
        add_legend(
            fig,
            "Per-frame Latency Graph Legend",
            [
                Patch(color=COLORS["encode"], alpha=0.5, lw=0, label="Encode"),
                Patch(color=COLORS["transport"], alpha=0.5, lw=0, label="Transport"),
                Patch(color=COLORS["queuing"], alpha=0.5, lw=0, label="Queuing Delay"),
                Patch(color=COLORS["jitter"], alpha=0.5, lw=0, label="Jitter Buffer"),
                Patch(color=COLORS["decode"], alpha=0.5, lw=0, label="Decode"),
            ],
            loc="center left",
            x=0.52,
        )

        plot_path.parent.mkdir(parents=True, exist_ok=True)

        fig.savefig(plot_path, bbox_inches="tight", pad_inches=0.05, dpi=300)
        plt.close(fig)
