#!/usr/bin/env bash

# Build AlphaRTC from source with our patches, as the image alphartc:latest
# The checkout is ~25 GB and a first build ~15 min; both are reused after that

set -euo pipefail
cd "$(dirname "$0")"

tag=20210512.6
patches="$(pwd)/patches"

# Git-ignored: gclient sync dumps all of WebRTC into it, ~25 GB
work="${ALPHARTC_WORK:-$(cd ../.. && pwd)/alphartc}"

if [[ ! -d "$work/.git" ]]; then
    git clone --branch "$tag" --depth 1 \
        https://github.com/OpenNetLab/AlphaRTC.git "$work"
fi

cd "$work"

# reset --hard, not checkout: git apply --3way stages what it applies
git checkout -q --detach "$tag"
git reset -q --hard "$tag"

for patch in "$patches"/*.patch; do
    git apply --3way "$patch"
done

make init

# gclient sync moves src/* up, so a populated third_party means it has run
if [[ -d third_party/abseil-cpp ]]; then
    docker run --rm -v "$(pwd)":/app/AlphaRTC/ -w /app/AlphaRTC/ alphartc-compile \
        gn gen out/Default --args='is_debug=false'
else
    make sync
fi

make app
make release
