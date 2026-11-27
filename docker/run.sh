#!/usr/bin/env bash

set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -f ../media/rr.yuv ]]; then
    echo "Missing media/rr.yuv" >&2
    exit 1
fi

rm -rf ../artifacts
mkdir -p ../artifacts

# Remove containers on exit, even after an error or Ctrl-C
trap 'docker compose down --remove-orphans >/dev/null 2>&1 || true' EXIT
docker compose up -d
docker compose wait sender >/dev/null

# Give the receiver up to 30 s to exit on its own and write its stats
for _ in $(seq 30); do
    [[ -z "$(docker compose ps -q receiver)" ]] && break
    sleep 1
done
