import numpy as np
import pandas as pd

from scripts.util.config import load_params

IPERF_PACKET_BYTES = 1432


# Mahimahi packet log as (time, arrival, kind, bytes, delay) rows, plus its start time
def read_mahimahi(path):
    start = None
    rows = []

    with path.open() as file:
        for line in file:
            if line.startswith("# init timestamp:"):
                start = int(line.split(":")[1])
                continue

            # Unused delivery opportunities, millions of them on the policer's fast link
            if " # " in line:
                continue

            fields = line.split()
            if len(fields) >= 3 and fields[1] in ("+", "-"):
                ms = int(fields[0])
                delay = int(fields[3]) if fields[1] == "-" else 0
                rows.append(
                    (ms / 1000, (ms - delay) / 1000, fields[1], int(fields[2]), delay)
                )

    columns = ["time", "arrival", "kind", "bytes", "delay"]

    return start, pd.DataFrame(rows, columns=columns)


# FRAMETRACE lines from one side's log, as {stage: {rtp_timestamp: fields}}
def read_frame_trace(path):
    stages = {}

    with path.open() as file:
        lines = [line for line in file if "FRAMETRACE " in line]

    for line in lines:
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


# Per-frame latency by component, keyed by render time in seconds
def frame_latency(sender_trace, receiver_trace, queuing_ms):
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


# Sum of values in each whole second of the run
def per_second(times, values, seconds):
    return values.groupby(times.astype(int)).sum().reindex(range(seconds), fill_value=0)


# Per-second series and per-frame latency of one run, timed from the link's start
def read_run(run):
    params = load_params(run)
    seconds = params["seconds"]

    start, link = read_mahimahi(run / "mm-uplink.log")
    is_cross = link["bytes"] == IPERF_PACKET_BYTES
    video, cross = link[~is_cross], link[is_cross]
    video_out, cross_out = video[video["kind"] == "-"], cross[cross["kind"] == "-"]

    sender_trace = read_frame_trace(run / "sender.log")
    receiver_trace = read_frame_trace(run / "receiver.log")

    rendered = pd.Series(
        [frame["utc_ms"] - start for frame in receiver_trace["rendered"].values()]
    ).sort_values()
    frames_per_second = rendered.floordiv(1000).astype(int).value_counts()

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
    frames["time"] -= start / 1000
    frames = frames[frames["time"] < seconds]

    return {
        "params": params,
        "cross_mbps": per_second(cross_out["time"], cross_out["bytes"], seconds)
        * 8
        / 1e6,
        "video_mbps": per_second(video_out["time"], video_out["bytes"], seconds)
        * 8
        / 1e6,
        "arrived": per_second(video["arrival"], video["kind"] == "+", seconds),
        "delivered": per_second(video["arrival"], video["kind"] == "-", seconds),
        "rendered_ms": rendered,
        "fps": frames_per_second.reindex(range(seconds), fill_value=0),
        "frames": frames,
    }
