import json
import sys
from pathlib import Path


def main():
    run = sys.argv[1]
    width, height, fps, seconds, close_gap = map(int, sys.argv[2:7])
    congestion_control = sys.argv[7]

    root = Path(__file__).resolve().parent.parent

    autoclose = {
        "receiver": seconds,
        "sender": seconds + close_gap,
    }

    for side in ("sender", "receiver"):
        config = json.loads((root / "config" / f"{side}.json").read_text())

        config["serverless_connection"]["autoclose"] = autoclose[side]
        if side == "sender":
            config["congestion_control"] = congestion_control

        for video in (
            config["video_source"]["video_file"],
            config["save_to_file"]["video"],
        ):
            video.update(width=width, height=height, fps=fps)

        (root / "artifacts" / "data" / run / f"{side}.json").write_text(
            json.dumps(config, indent=2)
        )


if __name__ == "__main__":
    main()
