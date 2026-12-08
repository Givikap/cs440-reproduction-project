# Reproduction Project: Queueless and Dropless Rate Control (QLDL)
**CS 440: Advanced Networking**<br>
**Team:** Kaito Sekiya, Robert Hayek

## Overview
We reproduce results from [Queueless and Dropless Rate Control](https://doi.org/10.1145/3789240.3829202) (Tahir et al., SIGCOMM '26). QLDL enforces an ISP's rate limit with a token-bucket policer, which passes bursts without queuing, and sends feedback so the video sender slows down before packets are dropped.

Our setup streams WebRTC video (AlphaRTC) through an emulated 10 Mbps rate-limited link (Mahimahi) with cross traffic (iperf3), all with Docker containers.

## Goals
- Reproduce **Figure 4**: throughput, frame rate, drop rate, and per-frame latency over time for up to four pairings of congestion control (GCC, explicit rate) and rate limiter (shaper, policer)
- Test the claim that only QLDL avoids both queuing delay and drops
- Compare QLDL against at least one baseline, matching trends rather than exact numbers
- If time permits, reproduce **Figure 6**: 2x higher bitrate, 2–3x lower frame delay, and 20x fewer freezes

## Requirements
- Docker: Docker Engine (recommended), or Docker Desktop (AlphaRTC is amd64-only, so it will run in emulation)
- [uv](https://docs.astral.sh/uv/)

## Setup
```bash
git clone git@github.com:Givikap/cs440-reproduction-project.git reproduction-project
cd reproduction-project

uv sync
uv run pre-commit install

docker/build.sh
```
`docker/build.sh` is the only command you need: it loads the `qldl` image from this repo's latest release. Rerun it to pick up a new release. `docker/build.sh --dev` builds `qldl` instead, on top of the AlphaRTC and Mahimahi images from the latest releases of our forks, [`Givikap/AlphaRTC`](https://github.com/Givikap/AlphaRTC) and [`hayekr/mahimahi`](https://github.com/hayekr/mahimahi) (branch `qldl` in both), so use it to test changes to `docker/` or `estimator/`. `docker/release.sh image` builds it that way and publishes it as a new release of the current commit, which must be pushed first.

Our AlphaRTC changes raise the video bitrate cap, add the per-frame logging Figure 4's frame-rate and latency rows need, and restore WebRTC's own GCC. Our Mahimahi changes add the per-flow round-robin shaper and the token bucket policer, and report the rates DirectABC and QLDL feed back. To change either, commit to the fork's `qldl` branch and publish a release: `make publish` in AlphaRTC, `docker/release.sh` in Mahimahi.

## Usage
```bash
uv run python -m scripts.run <youtube-url> [--resolution 144p|240p|360p|480p|720p|1080p|1440p|2160p] [--fps 24|25|30|48|50|60] [--seconds N] [--limit MBPS] [--cross-on S] [--cross-off S] [--cc gcc|directabc|qldl] [--limiter shaper|policer] [--bk FRACTION] [--prune-media]
```
Downloads the video into `media/` and converts the first N seconds (default 300) to raw 16:9 video (default 720p, 60 fps) and audio, all cached. Then streams it and saves everything to a new folder in `artifacts/data/`, with the settings in `params.json`. `--limit` is the enforced rate in whole Mbps (default 10; `0` means unlimited with an infinite queue). `--cross-on` and `--cross-off` are the cross traffic burst length and pause in seconds (default 5 and 30, as in the paper). `--prune-media` deletes the received video and audio afterwards.

`--cc` and `--limiter` together give Figure 4's four columns:

| Column | `--cc` | `--limiter` |
|---|---|---|
| (a) GCC + Shaper | `gcc` | `shaper` |
| (b) Explicit Rate + Shaper | `directabc` | `shaper` |
| (c) GCC + Policer | `gcc` | `policer` |
| (d) QLDL | `qldl` | `policer` |

The shaper enforces the rate with the Mahimahi trace and a 100 KB per-flow round-robin queue. The policer runs the trace at ~1 Gbps and enforces the rate with a 1.5 MB token bucket per flow, dropping what does not fit. `gcc` runs WebRTC's own GCC on the sender. `directabc` is column (b): every 20 ms the shaper computes the video's rate with ABC's control loop (paper Eq. 1) and logs it to `directabc.log`, and the receiver feeds it back to the sender (the paper's shaper tells the sender directly, but AlphaRTC's sender only takes rates from the receiver). `qldl` is column (d): the policer also reports its rate and bucket level, and `--bk` sets QLDL's bucket threshold as a share of the bucket (default 0.4, the best in our sweep; the paper leaves it open).

In AlphaRTC's config both `directabc` and `qldl` are `congestion_control: explicit`; `BWE_ALGO` picks the algorithm that computes the rate.

```bash
uv run python -m scripts.experiment <youtube-url> [--resolution ...] [--fps ...] [--seconds N] [--limit MBPS] [--cross-on S] [--cross-off S] [--bk FRACTION ...] [--prune-media]
```
Runs Figure 4's four configurations with the same settings and plots them. Columns (a)–(c) run once and QLDL once per `--bk`, so `--bk 0.2 0.4` gives two plots. Plots go to `artifacts/plots/`, named after the QLDL run up to the bk, with the paper's fixed axes (peaks past the top are cut off).

```bash
uv run python -m scripts.sweep config/sweep.json
```
Runs the experiment for every combination of the settings, each with all `bk` values. Every key is required:
```json
{
  "url": ["https://www.youtube.com/watch?v=VVLiyHMGhq4"],
  "resolution": ["360p", "720p"],
  "fps": [60],
  "seconds": [300],
  "limit": [5, 10],
  "cross_on": [5],
  "cross_off": [30],
  "bk": [0.2, 0.4],
  "prune_media": true
}
```
This runs 4 experiments of 5 runs each, about 2 hours. A failed experiment is reported and skipped. `prune_media` deletes each run's received video and audio (about 25 GB per 300 s run at 720p60). To keep it running after logging out:
```bash
screen -dmS sweep -L -Logfile sweep.log uv run python -m scripts.sweep config/sweep.json
screen -r sweep  # attach, then Ctrl-A D to detach
```

```bash
uv run python -m analysis.figure4_metrics (--video <youtube-url> | --run <run-folder> | --all) [--workers N]
```
Summarizes runs in a table, one block per setting with one line per Figure 4 column: video throughput, drop rate, frame rate, freezes per minute (no new frame for 150 ms, as in Figure 6), and median and 99th percentile per-frame latency and queuing delay. Prints it and saves it to `artifacts/figure4_metrics_<name>.csv` and `.txt`, named after the video id, the run, or `all`. `--workers` sets how many runs are read in parallel (default 8, up to ~0.5 GB each).

`docker/release.sh data` publishes `artifacts/data` without the received media as a `data.tar.gz` release, which never becomes the latest release `docker/build.sh` loads. Unpack it with `tar -xzf data.tar.gz -C artifacts`.

## Testbed Architecture
`docker/` holds the Dockerfile, the compose file and the build scripts. The sender and receiver containers share the `qldl` image and a private bridge network (`192.168.10.0/24`). Only the sender runs inside Mahimahi, behind `mm-delay` (10 ms) and `mm-link`, whose uplink follows `--limit` and `--limiter` and whose downlink, carrying only feedback, is unlimited. `scripts/run.py` writes both traces into the run folder.

Cross traffic: an iperf3 client in the sender's Mahimahi shell sends 5 Mbps UDP to an iperf3 server on the receiver, in `--cross-on` s bursts every `--cross-off` s (the first after 15 s), logged to `iperf.log`.

`estimator/` is the receiver's bandwidth estimator, picked by `BWE_ALGO`: `gcc` runs `estimator/gcc.py`, `directabc` and `qldl` pass on the rates the shaper and policer report, and anything else returns the fixed `BWE_FIXED_BPS`.

Both containers mount `config/` (sender and receiver config templates, sweep settings), `media/<id>/` (each video with its .yuv and .wav) and `artifacts/`: `data/` has one folder per run, which the containers run in, `plots/` has the figures, with the metrics tables in `artifacts/` itself. The containers exit when the run is done.

![Testbed architecture](static/testbed.png)

## Outputs
AlphaRTC sender and receiver logs, Mahimahi uplink and downlink packet logs, the received video, and a sample of the estimator's packet statistics. DirectABC runs also have `directabc.log`, one line per rate the shaper computed: `utc_ms target_bps dequeue_bps queue_bytes`.

Both AlphaRTC logs also carry one `FRAMETRACE` line per frame stage from our fork: `captured`, `encoded`, `sending`, `first_packet_sent`, `last_packet_sent` on the sender and `complete`, `decode_start`, `decode_end`, `rendered` on the receiver, the source of Figure 4's frame-rate and latency rows. Every line carries `utc_ms`, so both sides and the Mahimahi logs share one time base, and `sending` carries both RTP timestamps (encoder and wire) to match sender frames to receiver ones.

## Troubleshooting
### YouTube asks to confirm you're not a bot
If yt-dlp fails with `Sign in to confirm you're not a bot`, save your browser's YouTube cookies to `cookies.txt` at the repo root (git ignores it), which the scripts pass to yt-dlp. Run this where your browser is signed in to YouTube, then copy `cookies.txt` to the server:
```bash
uv run python -m scripts.cookies [--browser safari|firefox|chrome|...]
```
Getting cookies can be funny on Apple devices:
- Safari: give Terminal or VS Code Full Disk Access (System Settings > Privacy & Security), then fully quit and reopen it.
- Chrome and other Chromium browsers ask for the Keychain password to decrypt cookies.
- YouTube rotates the cookies of an open session, so if yt-dlp says they are no longer valid, export them again and stay off YouTube in that browser until the download is done.

If cookies keep failing, download the video there instead (needs ffmpeg, e.g. `brew install ffmpeg`) and copy it to `media/<id>/<resolution>.mkv` on the server, e.g. `media/VVLiyHMGhq4/720p.mkv`:
```bash
uvx yt-dlp -f "bv*[height<=720]+ba" --merge-output-format mkv -o 720p.mkv <youtube-url>
```
