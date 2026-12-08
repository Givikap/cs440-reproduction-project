import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from scripts.util.config import COMBOS, load_params

IPERF_PACKET_BYTES = 1432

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
# Bottom to top of the latency stack
LATENCY_STACK = [
    ("encode", "Encode"),
    ("transport", "Transport"),
    ("queuing", "Queuing Delay"),
    ("jitter", "Jitter Buffer"),
    ("decode", "Decode"),
]
# The paper's legend order, filled column by column
LATENCY_LEGEND = [
    ("encode", "Encode"),
    ("decode", "Decode"),
    ("queuing", "Queuing Delay"),
    ("transport", "Transport"),
    ("jitter", "Jitter Buffer"),
]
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


def read_mahimahi(path):
    start = None
    rows = []
    for line in path.read_text().splitlines():
        if line.startswith("# init timestamp:"):
            start = int(line.split(":")[1])
            continue
        fields = line.split()
        if len(fields) >= 3 and fields[1] in ("+", "-", "#"):
            ms = int(fields[0])
            delay = int(fields[3]) if fields[1] == "-" else 0
            rows.append(
                (ms / 1000, (ms - delay) / 1000, fields[1], int(fields[2]), delay)
            )
    columns = ["time", "arrival", "kind", "bytes", "delay"]
    return start, pd.DataFrame(rows, columns=columns)


def read_frame_trace(path):
    """FRAMETRACE lines from one side's log, as {stage: {rtp_timestamp: fields}}."""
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
    """Per-frame latency by component, keyed by render time in seconds."""
    rows = []
    for wire_ts, frame in sender_trace["sending"].items():
        encoder_ts = frame["encoder_rtp_timestamp"]
        try:
            first_sent = sender_trace["first_packet_sent"][wire_ts]["utc_ms"]
            capture = sender_trace["captured"][encoder_ts]["utc_ms"]
            encode = sender_trace["encoded"][encoder_ts]["utc_ms"]
            complete, start, end, render = (
                receiver_trace[stage][wire_ts]["utc_ms"]
                for stage in ("complete", "decode_start", "decode_end", "rendered")
            )
        except KeyError:
            # Frames dropped or cut off by the end of the run
            continue

        queuing = queuing_ms(first_sent, complete)
        rows.append(
            {
                "time": render / 1000,
                "encode": max(0, encode - capture),
                # Wire time less the queuing Mahimahi already accounts for
                "transport": max(0, complete - encode - queuing),
                "queuing": queuing,
                "jitter": max(0, start - complete),
                "decode": max(0, end - start),
            }
        )
    return pd.DataFrame(rows).sort_values("time")


def per_second(times, values, seconds):
    return values.groupby(times.astype(int)).sum().reindex(range(seconds), fill_value=0)


def draw_column(axes, run):
    throughput, fps, drops, latency = axes
    params = load_params(run)
    seconds = params["seconds"]

    start, link = read_mahimahi(run / "mm-uplink.log")
    packets = link[link["kind"] != "#"]
    is_cross = packets["bytes"] == IPERF_PACKET_BYTES
    video, cross = packets[~is_cross], packets[is_cross]

    # Stacked, so the top of the band is what the link actually carried
    video_out, cross_out = video[video["kind"] == "-"], cross[cross["kind"] == "-"]
    throughput.stackplot(
        range(seconds),
        per_second(cross_out["time"], cross_out["bytes"], seconds) * 8 / 1e6,
        per_second(video_out["time"], video_out["bytes"], seconds) * 8 / 1e6,
        colors=[COLORS["cross"], COLORS["video"]],
        alpha=0.5,
        linewidth=0,
    )
    throughput.axhline(params["limit"], color="black", linestyle="-.", linewidth=1)

    arrived = per_second(video["arrival"], video["kind"] == "+", seconds)
    delivered = per_second(video["arrival"], video["kind"] == "-", seconds)
    drop_percent = ((arrived - delivered) / arrived * 100).fillna(0)
    drops.plot(drop_percent.index, drop_percent, color=COLORS["drops"])

    sender_trace = read_frame_trace(run / "sender.log")
    receiver_trace = read_frame_trace(run / "receiver.log")

    rendered = pd.Series(
        [frame["utc_ms"] - start for frame in receiver_trace["rendered"].values()]
    )
    frames_per_second = rendered.floordiv(1000).astype(int).value_counts()
    frames_per_second = frames_per_second.reindex(range(seconds), fill_value=0)
    fps.plot(frames_per_second.index, frames_per_second, color=COLORS["fps"])

    # No sequence numbers in the log, so match packets to a frame by send window
    departed = video_out.sort_values("arrival")
    arrivals = departed["arrival"].to_numpy() * 1000 + start
    totals = np.concatenate([[0.0], np.cumsum(departed["delay"].to_numpy())])

    def queuing_ms(sent_utc_ms, complete_utc_ms):
        low = np.searchsorted(arrivals, sent_utc_ms, "left")
        high = np.searchsorted(arrivals, complete_utc_ms, "right")
        if high <= low:
            return 0.0
        return float((totals[high] - totals[low]) / (high - low))

    frames = frame_latency(sender_trace, receiver_trace, queuing_ms)
    frames = frames[frames["time"] - start / 1000 < seconds]
    latency.stackplot(
        frames["time"] - start / 1000,
        *[frames[name] for name, _ in LATENCY_STACK],
        colors=[COLORS[name] for name, _ in LATENCY_STACK],
        alpha=0.5,
        linewidth=0,
    )

    # Fixed axes like the paper's, so peaks past the top are cut off
    limits = [params["limit"], 50, 100, 250]
    tops = [1.5 * params["limit"], 70, 110, 450]
    for ax, limit, top in zip(axes, limits, tops):
        ax.set_ylim(0, top)
        ax.set_yticks([0, limit])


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
                Patch(color=COLORS[name], alpha=0.5, lw=0, label=label)
                for name, label in LATENCY_LEGEND
            ],
            loc="center left",
            x=0.52,
        )

        plot_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(plot_path, bbox_inches="tight", pad_inches=0.05, dpi=300)
        plt.close(fig)
