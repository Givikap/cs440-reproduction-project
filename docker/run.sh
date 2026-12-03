#!/usr/bin/env bash

# Run one experiment: fetch and convert the video, stream it over the emulated
# link, and save the logs to artifacts/data/<run>/

set -euo pipefail
cd "$(dirname "$0")"

usage() {
    echo "Usage: docker/run.sh <youtube-url> [--resolution 144p|240p|360p|480p|720p|1080p|1440p|2160p] [--fps 24|25|30|48|50|60] [--seconds N] [--limit MBPS] [--cc gcc|directabc|qldl] [--limiter shaper|policer] [--bk FRACTION]" >&2
    exit 1
}

resolution=720p
fps=60
seconds=10
limit=""
limiter=shaper
cc=directabc
# QLDL's bucket threshold, which the paper leaves open, as a share of the
# bucket. 0.4 came out best in our sweep, see docker/mahimahi/README.md
bk=0.4
url=""

shaper_queue_bytes=100000
# The receiver's listening port in config/receiver.json, which is how the shaper finds the video
cross_port=5201
policer_bucket_bytes=1500000
# Any link that must not be the bottleneck (~1 Gbps behind the paper's policer)
unlimited_mbps=1000

# Seconds the sender stays up after the receiver closes; the receiver must close first
close_gap=10
# Extra seconds to wait for the sender after that before removing it anyway
close_margin=20

while [[ $# -gt 0 ]]; do
    case "$1" in
        --resolution) resolution="${2:-}"; shift 2 || usage ;;
        --fps) fps="${2:-}"; shift 2 || usage ;;
        --seconds) seconds="${2:-}"; shift 2 || usage ;;
        --limit) limit="${2:-}"; [[ -n "$limit" ]] || usage; shift 2 ;;
        --cc) cc="${2:-}"; shift 2 || usage ;;
        --limiter) limiter="${2:-}"; shift 2 || usage ;;
        --bk) bk="${2:-}"; shift 2 || usage ;;
        -*) usage ;;
        *) url="$1"; shift ;;
    esac
done

if [[ -z "$url" || ! "$fps" =~ ^(24|25|30|48|50|60)$ || ! "$seconds" =~ ^[0-9]+$ || ! "$limit" =~ ^([1-9][0-9]*)?$ ]]; then
    usage
fi

if [[ ! "$limiter" =~ ^(shaper|policer)$ || ! "$cc" =~ ^(gcc|directabc|qldl)$ ]]; then
    usage
fi

if [[ "$limiter" == "policer" && -z "$limit" ]]; then
    echo "--limiter policer needs --limit, which is the rate it enforces" >&2
    exit 1
fi

# YouTube's resolutions: height x width
case "$resolution" in
    144p) width=256 ;;
    240p) width=426 ;;
    360p) width=640 ;;
    480p) width=854 ;;
    720p) width=1280 ;;
    1080p) width=1920 ;;
    1440p) width=2560 ;;
    2160p) width=3840 ;;
    *) usage ;;
esac
height="${resolution%p}"

# Take the video ID from the URL so cached media is found without going online
if [[ "$url" =~ (v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11}) ]]; then
    id="${BASH_REMATCH[2]}"
else
    id="$(uv run yt-dlp --print id "$url")"
fi

ffmpeg="$(uv run python -c 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())')"

video="../media/$id/$resolution.mkv"
yuv="../media/$id/${resolution}_${fps}fps_${seconds}s.yuv"
wav="../media/$id/${seconds}s.wav"

mkdir -p "../media/$id"

if [[ ! -f "$video" ]]; then
    uv run yt-dlp -f "bv*[height<=$height]+ba" --merge-output-format mkv \
        --ffmpeg-location "$ffmpeg" -o "$video" "$url"
fi

# Convert into .part files first so an interrupted run never leaves a broken cache
if [[ ! -f "$yuv" ]]; then
    "$ffmpeg" -y -loglevel error -i "$video" -t "$seconds" \
        -vf "scale=$width:$height,fps=$fps" -pix_fmt yuv420p -f rawvideo "$yuv.part"
    mv "$yuv.part" "$yuv"
fi
if [[ ! -f "$wav" ]]; then
    "$ffmpeg" -y -loglevel error -i "$video" -t "$seconds" \
        -vn -ar 48000 -ac 1 -c:a pcm_s16le -f wav "$wav.part"
    mv "$wav.part" "$wav"
fi

# Each run gets its own folder
bk_tag=""
[[ "$cc" == "qldl" ]] && bk_tag="_bk$(awk -v b="$bk" 'BEGIN{printf "%.0f", b * 100}')"
run="$(date +%Y-%m-%d_%H-%M-%S)_${id}_${resolution}_${fps}fps_${seconds}s${limit:+_${limit}mbps}${bk_tag}_${cc}_${limiter}"

mkdir -p "../artifacts/data/$run"

# Link the inputs; the links resolve to media/ both on the host and in the containers
ln -s "../../$yuv" "../artifacts/data/$run/video_in.yuv"
ln -s "../../$wav" "../artifacts/data/$run/audio_in.wav"

# N Mbps is N 1500-byte packets every 12 ms, spread evenly; Mahimahi loops the file
write_trace() {
    for ((i = 1; i <= $1; i++)); do
        echo $(((i * 12 + $1 - 1) / $1))
    done > "../artifacts/data/$run/$2"
}
bwe_algo=gcc
feedback_ms=200
# Only the shaper enforces the rate with the trace; the policer uses its buckets
if [[ "$limiter" == "policer" ]]; then
    write_trace "$unlimited_mbps" uplink.trace
    queue_args="--uplink-queue=policer --uplink-queue-args=rate=$((limit * 1000)),bytes=$policer_bucket_bytes"
    # QLDL: the policer also reports its rate and bucket level, rarely, and the
    # estimator carries the bucket forward itself in between
    if [[ "$cc" == "qldl" ]]; then
        queue_args="$queue_args,cross_port=$cross_port"
        bwe_algo=qldl
        feedback_ms=20
    fi
elif [[ "$cc" == "directabc" ]]; then
    # DirectABC: the shaper also writes the video's rate every 20 ms, which the
    # receiver's estimator feeds back as often
    shaper_mbps="${limit:-$unlimited_mbps}"
    write_trace "$shaper_mbps" uplink.trace
    queue_args="--uplink-queue=roundrobin --uplink-queue-args=bytes=$shaper_queue_bytes,rate=$((shaper_mbps * 1000)),cross_port=$cross_port"
    bwe_algo=directabc
    feedback_ms=20
else
    write_trace "${limit:-$unlimited_mbps}" uplink.trace
    queue_args="${limit:+--uplink-queue=roundrobin --uplink-queue-args=bytes=$shaper_queue_bytes}"
fi
# Only RTCP feedback goes back to the sender, so this rate never binds
write_trace "$unlimited_mbps" downlink.trace

# AlphaRTC only picks between its own GCC and taking a rate from the receiver;
# which algorithm computes that rate is BWE_ALGO's business
alphartc_cc=explicit
[[ "$cc" == "gcc" ]] && alphartc_cc=gcc
uv run python make_configs.py "$run" "$width" "$height" "$fps" "$seconds" "$close_gap" "$feedback_ms" "$alphartc_cc"

# Match the host UID/GID so bind-mounted run dirs are writable on multi-user Linux hosts;
# Mahimahi refuses UID 0, so fall back to 1000 when invoked as root
host_uid="$(id -u)"
host_gid="$(id -g)"
if [[ "$host_uid" -eq 0 ]]; then
    host_uid=1000
    host_gid=1000
    chown 1000:1000 "../artifacts/data/$run"
fi

# Remove containers on exit, even after an error or Ctrl-C
trap 'docker compose down --remove-orphans >/dev/null 2>&1 || true' EXIT
HOST_UID="$host_uid" HOST_GID="$host_gid" \
    RUN="$run" QUEUE_ARGS="$queue_args" BWE_ALGO="$bwe_algo" QLDL_BK_FRACTION="$bk" \
    docker compose up -d

# The receiver closes first (shorter autoclose); AlphaRTC can hang if its peer closed first
docker compose wait receiver >/dev/null

# Give the sender its close gap plus the margin to exit on its own
for _ in $(seq $((close_gap + close_margin))); do
    [[ -z "$(docker compose ps -q sender)" ]] && break
    sleep 1
done
