# Rebuilding AlphaRTC

The prebuilt release ([`20210512.6`](https://github.com/OpenNetLab/AlphaRTC/releases/tag/20210512.6))
cannot produce Figure 4: it caps video at 2500 kbps at 720p, logs nothing per
frame, and has no GCC. `build.sh` clones the pinned tag, applies `patches/`,
and tags the result `alphartc:latest`, which is the name `docker/build.sh`
already expects.

The checkout is ~25 GB in `alphartc/`, git-ignored (override with `ALPHARTC_WORK`), and a
first build takes ~15 min, nearly all of it `gclient sync`. Both are reused, so
a rebuild after a patch change is under a minute. Delete the checkout to force
a fresh sync.

## Patches

| Patch | Why |
|---|---|
| `0001-Pin-depot_tools` | Makes the release build at all |
| `0002-...-bitrate-cap` | Raises the 2500 kbps ceiling |
| `0003-...-FRAMETRACE-logging` | Frame-rate and latency data |
| `0004-Restore-selectable-GCC` | GCC for columns (a) and (c) |

### 0001 — Pin `depot_tools`

Cloned at HEAD, so the build drifted daily and did not work: HEAD needs git
≥ 2.18 and Python 3.8+, which the bionic compile image does not have, and its
`ninja.py` expects a CIPD Ninja entry that this 2021 DEPS does not have
(`Could not find Ninja in the third_party of the current project`). The 2021
`depot_tools` ships its own. `DEPOT_TOOLS_UPDATE=0` keeps it from updating
itself back to HEAD.

It is also bootstrapped at image build time, because it otherwise bootstraps
inside a `docker run --rm` whose filesystem is discarded, and ninja then fails
on a missing `python3_bin_reldir.txt`.

### 0002 — Configurable bitrate cap

`EncoderStreamFactory::CreateDefaultVideoStreams` falls back to
`GetMaxDefaultVideoBitrateKbps()` (600/1700/2000/2500 kbps by resolution) when
`encoder_config.max_bitrate_bps` is 0. The patch makes that fallback consult a
new optional key:

```json
"video_source": { "video_file": { "max_bitrate_bps": 20000000 } }
```

Setting `encodings[0].max_bitrate_bps` from the app would be cleaner but cannot
work here: a sender has no encodings until negotiation, and
`RtpTransceiverInit::send_encodings` is marked not implemented in this revision.

Check `max_kbps` in `sender.log` on each run. The quality scaler still
downscales hard-to-encode content, and the lower rows of that table are much
lower, so a downscale costs more than the cap it escapes.

### 0003 — Per-frame `FRAMETRACE` logging

One line per frame stage through the existing `FileLogSink`, so the lines land
in `sender.log` and `receiver.log` with no new plumbing:

| Side | Stages |
|---|---|
| Sender | `captured`, `encoded`, `sending`, `first_packet_sent`, `last_packet_sent` |
| Receiver | `complete`, `decode_start`, `decode_end`, `rendered` |

Three things make them joinable, and all three were wrong at first:

- The sender keys frames by the encoder's RTP timestamp, the wire and receiver
  by that plus a random per-stream `StartTimestamp()`. `stage=sending`, in
  `call/rtp_video_sender.cc`, is the only place both are in scope.
  `RtpSenderEgress::timestamp_offset_` looks like the same offset but is
  RTCPSender's copy and is 0 here, which silently yields an identity mapping.
- `EncodedImage::capture_time_ms_` is assigned only in unit tests in this
  revision, so it is always 0.
- `clock_->TimeInMilliseconds()` is monotonic while Mahimahi logs epoch ms, so
  every line also carries `utc_ms`.

Only each frame's first and last packet are traced: the sink flushes every
line, and tracing ~1000 packets/s would perturb the timing being measured.

### 0004 — Restore selectable GCC

AlphaRTC did not make GCC optional, it removed it: its controller's
`OnTransportPacketsFeedback` returns an empty update, so the sender does no
congestion control and every rate comes from the receiver's estimator. Columns
(a) and (c) are plain GCC, so it had to come back.

The stock implementation was still in the tree and byte-identical to upstream;
only its header had been moved to `alpha_cc/` and edited. The patch restores it
from the fork's `upstream/webrtc` branch, renames AlphaRTC's controller so both
can be linked, and selects between them with a config key:

```json
"congestion_control": "gcc" | "explicit"
```

Absent or `explicit` keeps AlphaRTC's behaviour. `NetworkControllerInterface`
already gives `OnReceiveBwe` a default no-op body, so the stock controller
satisfies the interface unchanged. Confirm in `sender.log`:

```
(alpha_cc_factory.cc:59): Congestion control: WebRTC GoogCc
```

(`GoogCcNetworkController` is WebRTC's own name for GCC, which is why it
appears in the source and that log line.)

Two gn wrinkles, both consequences of AlphaRTC's edits: `allow_poison =
[ "rtc_json" ]`, because linking the controller reaches `rtc_json` through
AlphaRTC's own `alphacc_config`; and a `group("goog_cc")` alias, because the
upstream test targets still want this target's old name.

## Changing a patch

Patches are exported from a branch in the checkout, so they always apply:

```bash
cd alphartc
git checkout qldl-patches        # or: git checkout -b qldl-patches 20210512.6
# edit, commit
git format-patch --no-signature -o <repo>/docker/alphartc/patches 20210512.6..HEAD
```

`api/alphacc_config.h` and `api/alphacc_config.cc` are **CRLF**. An editor that
normalizes them turns a 3-line change into a 300-line diff, so check
`git diff --stat` before exporting.
