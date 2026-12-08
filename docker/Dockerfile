FROM mahimahi-qldl:latest

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      iperf3 netbase libx11-6 libgomp1 python3 \
 && rm -rf /var/lib/apt/lists/*

COPY --from=alphartc-qldl:latest /usr/bin/peerconnection_serverless /usr/bin/peerconnection_serverless.origin /usr/bin/
COPY --from=alphartc-qldl:latest /usr/lib/libonnx* /usr/lib/
COPY --from=alphartc-qldl:latest /usr/lib/python3/dist-packages/cmdinfer.py /usr/lib/python3/dist-packages/

RUN ldconfig && chmod u+s /usr/local/bin/mm-*

WORKDIR /
