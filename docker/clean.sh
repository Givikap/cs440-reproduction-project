#!/usr/bin/env bash

# Remove the containers and everything a run produced

set -euo pipefail
cd "$(dirname "$0")"

# With --all, also remove every image our builds make or pull and both source
# checkouts, so the next docker/build.sh starts from nothing (~15 min)
if [[ "${1:-}" == "--all" ]]; then
    docker compose down --remove-orphans --rmi all
    docker image rm -f $(docker image ls -q 'alphartc*') mahimahi-rr:latest \
        ubuntu:18.04 ubuntu:24.04 >/dev/null 2>&1 || true
    rm -rf ../alphartc ../mahimahi
else
    docker compose down --remove-orphans
fi

rm -rf ../media ../artifacts
