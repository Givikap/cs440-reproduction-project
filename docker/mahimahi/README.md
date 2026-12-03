# Rebuilding Mahimahi

Upstream Mahimahi has neither rate limiter Figure 4 needs. `build.sh` clones
upstream at a pinned commit, applies `patches/`, and tags the result
`mahimahi-rr:latest`, which `docker/Dockerfile` builds on. It takes about 30 s.

The checkout is `mahimahi/`, git-ignored (override with `MAHIMAHI_WORK`).

## Patches

`0001`–`0006` are exported from Robert's fork, [`hayekr/mahimahi`](https://github.com/hayekr/mahimahi)
branch `per-flow-round-robin`, on top of upstream `f1346c3`; `0007` is on top of those.

| Patch | What |
|---|---|
| `0001`–`0003`, `0005` | The per-flow round-robin queue, the shaper |
| `0004` | The Dockerfile the image is built from |
| `0006` | The token bucket policer |
| `0007` | DirectABC's rate, reported by the shaper |

### The shaper — `roundrobin`

One shared buffer (100 KB in our runs), a queue per flow keyed by 5-tuple,
served one packet per flow in turn, dropping from the longest flow when full.
Per packet rather than per byte, so larger packets get a slightly larger share.
The rate itself comes from the Mahimahi trace.

#### DirectABC

```
mm-link --uplink-queue=roundrobin --uplink-queue-args=bytes=100000,rate=10000,cross_port=5201
```

`rate` (kbit/s, the trace's rate) turns on DirectABC, the explicit-rate
congestion control of Figure 4's (b): every 20 ms the shaper computes the video
flow's sending rate with ABC's control loop (paper Eq. 1, η = 0.95,
Q_k = 20 KB, δ = 30 ms). The dequeue rate r_c is what round-robin would serve
the video at: the link rate minus what the other flows were served, but never
less than an equal share.

`cross_port` names the cross traffic (iperf3's 5201), and every other flow
counts as the WebRTC connection. It is the wrong way round on purpose: WebRTC's
media runs over ICE-negotiated ephemeral ports, picked afresh each run, so the
video flow cannot be named by port. AlphaRTC's 8000 is its signalling port and
never carries media, so matching on it left Q at 0 for a whole run and quietly
reduced Eq. 1 to r_e = η·r_c, with no queue feedback at all.

Each rate is appended to `directabc.log` in the working directory as
`utc_ms target_bps dequeue_bps queue_bytes`, for the receiver's estimator
(`estimator/directabc.py`) to feed back to the sender. It is a file and not a
socket because the uplink queue lives in the inner namespace, so a socket
there would send the notifications through the very queue they describe.

### The policer — `policer`

```
mm-link --uplink-queue=policer --uplink-queue-args=rate=10000,bytes=1500000
```

One token bucket per flow, same 5-tuple. Over-rate packets are dropped rather
than queued, so nothing picks up queuing delay, which is the point. The buckets
share one refill rate, split between the flows currently active, and the split
is work-conserving: a flow whose bucket is full cannot use its share, so the
rest goes to the flows that can.

A flow idle longer than `idle` (500 ms) stops claiming a share and is
forgotten, so the cross flow does not hold one through its off periods. A new
flow starts with a full bucket, which is what lets its first burst through.

Put it behind a link fast enough not to be the bottleneck — `run.sh` uses
1 Gbps, as the paper does — so the policed rate, not the trace, is the limit.

| | `rate` | `bytes` | `idle` | `queue` |
|---|---|---|---|---|
| Unit | kbit/s | bytes per flow | ms | bytes |
| Default | 10000 | 1500000 | 500 | 1000000 |

`queue` caps admitted packets waiting for the link. It is a safety valve: if it
ever fills, the link behind the policer is too slow.

## Changing a patch

Develop in the fork, then re-export:

```bash
cd <fork>
git format-patch --no-signature -o <repo>/docker/mahimahi/patches f1346c3..HEAD
```

Patches are applied to a clean upstream checkout on every build, so they never
stack, and the fork stays the place where history lives.
