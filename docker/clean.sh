#!/usr/bin/env bash

set -euo pipefail
cd "$(dirname "$0")"

docker compose down --remove-orphans --rmi local

# With --all, also remove the AlphaRTC image, media, and artifacts
if [[ "${1:-}" == "--all" ]]; then
    docker image rm alphartc:latest 2>/dev/null || true
    rm -rf ../media ../artifacts
fi
