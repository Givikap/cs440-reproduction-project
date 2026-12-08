"""Compare runs of one video, one run, or all runs in a table of summary metrics, saved to artifacts/figure4_metrics_<name>.csv and .txt."""

import argparse
import os
from multiprocessing import Pool
from pathlib import Path

import pandas as pd

from analysis.util.logs import read_run
from scripts.util.config import COMBOS, DATA, ROOT, load_params
from scripts.util.media import video_id

# Figure 6's freeze: no new frame for 150 ms
FREEZE_MS = 150

SETTINGS = ["id", "resolution", "fps", "seconds", "limit", "cross_on", "cross_off"]


def column(params):
    letter = next(
        caption[:3]
        for caption, cc, limiter in COMBOS
        if (cc, limiter) == (params["cc"], params["limiter"])
    )
    return f"{letter} bk{params['bk']}" if params["cc"] == "qldl" else letter


def summarize(run):
    data = read_run(run)
    params, frames = data["params"], data["frames"]
    latency = frames.drop(columns="time").sum(axis=1)
    gaps = data["rendered_ms"].diff()

    return {
        **{key: params[key] for key in SETTINGS},
        "column": column(params),
        "video_mbps": data["video_mbps"].mean(),
        "drop_%": (1 - data["delivered"].sum() / data["arrived"].sum()) * 100,
        "frame_rate": data["fps"].mean(),
        "freezes_per_min": (gaps > FREEZE_MS).sum() / (params["seconds"] / 60),
        "latency_p50": latency.median(),
        "latency_p99": latency.quantile(0.99),
        "queuing_p50": frames["queuing"].median(),
        "queuing_p99": frames["queuing"].quantile(0.99),
        "run": run.name,
    }


def summarize_or_skip(run):
    try:
        return summarize(run)
    except Exception as err:
        print(f"Skipped {os.path.relpath(run)}: {err!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--video", metavar="URL")
    target.add_argument("--run", type=Path)
    target.add_argument("--all", action="store_true")
    parser.add_argument("--workers", type=int, default=8)

    args = parser.parse_args()

    if args.video:
        name = video_id(args.video)
        runs = [run for run in sorted(DATA.iterdir()) if load_params(run)["id"] == name]
    elif args.run:
        name, runs = args.run.name, [args.run]
    else:
        name, runs = "all", sorted(DATA.iterdir())

    with Pool(args.workers) as pool:
        rows = [row for row in pool.map(summarize_or_skip, runs) if row]

    table = pd.DataFrame(rows).sort_values(
        ["id", "limit", "cross_on", "cross_off", "column"]
    )

    csv_path = ROOT / "artifacts" / f"figure4_metrics_{name}.csv"
    table.to_csv(csv_path, index=False)

    # One block per setting, one line per Figure 4 column
    blocks = []
    for settings, group in table.groupby(SETTINGS, sort=False):
        header = ", ".join(f"{key} {value}" for key, value in zip(SETTINGS, settings))
        lines = group.drop(columns=SETTINGS + ["run"])
        blocks.append(header + "\n" + lines.to_string(index=False, float_format="%.1f"))
    text = "\n\n".join(blocks) + "\n"

    txt_path = csv_path.with_suffix(".txt")
    txt_path.write_text(text)

    print(text)
    print(f"Saved {os.path.relpath(csv_path)} and {os.path.relpath(txt_path)}")


if __name__ == "__main__":
    main()
