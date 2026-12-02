#!/usr/bin/env bash

# Remove the containers and everything a run produced

set -euo pipefail
cd "$(dirname "$0")"

# With --all, also remove the images and the AlphaRTC source checkout, which
# cost ~15 min to rebuild. mahimahi-rr is left alone: nothing here rebuilds it
if [[ "${1:-}" == "--all" ]]; then
    docker compose down --remove-orphans --rmi all
    docker image rm alphartc:latest alphartc-compile:latest 2>/dev/null || true
    rm -rf ../alphartc
else
    docker compose down --remove-orphans
fi

rm -rf ../media ../artifacts
