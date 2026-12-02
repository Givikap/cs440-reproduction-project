import argparse
import json
import math
import re
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

# Bottom to top of the latency stack, which is also the order of its legend
LATENCY_COMPONENTS = [
    ("encode", "Encode"),
    ("transport", "Transport"),
    ("queuing", "Queuing Delay"),
    ("jitter", "Jitter Buffer"),
    ("decode", "Decode"),
]


def read_mahimahi(path):
    start = None
    queue = ""
    rows = []
    for line in path.read_text().splitlines():
        if line.startswith("# init timestamp:"):
            start = int(line.split(":")[1])
            continue
        if line.startswith("# queue:"):
            queue = line.partition(":")[2].strip()
            continue
        fields = line.split()
        if len(fields) >= 3 and fields[1] in ("+", "-", "#"):
            ms = int(fields[0])
            delay = int(fields[3]) if fields[1] == "-" else 0
            rows.append(
                (ms / 1000, (ms - delay) / 1000, fields[1], int(fields[2]), delay)
            )
    columns = ["time", "arrival", "kind", "bytes", "delay"]
    return start, queue, pd.DataFrame(rows, columns=columns)


def read_last_video_arrival(path):
    last = 0
    for line in path.read_text().splitlines():
        if "packetInfo" in line:
            packet = json.loads(line.partition("): ")[2])["packetInfo"]
            last = max(last, packet["arrivalTimeMs"])
    return last


def read_frame_trace(path):
    """FRAMETRACE lines from one side's log, as {stage: {rtp_timestamp: fields}}.

    Every line carries utc_ms, so both logs and Mahimahi's share a time base.
    """
    stages = {}
    for line in path.read_text().splitlines():
        _, found, rest = line.partition("FRAMETRACE ")
        if not found:
            continue
        fields = {}
        stage = None
        for token in rest.split():
            key, _, value = token.partition("=")
            if key == "stage":
                stage = value
            elif value.lstrip("-").isdigit():
                fields[key] = int(value)
        if stage is None or "rtp_timestamp" not in fields:
            continue
        stages.setdefault(stage, {})[fields["rtp_timestamp"]] = fields
    return stages


def frame_latency(sender_trace, receiver_trace, queuing_ms):
    """Per-frame latency, one column per component Figure 4 stacks.

    Keyed by render time in seconds. queuing_ms() supplies the in-network
    queuing, which is part of the wire time and so comes out of transport.
    """
    sending = sender_trace.get("sending", {})
    sent = sender_trace.get("first_packet_sent", {})
    captured = sender_trace.get("captured", {})
    encoded = sender_trace.get("encoded", {})

    rows = []
    for wire_ts, frame in sending.items():
        encoder_ts = frame.get("encoder_rtp_timestamp")
        first_sent = sent.get(wire_ts)
        stages = [
            captured.get(encoder_ts),
            encoded.get(encoder_ts),
            receiver_trace.get("complete", {}).get(wire_ts),
            receiver_trace.get("decode_start", {}).get(wire_ts),
            receiver_trace.get("decode_end", {}).get(wire_ts),
            receiver_trace.get("rendered", {}).get(wire_ts),
        ]
        if encoder_ts is None or first_sent is None:
            continue
        if any(stage is None for stage in stages):
            continue
        capture, encode, complete, start, end, render = (s["utc_ms"] for s in stages)

        queuing = queuing_ms(first_sent["utc_ms"], complete)
        # Wire time less the queuing Mahimahi already accounts for
        transport = max(0.0, (complete - encode) - queuing)

        rows.append(
            {
                "time": render / 1000,
                "encode": max(0, encode - capture),
                "transport": transport,
                "queuing": queuing,
                "jitter": max(0, start - complete),
                "decode": max(0, end - start),
            }
        )

    columns = ["time", "encode", "transport", "queuing", "jitter", "decode"]
    return pd.DataFrame(rows, columns=columns).sort_values("time")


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
        return 0, [None] * 4, [None] * 4

    iperf_packet_bytes = 1432

    start, queue, link = read_mahimahi(run / "mm-uplink.log")

    # The axes are the experiment's settings, not whatever the data happened to
    # reach, so columns stay comparable
    clip = re.search(r"_(\d+)fps_(\d+)s", run.name)
    if clip:
        source_fps, seconds = int(clip.group(1)), int(clip.group(2))
    else:
        source_fps = None
        seconds = math.ceil(
            (read_last_video_arrival(run / "receiver.log") - start) / 1000
        )

    opportunities = link[link["kind"] == "#"]
    packets = link[link["kind"] != "#"]
    is_cross = packets["bytes"] == iperf_packet_bytes
    video, cross = packets[~is_cross], packets[is_cross]

    video_mbps = mbps(video[video["kind"] == "-"], seconds)
    cross_mbps = mbps(cross[cross["kind"] == "-"], seconds)
    # Stacked, so the top of the band is what the link actually carried
    # Stacked bottom-up in legend order, so the thin cross flow sits underneath
    # the video flow rather than as a sliver on top of it
    throughput.stackplot(
        video_mbps.index,
        cross_mbps,
        video_mbps,
        colors=[colors["cross"], colors["video"]],
        alpha=0.5,
        linewidth=0,
    )
    total_mbps = video_mbps + cross_mbps

    # The policer enforces its rate with the buckets, not the trace, so the
    # delivery opportunities would put this line at the link's ~1000 Mbps
    policed = re.search(r"token-bucket-policer.*?rate=(\d+)kbps", queue)
    if policed:
        enforced_mbps = int(policed.group(1)) / 1000
    elif "infinite" not in queue:
        duration = opportunities["time"].max() - opportunities["time"].min()
        enforced_mbps = opportunities["bytes"].sum() * 8 / 1e6 / duration
    else:
        enforced_mbps = None

    if enforced_mbps is not None:
        throughput.axhline(enforced_mbps, color="black", linestyle="-.", linewidth=1)

    arrived = per_second(video["arrival"], (video["kind"] == "+").astype(int), seconds)
    delivered = per_second(
        video["arrival"], (video["kind"] == "-").astype(int), seconds
    )
    drop_percent = ((arrived - delivered) / arrived * 100).fillna(0)
    drops.plot(drop_percent.index, drop_percent, color="red")

    departed = video[(video["kind"] == "-") & (video["time"] < seconds)]

    sender_trace = read_frame_trace(run / "sender.log")
    receiver_trace = read_frame_trace(run / "receiver.log")

    rendered_frames = receiver_trace.get("rendered", {}).values()
    if not any("utc_ms" in frame for frame in rendered_frames):
        # Predates the rebuild: fall back to what Mahimahi gives on its own
        no_data(fps)
        latency.fill_between(
            departed["time"],
            departed["delay"],
            color=colors["queuing"],
            alpha=0.5,
            linewidth=0,
        )
        return (
            seconds,
            [total_mbps.max(), None, drop_percent.max(), departed["delay"].max()],
            [enforced_mbps, None, 100, None],
        )

    rendered = pd.Series(
        [
            frame["utc_ms"] / 1000 - start / 1000
            for frame in receiver_trace["rendered"].values()
        ]
    )
    fps_per_second = (
        rendered.astype(int)
        .value_counts()
        .reindex(range(seconds), fill_value=0)
        .sort_index()
    )
    fps.plot(fps_per_second.index, fps_per_second, color=colors["fps"])

    # No sequence numbers in the log, so match packets to a frame by send window
    in_order = departed.sort_values("arrival")
    arrivals = in_order["arrival"].to_numpy() * 1000 + start
    totals = np.concatenate([[0.0], np.cumsum(in_order["delay"].to_numpy())])

    def queuing_ms(sent_utc_ms, complete_utc_ms):
        low = np.searchsorted(arrivals, sent_utc_ms, "left")
        high = np.searchsorted(arrivals, complete_utc_ms, "right")
        if high <= low:
            return 0.0
        return float((totals[high] - totals[low]) / (high - low))

    frames = frame_latency(sender_trace, receiver_trace, queuing_ms)
    frames = frames[frames["time"] - start / 1000 < seconds]

    components = [name for name, _ in LATENCY_COMPONENTS]
    latency.stackplot(
        frames["time"] - start / 1000,
        *[frames[component] for component in components],
        colors=[colors[component] for component in components],
        alpha=0.5,
        linewidth=0,
    )

    total = frames[components].sum(axis=1)
    return (
        seconds,
        [total_mbps.max(), fps_per_second.max(), drop_percent.max(), total.max()],
        [enforced_mbps, source_fps, 100, None],
    )


def add_legend(fig, title, handles, loc, x, ncol=3):
    legend = fig.legend(
        handles=handles,
        ncol=ncol,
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
        "fps": "green",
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
        limits = []
        for col, (caption, run) in enumerate(zip(captions, runs)):
            axes = grid[:, col]
            run_seconds, run_maxima, run_limits = draw_column(axes, run, colors)
            seconds = max(seconds, run_seconds)
            maxima.append(run_maxima)
            limits.append(run_limits)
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
            reached = [m[row] for m in maxima if m[row] is not None]
            setting = [l[row] for l in limits if l[row] is not None]
            if not reached:
                for ax in grid[row]:
                    ax.set_yticks([])
                continue
            # The ceiling clears the data and the setting, so nothing is cut off
            # and the enforced-rate line stays inside the axes. The tick is the
            # setting where there is one, which is the number worth reading.
            top = max(max(reached), max(setting, default=0)) * 1.08
            tick = max(setting) if setting else max(math.ceil(max(reached)), 1)
            for ax in grid[row]:
                ax.set_ylim(0, top)
                ax.set_yticks([0, tick])
                ax.set_yticklabels(["0", f"{round(tick)}"])

        grid[0, 0].set_xlim(0, seconds)
        grid[0, 0].set_xticks(np.linspace(0, seconds, 7))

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
                Patch(color=colors[name], alpha=0.5, linewidth=0, label=label)
                for name, label in LATENCY_COMPONENTS
            ],
            loc="center left",
            x=0.51,
            ncol=len(LATENCY_COMPONENTS),
        )

        output.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output, bbox_inches="tight", pad_inches=0.15, dpi=300)
        plt.close(fig)


# run.sh ends each run folder with _<cc>_<limiter>, which is its column
COLUMNS = {
    ("gcc", "shaper"): 0,
    ("explicit", "shaper"): 1,
    ("gcc", "policer"): 2,
    ("explicit", "policer"): 3,
}


def column_of(run):
    cc, _, limiter = run.name.rpartition("_")
    key = (cc.rpartition("_")[2], limiter)
    if key not in COLUMNS:
        sys.exit(f"{run.name} does not end with a known _<cc>_<limiter>")
    return COLUMNS[key]


def main():
    parser = argparse.ArgumentParser(
        description="Plot Figure 4, one run per column, each placed by its name"
    )
    parser.add_argument("runs", type=Path, nargs="+", help="run folders")
    parser.add_argument(
        "-o", "--output", type=Path, help="defaults to artifacts/plots/"
    )
    args = parser.parse_args()

    runs = [None] * 4
    for run in args.runs:
        run = run.resolve()
        for log in ("mm-uplink.log", "receiver.log"):
            if not (run / log).is_file():
                sys.exit(f"No {log} in {run}")
        column = column_of(run)
        if runs[column] is not None:
            sys.exit(f"{run.name} and {runs[column].name} are both column {column + 1}")
        runs[column] = run

    output = args.output
    if output is None:
        # Name after the first run, less the part that only names its column
        stem = args.runs[0].resolve().name.rpartition("_")[0].rpartition("_")[0]
        output = (
            Path(__file__).resolve().parent.parent
            / "artifacts"
            / "plots"
            / f"figure4_{stem}.pdf"
        )
    plot(runs, output)
    print(output)


if __name__ == "__main__":
    main()
