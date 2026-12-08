#!/usr/bin/env bash

set -euo pipefail
cd "$(dirname "$0")"

curl -fsSL https://github.com/Givikap/AlphaRTC/releases/latest/download/alphartc-qldl.tar.gz |
    docker load
curl -fsSL https://github.com/hayekr/mahimahi/releases/latest/download/mahimahi-qldl.tar.gz |
    docker load

docker compose build
