#!/usr/bin/env bash

# Build Mahimahi with our patches, as the image mahimahi-rr:latest
# The round-robin shaper queue and the token bucket policer live in patches/

set -euo pipefail
cd "$(dirname "$0")"

# Upstream master as of 2025-02-13, the base Robert's fork branched from
commit=f1346c38c415abfc98626dd82450f49a57033603
patches="$(pwd)/patches"

# Git-ignored working copy, not the fork: develop in the fork, ship patches
work="${MAHIMAHI_WORK:-$(cd ../.. && pwd)/mahimahi}"

if [[ ! -d "$work/.git" ]]; then
    git clone https://github.com/ravinet/mahimahi.git "$work"
fi

cd "$work"

# reset --hard, not checkout: git apply --3way stages what it applies
git checkout -q --detach "$commit"
git reset -q --hard "$commit"

for patch in "$patches"/*.patch; do
    git apply --3way "$patch"
done

# The Dockerfile itself comes from a patch, so it exists only once applied
docker build -f docker/Dockerfile -t mahimahi-rr . --platform linux/amd64
