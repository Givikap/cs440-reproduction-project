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

## Usage
```bash
docker/run.sh <youtube-url> [--resolution 144p|240p|360p|480p|720p|1080p|1440p|2160p] [--fps 24|25|30|48|50|60] [--seconds N]
```
Downloads the video into `media/` (once per video and resolution), converts the first N seconds
(default 10) to raw video at the given 16:9 resolution (default 720p) and frame rate (default 60 fps) and audio (also
cached), streams it, and saves everything in a new folder in `artifacts/data/`.

```bash
uv run python analysis/figure4.py artifacts/data/<run>
```
Plots Figure 4 from that run into `artifacts/plots/figure4_<run>.pdf`, marking missing data "No data".

## Docker Architecture
`docker/` holds the Dockerfile, the compose file, and the scripts. Creates sender and receiver containers connected via a private bridge network (`192.168.10.0/24`). The receiver uses the alphartc image and the sender uses alphartc with embedded mahimahi. `mm-delay` is the Mahimahi fixed propagation delay, currently 10ms. `mm-link` is the emulated link with given capacity; this is derived from `traces/`.
Both containers mount the same host directories. `config/` contains the sender and receiver json config templates. `media/<id>/` holds each downloaded video and its raw .yuv video and .wav audio. `traces/` is the mahimahi link traces. `estimator/` holds the AlphaRTC example bandwidth estimator module (required). `artifacts/data/` has one folder per run with its configs (chosen resolution filled in), links to the input `video_in.yuv` and `audio_in.wav`, the AlphaRTC logs, the receiver's `video_out.yuv` and `audio_out.wav`, and the per packet logs from Mahimahi. `artifacts/plots/` has the figures. The containers run inside that folder, so the configs use relative paths. After the run is complete the docker containers auto-exit.
```
Sender container                                    Receiver container
┌──────────────────────────────────────┐            ┌─────────────────────┐
│ mm-delay 10 -> mm-link (trace)       │            │                     │
│  |-> AlphaRTC sender                 │--Docker--->│  AlphaRTC receiver  │
│      (inside both Mahimahi shells)   │  network   │                     │
└──────────────────────────────────────┘            └─────────────────────┘
```
## Outputs
Outputs. AlphaRTC sender and receiver logs, Mahimahi uplink and downlink packet logs, the received video, and a sample of the estimator’s packet statistics.
