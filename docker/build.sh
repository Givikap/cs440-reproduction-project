#!/usr/bin/env bash

# Load the released qldl image, or build it from the forks' images with --dev

set -euo pipefail
cd "$(dirname "$0")"

if [[ "${1:-}" == "--dev" ]]; then
    curl -fsSL https://github.com/Givikap/AlphaRTC/releases/latest/download/alphartc-qldl.tar.gz |
        docker load
    curl -fsSL https://github.com/hayekr/mahimahi/releases/latest/download/mahimahi-qldl.tar.gz |
        docker load

    docker compose build
else
    curl -fsSL https://github.com/Givikap/cs440-reproduction-project/releases/latest/download/qldl.tar.gz |
        docker load
fi
