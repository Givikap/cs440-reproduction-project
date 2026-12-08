# Reproduction Project: Queueless and Dropless Rate Control (QLDL)
**CS 440: Advanced Networking**<br>
**Team:** Kaito Sekiya, Robert Hayek

## Overview
We reproduce results from [Queueless and Dropless Rate Control](https://doi.org/10.1145/3789240.3829202) (Tahir et al., SIGCOMM '26). QLDL enforces an ISP's rate limit with a token-bucket policer, which passes bursts without queuing, and sends feedback so the video sender slows down before packets are dropped.

Our setup streams WebRTC video (AlphaRTC) through an emulated 10 Mbps rate-limited link
(Mahimahi) with cross traffic (iperf3), all with Docker containers.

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
`docker/build.sh` is the only command you need: it loads AlphaRTC and Mahimahi as
prebuilt images from the latest releases of our forks,
[`Givikap/AlphaRTC`](https://github.com/Givikap/AlphaRTC) and
[`hayekr/mahimahi`](https://github.com/hayekr/mahimahi) (branch `qldl` in both), then
builds `qldl` image on top. Rerun it to pick up a new release.

Our AlphaRTC changes raise the video bitrate cap, add the per-frame logging Figure 4's
frame-rate and latency rows need, and restore WebRTC's own GCC. Our Mahimahi changes
add the per-flow round-robin shaper and the token bucket policer, and report the rates
DirectABC and QLDL feed back. To change either, commit to the fork's `qldl` branch and
publish a release: `make publish` in AlphaRTC, `docker/release.sh` in Mahimahi.

## Usage
```bash
uv run python -m scripts.run <youtube-url> [--resolution 144p|240p|360p|480p|720p|1080p|1440p|2160p] [--fps 24|25|30|48|50|60] [--seconds N] [--limit MBPS] [--cross-on S] [--cross-off S] [--cc gcc|directabc|qldl] [--limiter shaper|policer] [--bk FRACTION] [--prune-media]
```
Downloads the video into `media/` (once per video and resolution), converts the first N seconds
(default 300) to raw video at the given 16:9 resolution (default 720p) and frame rate (default 60 fps) and audio (also cached), streams it, and saves everything in a new folder in `artifacts/data/`, with the settings in `params.json`. `--limit` sets the rate to enforce, in whole Mbps (default 10); `--limit 0` makes the link effectively unlimited with an infinite queue. `--cross-on` and `--cross-off` set how long each cross traffic burst lasts and the pause between bursts, in seconds (default 5 and 30, as in the paper). `--prune-media` deletes the received video and audio afterwards.

If YouTube answers "Sign in to confirm you're not a bot", export your browser's YouTube
cookies into `cookies.txt` at the repo root (git ignores it), which the scripts then pass to
yt-dlp:
```bash
uv run yt-dlp --cookies-from-browser firefox --cookies cookies.txt --skip-download <youtube-url>
```
Use `chrome`, `safari`, etc. instead of `firefox` for those browsers.

`--limiter` picks how that rate is enforced and `--cc` picks the sender's congestion
control, which together give Figure 4's four columns:

| Column | `--cc` | `--limiter` |
|---|---|---|
| (a) GCC + Shaper | `gcc` | `shaper` |
| (b) Explicit Rate + Shaper | `directabc` | `shaper` |
| (c) GCC + Policer | `gcc` | `policer` |
| (d) QLDL | `qldl` | `policer` |

The shaper enforces the rate with the Mahimahi trace and buffers behind it in a 100 KB
per-flow round-robin queue. The policer runs the trace at ~1 Gbps instead and enforces the
rate with a 1.5 MB token bucket per flow, dropping what does not fit rather than queuing it.
`--cc` names the congestion control algorithm and goes into the run folder name with
`--limiter`. `gcc` runs WebRTC's own GCC on the sender. `directabc` is the explicit-rate
baseline of column (b): every 20 ms the shaper computes the video's rate with ABC's
control loop (paper Eq. 1) and writes it to `directabc.log`, and the receiver's estimator
sends each one back to the sender within ~20 ms. The paper's shaper tells the sender
directly; ours goes through the receiver's feedback, because that is the only rate
AlphaRTC's sender takes. With `--limit 0` the shaper runs at the 1 Gbps of an unlimited
link. `qldl` is column (d): the policer also reports its rate and bucket level to the
receiver's estimator, and `--bk` sets QLDL's bucket threshold as a share of the bucket
(default 0.4, the best in our sweep; the paper leaves it open).

Inside AlphaRTC the choice is only between its own GCC and taking a rate from the
receiver, which its config calls `explicit`; which algorithm computed that rate is
`BWE_ALGO`'s business. So `--cc directabc` sets `congestion_control: explicit` and
`BWE_ALGO=directabc`, and `--cc qldl` sets `explicit` and `BWE_ALGO=qldl`.

```bash
uv run python -m scripts.experiment <youtube-url> [--resolution ...] [--fps ...] [--seconds N] [--limit MBPS] [--cross-on S] [--cross-off S] [--bk FRACTION ...] [--prune-media]
```
Runs Figure 4's four configurations with the same settings and plots them. The first three
columns run once and QLDL runs once per `--bk`, since bk only affects QLDL, so `--bk 0.2 0.4`
gives two plots that share columns (a)–(c). Each plot goes into `artifacts/plots/`, named
after its QLDL run up to the bk, with the paper's fixed axes, so peaks past the top are cut off.

```bash
uv run python -m scripts.sweep config/sweep.json
```
Runs the experiment for every combination of `url`, `resolution`, `fps`, `seconds`,
`limit`, `cross_on` and `cross_off`, each with all the `bk` values. Every setting needs at least one value:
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
This runs 4 experiments of 5 runs each, about 2 hours at 300 s. Runs go one at a time, and a
failed experiment is reported and skipped. `prune_media` deletes each run's received video and
audio, about 25 GB per 300 s run at 720p60. To keep a long sweep going after logging out:
```bash
screen -dmS sweep -L -Logfile sweep.log uv run python -m scripts.sweep config/sweep.json
screen -r sweep  # attach, then Ctrl-A D to detach
```

## Testbed Architecture
`docker/` holds the Dockerfile, the compose file, and the build scripts. Creates sender and receiver containers connected via a private bridge network (`192.168.10.0/24`). Both use the `qldl` image, and only the sender runs inside Mahimahi. `mm-delay` is the Mahimahi fixed propagation delay, currently 10ms. `mm-link` is the emulated link: the uplink (sender to receiver) follows `--limit` and `--limiter`, the downlink is always effectively unlimited since it carries only feedback. `scripts/run.py` generates both traces (`uplink.trace`, `downlink.trace`) in the run folder. Cross traffic: the receiver runs an iperf3 server, and inside the same Mahimahi shell as the sender an iperf3 client sends 5 Mbps UDP in bursts of `--cross-on` seconds with `--cross-off` seconds between them, 5 s every 35 s by default (first burst after 15 s), logged to `iperf.log`. The receiver only receives video. `estimator/` picks the bandwidth estimator with `BWE_ALGO`, which `scripts/run.py` sets: `directabc` passes on the shaper's rate from `directabc.log` (column (b)), `gcc` runs `estimator/gcc.py` (everything else), and anything unknown returns the fixed `BWE_FIXED_BPS`.
Both containers mount the same host directories. `config/` contains the sender and receiver json config templates and the sweep settings. `media/<id>/` holds each downloaded video and its raw .yuv video and .wav audio. `artifacts/data/` has one folder per run with its configs (chosen resolution filled in), links to the input `video_in.yuv` and `audio_in.wav`, the AlphaRTC logs, the receiver's `video_out.yuv` and `audio_out.wav`, and the per packet logs from Mahimahi. `artifacts/plots/` has the figures. The containers run inside that folder, so the configs use relative paths. After the run is complete the docker containers auto-exit.

![Testbed architecture](static/testbed.png)

## Outputs
AlphaRTC sender and receiver logs, Mahimahi uplink and downlink packet logs, the received video, and a sample of the estimator's packet statistics. DirectABC runs also have `directabc.log`, one line per rate the shaper computed: `utc_ms target_bps dequeue_bps queue_bytes`.

Both AlphaRTC logs also carry one `FRAMETRACE` line per frame stage from our
fork: `captured`, `encoded`, `sending`, `first_packet_sent`,
`last_packet_sent` on the sender and `complete`, `decode_start`, `decode_end`,
`rendered` on the receiver. These are the source for Figure 4's frame-rate row
and its latency breakdown. Every line carries `utc_ms`, so the two sides and the
Mahimahi logs share one time base; `sending` carries both the encoder and wire
RTP timestamps, which is what lets a sender frame be matched to a receiver one.
