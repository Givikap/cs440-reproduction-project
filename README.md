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
**To run containers:**
- Linux (recommended)
- Docker Engine
- ffmpeg

**To analyze and plot:**
- Python 3.12+
- matplotlib
- ffmpeg

## Setup
```bash
git clone git@github.com:Givikap/cs440-reproduction-project.git reproduction-project
cd reproduction-project
docker load -i alphartc.tar.gz
ffmpeg -i your_video.mp4 -t 10 -vf "scale=1280:720,fps=60" -pix_fmt yuv420p media/rr.yuv
ffmpeg -i your_video.mp4 -t 10 -vn -ar 48000 -ac 1 -c:a pcm_s16le media/rr.wav
docker compose up -d --build
```
