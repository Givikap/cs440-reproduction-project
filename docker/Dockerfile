FROM alphartc:latest

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      mahimahi iperf3 netbase \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /artifacts
