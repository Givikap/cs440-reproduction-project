#!/usr/bin/env bash

# Publish the qldl image or the artifacts/data archive as a GitHub release of the current commit

set -euo pipefail
cd "$(dirname "$0")/.."

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

git fetch -q --tags origin
day="$(date +%Y%m%d)"

case "${1:-}" in
image)
    docker/build.sh --local
    docker save qldl | pigz > "$tmp/qldl.tar.gz"

    tag="$day.$(( $(git tag -l "$day.*" | wc -l) + 1 ))"
    # Only image tags count, so data releases are skipped
    prev="$(git describe --tags --abbrev=0 --match '[0-9]*.[0-9]*' HEAD^ 2>/dev/null ||
        git rev-list --max-parents=0 HEAD)"

    gh release create "$tag" "$tmp/qldl.tar.gz" --repo "$(git remote get-url origin)" \
        --target "$(git rev-parse HEAD)" --title qldl \
        --notes "$(printf '## Changes:\n\n%s\n\nThis list of changes was auto generated.' \
            "$(git log --format='* %H %s' "$prev..HEAD")")"
    ;;
data)
    # Inputs are symlinks into media/, and received media is too large to keep
    tar -cf - -C artifacts --exclude=video_out.yuv --exclude=audio_out.wav data |
        pigz > "$tmp/data.tar.gz"

    tag="data-$day.$(( $(git tag -l "data-$day.*" | wc -l) + 1 ))"

    gh release create "$tag" "$tmp/data.tar.gz" --repo "$(git remote get-url origin)" \
        --target "$(git rev-parse HEAD)" --title "sweep $(date +%F)" --latest=false \
        --notes "$(printf 'Run logs of %s runs. Unpack with `tar -xzf data.tar.gz -C artifacts`.' \
            "$(ls artifacts/data | wc -l)")"
    ;;
*)
    echo "Usage: $0 image|data" >&2
    exit 1
    ;;
esac
