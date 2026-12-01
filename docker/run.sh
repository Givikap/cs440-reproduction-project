#!/usr/bin/env bash

set -euo pipefail
cd "$(dirname "$0")"

usage() {
    echo "Usage: docker/run.sh <youtube-url> [--resolution 144p|240p|360p|480p|720p|1080p|1440p|2160p] [--fps 24|25|30|48|50|60] [--seconds N] [--limit MBPS]" >&2
    exit 1
}

resolution=720p
fps=60
seconds=10
limit=""
url=""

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
        -*) usage ;;
        *) url="$1"; shift ;;
    esac
done

if [[ -z "$url" || ! "$fps" =~ ^(24|25|30|48|50|60)$ || ! "$seconds" =~ ^[0-9]+$ || ! "$limit" =~ ^([1-9][0-9]*)?$ ]]; then
    usage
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
run="$(date +%Y-%m-%d_%H-%M-%S)_${id}_${resolution}_${fps}fps_${seconds}s${limit:+_${limit}mbps}"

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
write_trace "${limit:-120}" uplink.trace
write_trace 120 downlink.trace

uv run python make_configs.py "$run" "$width" "$height" "$fps" "$seconds" "$close_gap"

# Remove containers on exit, even after an error or Ctrl-C
trap 'docker compose down --remove-orphans >/dev/null 2>&1 || true' EXIT
RUN="$run" LIMIT="$limit" docker compose up -d

# The receiver closes first (shorter autoclose); AlphaRTC can hang if its peer closed first
docker compose wait receiver >/dev/null

# Give the sender its close gap plus the margin to exit on its own
for _ in $(seq $((close_gap + close_margin))); do
    [[ -z "$(docker compose ps -q sender)" ]] && break
    sleep 1
done
