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
- ffmpeg

## Setup
```bash
git clone git@github.com:Givikap/cs440-reproduction-project.git reproduction-project
cd reproduction-project

docker/build.sh

# Input video and audio (10 s clip)
mkdir -p media
ffmpeg -i <your_video>.mp4 -t 10 -vf "scale=1280:720,fps=60" -pix_fmt yuv420p media/rr.yuv
ffmpeg -i <your_video>.mp4 -t 10 -vn -ar 48000 -ac 1 -c:a pcm_s16le media/rr.wav
```

## Usage
```bash
docker/run.sh
```

## Docker Architecture
`docker/` holds the Dockerfile, the compose file, and the scripts. Creates sender and receiver containers connected via a private bridge network (`192.168.10.0/24`). The receiver uses the alphartc image and the sender uses alphartc with embedded mahimahi. `mm-delay` is the Mahimahi fixed propagation delay, currently 10ms. `mm-link` is the emulated link with given capacity; this is derived from `traces/`.
Both containers mount the same host directories. `config/` contains sender and receiver json configs. `media/` holds the raw .yuv video and .wav audio file. `traces/` is the mahimahi link traces. `estimator/` holds the AlphaRTC example bandwidth estimator module (required). `artifacts/` has the rx'd video and per packet logs from Mahimahi. After the run is complete the docker containers auto-exit.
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
