"""Run Figure 4 for every combination of the settings in a JSON file."""

import argparse
import itertools
import json
import traceback
from datetime import datetime
from pathlib import Path

from scripts.experiment import experiment

SETTINGS = ["url", "resolution", "fps", "seconds", "limit", "cross_on", "cross_off"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)

    config = json.loads(parser.parse_args().config.read_text())

    combinations = list(itertools.product(*[config[key] for key in SETTINGS]))

    for index, values in enumerate(combinations, 1):
        settings = dict(zip(SETTINGS, values))
        stamp = datetime.now().strftime("%H:%M:%S")

        print(f"\n[{stamp}] {index}/{len(combinations)} {settings}", flush=True)

        try:
            experiment(**settings, bks=config["bk"], prune_media=config["prune_media"])
        except Exception:
            traceback.print_exc()


if __name__ == "__main__":
    main()
