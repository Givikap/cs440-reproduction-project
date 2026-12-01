import argparse
import json
import math
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator


def read_mahimahi(path):
    start = None
    limited = False
    rows = []
    for line in path.read_text().splitlines():
        if line.startswith("# init timestamp:"):
            start = int(line.split(":")[1])
            continue
        if line.startswith("# queue:"):
            limited = "infinite" not in line
            continue
        fields = line.split()
        if len(fields) >= 3 and fields[1] in ("+", "-", "#"):
            ms = int(fields[0])
            delay = int(fields[3]) if fields[1] == "-" else 0
            rows.append(
                (ms / 1000, (ms - delay) / 1000, fields[1], int(fields[2]), delay)
            )
    columns = ["time", "arrival", "kind", "bytes", "delay"]
    return start, limited, pd.DataFrame(rows, columns=columns)


def read_last_video_arrival(path):
    last = 0
    for line in path.read_text().splitlines():
        if "packetInfo" in line:
            packet = json.loads(line.partition("): ")[2])["packetInfo"]
            last = max(last, packet["arrivalTimeMs"])
    return last


def per_second(times, values, seconds):
    return values.groupby(times.astype(int)).sum().reindex(range(seconds), fill_value=0)


def mbps(packets, seconds):
    return per_second(packets["time"], packets["bytes"], seconds) * 8 / 1e6


def no_data(ax):
    ax.text(
        0.5,
        0.5,
        "No data",
        transform=ax.transAxes,
        ha="center",
        va="center",
        color="gray",
    )


def draw_column(axes, run, colors):
    throughput, fps, drops, latency = axes

    if run is None:
        for ax in axes:
            no_data(ax)
        return 0, [None] * 4

    iperf_packet_bytes = 1432

    start, limited, link = read_mahimahi(run / "mm-uplink.log")
    seconds = math.ceil((read_last_video_arrival(run / "receiver.log") - start) / 1000)

    opportunities = link[link["kind"] == "#"]
    packets = link[link["kind"] != "#"]
    is_cross = packets["bytes"] == iperf_packet_bytes
    video, cross = packets[~is_cross], packets[is_cross]

    video_mbps = mbps(video[video["kind"] == "-"], seconds)
    cross_mbps = mbps(cross[cross["kind"] == "-"], seconds)
    throughput.fill_between(
        video_mbps.index, video_mbps, color=colors["video"], alpha=0.5, linewidth=0
    )
    throughput.fill_between(
        cross_mbps.index, cross_mbps, color=colors["cross"], alpha=0.5, linewidth=0
    )
    top_mbps = max(video_mbps.max(), cross_mbps.max())

    if limited:
        duration = opportunities["time"].max() - opportunities["time"].min()
        enforced_mbps = opportunities["bytes"].sum() * 8 / 1e6 / duration
        throughput.axhline(enforced_mbps, color="black", linestyle="-.", linewidth=1)
        top_mbps = max(top_mbps, enforced_mbps)

    no_data(fps)

    arrived = per_second(video["arrival"], (video["kind"] == "+").astype(int), seconds)
    delivered = per_second(
        video["arrival"], (video["kind"] == "-").astype(int), seconds
    )
    drop_percent = ((arrived - delivered) / arrived * 100).fillna(0)
    drops.plot(drop_percent.index, drop_percent, color="red")

    departed = video[(video["kind"] == "-") & (video["time"] < seconds)]
    latency.fill_between(
        departed["time"],
        departed["delay"],
        color=colors["queuing"],
        alpha=0.5,
        linewidth=0,
    )

    return seconds, [top_mbps, None, None, departed["delay"].max()]


def add_legend(fig, title, handles, loc, x):
    legend = fig.legend(
        handles=handles,
        ncol=3,
        loc=loc,
        bbox_to_anchor=(x, 0.89),
        fancybox=False,
        edgecolor="black",
        framealpha=1,
        fontsize=5,
        handlelength=2.5,
        columnspacing=1.5,
    )
    legend.get_frame().set_linewidth(0.5)
    fig.canvas.draw()
    box = legend.get_window_extent().transformed(fig.transFigure.inverted())
    fig.text(
        (box.x0 + box.x1) / 2,
        box.y1 + 0.02,
        title,
        ha="center",
        va="bottom",
        fontsize=6,
    )


def plot(runs, output):
    captions = [
        "(a) GCC + Shaper",
        "(b) Explicit Rate + Shaper",
        "(c) GCC + Policer",
        "(d) Explicit Rate + Policer (QLDL)",
    ]
    titles = [
        "Throughput (Mbps)",
        "Frames Per Second",
        "Packet Droprate (%)",
        "Per-Frame Latency (ms)",
    ]
    colors = {
        "cross": "yellow",
        "video": "red",
        "encode": "skyblue",
        "decode": "purple",
        "queuing": "yellow",
        "transport": "green",
        "jitter": "red",
    }
    style = {
        "pdf.fonttype": 42,
        "font.size": 5,
        "axes.titlesize": 5.5,
        "axes.titlepad": 2,
        "axes.linewidth": 0.6,
        "lines.linewidth": 0.8,
        "xtick.labelsize": 4.5,
        "ytick.labelsize": 4.5,
        "xtick.major.size": 2,
        "ytick.major.size": 2,
        "xtick.major.width": 0.5,
        "ytick.major.width": 0.5,
        "xtick.major.pad": 1.5,
        "ytick.major.pad": 1.5,
        "axes.labelpad": 1.5,
    }

    with plt.rc_context(style):
        fig, grid = plt.subplots(
            4,
            4,
            figsize=(7, 2.7),
            sharex=True,
            gridspec_kw={"height_ratios": [2, 1, 1, 2]},
        )

        seconds = 0
        maxima = []
        for col, (caption, run) in enumerate(zip(captions, runs)):
            axes = grid[:, col]
            run_seconds, run_maxima = draw_column(axes, run, colors)
            seconds = max(seconds, run_seconds)
            maxima.append(run_maxima)
            for ax, title in zip(axes, titles):
                ax.set_title(title)
            axes[-1].set_xlabel("Time (s)")
            axes[-1].annotate(
                caption,
                xy=(0.5, 0),
                xycoords="axes fraction",
                xytext=(0, -20),
                textcoords="offset points",
                ha="center",
                va="top",
                weight="bold",
                fontsize=7,
                fontfamily="STIXGeneral",
            )

        for row in range(4):
            values = [
                run_maxima[row] for run_maxima in maxima if run_maxima[row] is not None
            ]
            top = max(math.ceil(max(values)), 1) if values else None
            for ax in grid[row]:
                if top is None:
                    ax.set_yticks([])
                else:
                    ax.set_ylim(0, top)
                    ax.set_yticks([0, top])

        for ax in grid[2]:
            ax.set_ylim(0, 100)
            ax.set_yticks([0, 100])

        grid[0, 0].set_xlim(-0.03 * seconds, seconds)
        grid[0, 0].xaxis.set_major_locator(MaxNLocator(integer=True))

        fig.tight_layout(rect=(0, 0, 1, 0.8), h_pad=1.2, w_pad=3)

        add_legend(
            fig,
            "Throughput Graph Legend",
            [
                Patch(
                    color=colors["cross"], alpha=0.5, linewidth=0, label="Cross flow"
                ),
                Patch(
                    color=colors["video"], alpha=0.5, linewidth=0, label="Video flow"
                ),
                Line2D(
                    [],
                    [],
                    color="black",
                    linestyle="-.",
                    linewidth=1,
                    label="Enforced rate",
                ),
            ],
            loc="center right",
            x=0.49,
        )
        add_legend(
            fig,
            "Per-frame Latency Graph Legend",
            [
                Patch(color=colors["encode"], alpha=0.5, linewidth=0, label="Encode"),
                Patch(color=colors["decode"], alpha=0.5, linewidth=0, label="Decode"),
                Patch(
                    color=colors["queuing"],
                    alpha=0.5,
                    linewidth=0,
                    label="Queuing Delay",
                ),
                Patch(
                    color=colors["transport"], alpha=0.5, linewidth=0, label="Transport"
                ),
                Patch(
                    color=colors["jitter"],
                    alpha=0.5,
                    linewidth=0,
                    label="Jitter Buffer",
                ),
            ],
            loc="center left",
            x=0.51,
        )

        output.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output, bbox_inches="tight", pad_inches=0.15, dpi=300)
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description="Plot Figure 4 from one run folder")
    parser.add_argument("run", type=Path, help="run folder, e.g. artifacts/data/<run>")
    args = parser.parse_args()

    run = args.run.resolve()
    for log in ("mm-uplink.log", "receiver.log"):
        if not (run / log).is_file():
            sys.exit(f"No {log} in {run}")

    output = (
        Path(__file__).resolve().parent.parent
        / "artifacts"
        / "plots"
        / f"figure4_{run.name}.pdf"
    )
    plot([run, None, None, None], output)


if __name__ == "__main__":
    main()
