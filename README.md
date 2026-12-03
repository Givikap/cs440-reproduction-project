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
`docker/build.sh` is the only command you need: it builds Mahimahi and AlphaRTC
from source with our patches, then builds `qldl-alphartc` on top. Both are built
from pinned upstream commits plus the patches in `docker/mahimahi/patches/` and
`docker/alphartc/patches/`, so nothing depends on a fork being cloned by hand.
Mahimahi takes about 30 s.

The AlphaRTC build is the expensive part -- a ~25 GB git-ignored checkout in `alphartc/`
and about 15 minutes on a 24-core machine, nearly all of it `gclient sync`
pulling the WebRTC source. It is kept out of the image on purpose: the checkout
is reused, so changing a patch recompiles only what changed and takes under a
minute, where a Dockerfile would start from scratch every time. See
[docker/alphartc/README.md](docker/alphartc/README.md).

Our patches raise the video bitrate cap, add the per-frame logging Figure 4's
frame-rate and latency rows need, and restore WebRTC's own GCC. The stock
release has none of these and fails quietly against it -- the video simply never
exceeds 2.5 Mbps -- so `docker/build.sh` checks that `alphartc:latest` really is
our build and rebuilds it if not. `--rebuild-alphartc` forces that.

## Usage
```bash
docker/run.sh <youtube-url> [--resolution 144p|240p|360p|480p|720p|1080p|1440p|2160p] [--fps 24|25|30|48|50|60] [--seconds N] [--limit MBPS] [--cc gcc|directabc] [--limiter shaper|policer]
```
Downloads the video into `media/` (once per video and resolution), converts the first N seconds
(default 10) to raw video at the given 16:9 resolution (default 720p) and frame rate (default 60 fps) and audio (also cached), streams it, and saves everything in a new folder in `artifacts/data/`. `--limit` sets the rate to enforce, in whole Mbps; without it the link is effectively unlimited with an infinite queue.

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
AlphaRTC's sender takes. Without `--limit` the shaper runs at the 1 Gbps of an unlimited
link.

Inside AlphaRTC the choice is only between its own GCC and taking a rate from the
receiver, which its config calls `explicit`; which algorithm computed that rate is
`BWE_ALGO`'s business. So `--cc directabc` sets `congestion_control: explicit` and
`BWE_ALGO=directabc`, and `qldl` will reuse the same mechanism.

Column (d) is not finished: `qldl` is not a `--cc` value yet.

```bash
uv run python analysis/figure4.py artifacts/data/<run> [<run> ...]
```
Plots Figure 4 into `artifacts/plots/`, marking missing data "No data". Each run goes
into the column its folder name says (`_<cc>_<limiter>`), so the order of the arguments
does not matter and a run cannot land in the wrong column. `-o` overrides the output path.

## Docker Architecture
`docker/` holds the Dockerfile, the compose file, and the scripts. Creates sender and receiver containers connected via a private bridge network (`192.168.10.0/24`). The receiver uses the alphartc image and the sender uses alphartc with embedded mahimahi. `mm-delay` is the Mahimahi fixed propagation delay, currently 10ms. `mm-link` is the emulated link: the uplink (sender to receiver) follows `--limit` and `--limiter`, the downlink is always effectively unlimited since it carries only feedback. `run.sh` generates both traces (`uplink.trace`, `downlink.trace`) in the run folder. Cross traffic: the receiver runs an iperf3 server, and inside the same Mahimahi shell as the sender an iperf3 client sends 5 Mbps UDP for 5 s every 35 s (first burst after 15 s), logged to `iperf.log`. The receiver only receives video. `estimator/` picks the bandwidth estimator with `BWE_ALGO`, which `run.sh` sets: `directabc` passes on the shaper's rate from `directabc.log` (column (b)), `gcc` runs `estimator/gcc.py` (everything else), and anything unknown returns the fixed `BWE_FIXED_BPS`.
Both containers mount the same host directories. `config/` contains the sender and receiver json config templates. `media/<id>/` holds each downloaded video and its raw .yuv video and .wav audio. `artifacts/data/` has one folder per run with its configs (chosen resolution filled in), links to the input `video_in.yuv` and `audio_in.wav`, the AlphaRTC logs, the receiver's `video_out.yuv` and `audio_out.wav`, and the per packet logs from Mahimahi. `artifacts/plots/` has the figures. The containers run inside that folder, so the configs use relative paths. After the run is complete the docker containers auto-exit.
```
Sender container                                    Receiver container
┌──────────────────────────────────────┐            ┌─────────────────────┐
│ mm-delay 10 -> mm-link (trace)       │            │                     │
│  |-> AlphaRTC sender                 │--Docker--->│  AlphaRTC receiver  │
│      (inside both Mahimahi shells)   │  network   │                     │
└──────────────────────────────────────┘            └─────────────────────┘
```
## Outputs
AlphaRTC sender and receiver logs, Mahimahi uplink and downlink packet logs, the received video, and a sample of the estimator's packet statistics. DirectABC runs also have `directabc.log`, one line per rate the shaper computed: `utc_ms target_bps dequeue_bps queue_bytes`.

Both AlphaRTC logs also carry one `FRAMETRACE` line per frame stage from our
rebuild: `captured`, `encoded`, `sending`, `first_packet_sent`,
`last_packet_sent` on the sender and `complete`, `decode_start`, `decode_end`,
`rendered` on the receiver. These are the source for Figure 4's frame-rate row
and its latency breakdown. Every line carries `utc_ms`, so the two sides and the
Mahimahi logs share one time base; `sending` carries both the encoder and wire
RTP timestamps, which is what lets a sender frame be matched to a receiver one.
