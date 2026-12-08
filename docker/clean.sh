#!/usr/bin/env bash

# Remove the containers and everything a run produced

set -euo pipefail
cd "$(dirname "$0")"

if [[ "${1:-}" == "--all" ]]; then
    docker compose down --remove-orphans --rmi all
    docker image rm -f alphartc-qldl:latest mahimahi-qldl:latest \
        >/dev/null 2>&1 || true
else
    docker compose down --remove-orphans
fi

rm -rf ../media ../artifacts
