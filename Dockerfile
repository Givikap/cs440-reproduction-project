ARG ALPHARTC_IMAGE=opennetlab.azurecr.io/alphartc:latest
FROM ${ALPHARTC_IMAGE}


RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      mahimahi iptables iproute2 iputils-ping ca-certificates netbase \
 && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 -s /bin/sh mm && for f in /usr/bin/mm-*; do chmod 4755 "$f"; done

RUN mkdir -p /config /media /traces /out
WORKDIR /out
