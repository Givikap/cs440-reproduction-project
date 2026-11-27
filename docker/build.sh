#!/usr/bin/env bash

set -euo pipefail
cd "$(dirname "$0")"

# Download AlphaRTC unless it is already loaded
if ! docker image inspect alphartc:latest >/dev/null 2>&1; then
    curl -fL "https://github.com/OpenNetLab/AlphaRTC/releases/download/20210512.6/alphartc.tar.gz" | docker load
fi

docker compose build
