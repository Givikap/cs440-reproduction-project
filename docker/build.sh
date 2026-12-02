#!/usr/bin/env bash

set -euo pipefail
cd "$(dirname "$0")"

# Build Mahimahi and AlphaRTC separately with patches applied, then the testbed
./mahimahi/build.sh
./alphartc/build.sh

docker compose build
