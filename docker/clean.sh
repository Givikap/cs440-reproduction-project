#!/usr/bin/env bash

set -euo pipefail
cd "$(dirname "$0")"

# With --all, also remove the built image and the AlphaRTC image
if [[ "${1:-}" == "--all" ]]; then
    docker compose down --remove-orphans --rmi all
    docker image rm alphartc:latest 2>/dev/null || true
else
    docker compose down --remove-orphans
fi

rm -rf ../media ../artifacts
