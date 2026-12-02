#!/usr/bin/env bash

set -euo pipefail
cd "$(dirname "$0")"

if ! docker image inspect mahimahi-rr:latest >/dev/null 2>&1; then
    echo "mahimahi-rr:latest is missing, see Setup in the README" >&2
    exit 1
fi

# Build AlphaRTC separately with patches applied before building Docker testbed
./alphartc/build.sh
# ./mahimahi/build.sh

docker compose build
