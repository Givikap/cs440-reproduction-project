"""Run one experiment and save its logs to artifacts/data/<run>/."""

import argparse
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

from scripts.util.args import add_common_arguments
from scripts.util.config import CCS, DATA, DEFAULTS, LIMITERS, RESOLUTIONS, ROOT
from scripts.util.media import prepare_media, video_id

# Shaper's per-flow queue and policer's per-flow bucket
SHAPER_QUEUE_BYTES = 100_000
POLICER_BUCKET_BYTES = 1_500_000

# Receiver's port, which tells the video from the cross traffic
CROSS_PORT = 5201
# Rate of a link that must not be the bottleneck
UNLIMITED_MBPS = 1000

# Receiver must close first, or AlphaRTC can hang
CLOSE_GAP = 10
# Extra wait for the sender before removing it
CLOSE_MARGIN = 20


def write_trace(path, mbps):
    # N Mbps is N 1500-byte packets every 12 ms
    path.write_text(
        "".join(f"{(i * 12 + mbps - 1) // mbps}\n" for i in range(1, mbps + 1))
    )


def write_configs(run_dir, resolution, fps, seconds, feedback_ms, congestion_control):
    # Sender quits CLOSE_GAP seconds after the receiver
    autoclose = {"receiver": seconds, "sender": seconds + CLOSE_GAP}
    size = {
        "width": RESOLUTIONS[resolution],
        "height": int(resolution[:-1]),
        "fps": fps,
    }

    for side in ("sender", "receiver"):
        config = json.loads((ROOT / "config" / f"{side}.json").read_text())
        config["serverless_connection"]["autoclose"] = autoclose[side]

        # How often the receiver feeds back its rate, in ms
        config["bwe_feedback_duration"] = feedback_ms

        if side == "sender":
            config["congestion_control"] = congestion_control

        config["video_source"]["video_file"].update(size)
        config["save_to_file"]["video"].update(size)

        (run_dir / f"{side}.json").write_text(json.dumps(config, indent=2))


def get_link_settings(limit, cc, limiter):
    shaper_mbps = limit or UNLIMITED_MBPS

    # Policer enforces the rate with buckets, so its trace is unlimited
    if limiter == "policer":
        queue_args = f"--uplink-queue=policer --uplink-queue-args=rate={limit * 1000},bytes={POLICER_BUCKET_BYTES}"

        # QLDL also gets the policer's rate and bucket level
        if cc == "qldl":
            return UNLIMITED_MBPS, f"{queue_args},cross_port={CROSS_PORT}", "qldl", 20

        return UNLIMITED_MBPS, queue_args, "gcc", 200

    # Shaper enforces the rate with the trace; DirectABC also gets its rate
    if cc == "directabc":
        queue_args = f"--uplink-queue=roundrobin --uplink-queue-args=bytes={SHAPER_QUEUE_BYTES},rate={shaper_mbps * 1000},cross_port={CROSS_PORT}"

        return shaper_mbps, queue_args, "directabc", 20

    # GCC: round-robin queue, or none on an unlimited link
    queue_args = (
        f"--uplink-queue=roundrobin --uplink-queue-args=bytes={SHAPER_QUEUE_BYTES}"
        if limit
        else ""
    )

    return shaper_mbps, queue_args, "gcc", 200


def compose(*args, env=None, **kwargs):
    return subprocess.run(
        ["docker", "compose", *args], cwd=ROOT / "docker", env=env, **kwargs
    )


def run(
    url,
    resolution=DEFAULTS["resolution"],
    fps=DEFAULTS["fps"],
    seconds=DEFAULTS["seconds"],
    limit=DEFAULTS["limit"],
    cross_on=DEFAULTS["cross_on"],
    cross_off=DEFAULTS["cross_off"],
    cc=DEFAULTS["cc"],
    limiter=DEFAULTS["limiter"],
    bk=DEFAULTS["bk"],
    prune_media=False,
):
    id = video_id(url)
    yuv, wav = prepare_media(url, id, resolution, fps, seconds)

    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    limit_tag = f"_{limit}mbps" if limit else ""
    bk_tag = f"_bk{round(bk * 100)}" if cc == "qldl" else ""

    name = f"{stamp}_{id}_{resolution}_{fps}fps_{seconds}s{limit_tag}{bk_tag}_{cc}_{limiter}"

    run_dir = DATA / name
    run_dir.mkdir(parents=True)

    params = dict(
        url=url,
        id=id,
        resolution=resolution,
        fps=fps,
        seconds=seconds,
        limit=limit,
        cross_on=cross_on,
        cross_off=cross_off,
        cc=cc,
        limiter=limiter,
        bk=bk,
    )

    (run_dir / "params.json").write_text(json.dumps(params, indent=2) + "\n")

    # Relative links work on the host and in the containers
    (run_dir / "video_in.yuv").symlink_to(Path("../../..", yuv.relative_to(ROOT)))
    (run_dir / "audio_in.wav").symlink_to(Path("../../..", wav.relative_to(ROOT)))

    uplink_mbps, queue_args, bwe_algo, feedback_ms = get_link_settings(
        limit, cc, limiter
    )

    write_trace(run_dir / "uplink.trace", uplink_mbps)
    write_trace(run_dir / "downlink.trace", UNLIMITED_MBPS)

    write_configs(
        run_dir,
        resolution,
        fps,
        seconds,
        feedback_ms,
        "gcc" if cc == "gcc" else "explicit",
    )

    # Mahimahi refuses root
    uid, gid = os.getuid(), os.getgid()
    if uid == 0:
        uid = gid = 1000
        os.chown(run_dir, uid, gid)

    env = os.environ | {
        "HOST_UID": str(uid),
        "HOST_GID": str(gid),
        "RUN": name,
        "QUEUE_ARGS": queue_args,
        "BWE_ALGO": bwe_algo,
        "QLDL_BK_FRACTION": str(bk),
        "CROSS_ON": str(cross_on),
        "CROSS_OFF": str(cross_off),
    }

    try:
        compose("up", "-d", env=env, check=True)
        # Wait for the receiver, then give the sender time to exit
        compose("wait", "receiver", env=env, check=True, stdout=subprocess.DEVNULL)

        for _ in range(CLOSE_GAP + CLOSE_MARGIN):
            ps = compose("ps", "-q", "sender", env=env, capture_output=True, text=True)

            if not ps.stdout.strip():
                break

            time.sleep(1)

    finally:
        # Clean up even after an error or Ctrl-C
        compose("down", "--remove-orphans", env=env, capture_output=True)

    if prune_media:
        for output in ("video_out.yuv", "audio_out.wav"):
            (run_dir / output).unlink(missing_ok=True)

    return run_dir


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    add_common_arguments(parser)
    parser.add_argument("--cc", choices=CCS, default=DEFAULTS["cc"])
    parser.add_argument("--limiter", choices=LIMITERS, default=DEFAULTS["limiter"])
    parser.add_argument("--bk", type=float, default=DEFAULTS["bk"])

    print(os.path.relpath(run(**vars(parser.parse_args()))))


if __name__ == "__main__":
    main()
