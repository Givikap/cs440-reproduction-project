"""Run Figure 4's four configurations and plot them to artifacts/plots/."""

import argparse
import os

from analysis.figure4_plot import plot
from scripts.run import run
from scripts.util.args import add_common_arguments
from scripts.util.config import COMBOS, DEFAULTS, PLOTS


def experiment(
    url,
    resolution=DEFAULTS["resolution"],
    fps=DEFAULTS["fps"],
    seconds=DEFAULTS["seconds"],
    limit=DEFAULTS["limit"],
    cross_on=DEFAULTS["cross_on"],
    cross_off=DEFAULTS["cross_off"],
    bks=[DEFAULTS["bk"]],
    prune_media=False,
):
    settings = dict(
        resolution=resolution,
        fps=fps,
        seconds=seconds,
        limit=limit,
        cross_on=cross_on,
        cross_off=cross_off,
        prune_media=prune_media,
    )

    # bk only affects QLDL, so the other three Figure 4 columns run once
    runs = []
    for caption, cc, limiter in COMBOS[:3]:
        runs.append(run(url, cc=cc, limiter=limiter, **settings))

        print(f"{caption}:")
        print(f"    Data: {os.path.relpath(runs[-1])}", flush=True)

    # QLDL runs once per bk, each plotted with the three shared runs
    caption, cc, limiter = COMBOS[3]
    for bk in bks:
        qldl_run = run(url, cc=cc, limiter=limiter, bk=bk, **settings)
        plot_path = PLOTS / f"figure4_{qldl_run.name.removesuffix('_qldl_policer')}.pdf"

        plot(runs + [qldl_run], plot_path)

        print(f"{caption}, bk {bk}:", flush=True)
        print(f"    Data: {os.path.relpath(qldl_run)}", flush=True)
        print(f"    Plot: {os.path.relpath(plot_path)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    add_common_arguments(parser)
    parser.add_argument(
        "--bk", dest="bks", type=float, nargs="+", default=[DEFAULTS["bk"]]
    )

    experiment(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
