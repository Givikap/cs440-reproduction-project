"""
DirectABC: the round-robin shaper computes the video flow's sending rate with
ABC's control loop (paper Eq. 1) every 20 ms and appends it to a file in the
run folder, which both containers mount. This estimator passes the latest rate
on, so the receiver's feedback carries it to the sender.
"""

from pathlib import Path

# Written by Mahimahi's roundrobin queue: utc_ms target_bps dequeue_bps queue_bytes
REPORT_FILE = "directabc.log"

# AlphaRTC's own starting rate, until the shaper's first line
kInitialBitrateBps = 300_000
# WebRTC's minimum video bitrate; a target of zero would pause the encoder
kMinBitrateBps = 30_000


class DirectABCEstimator:
    def __init__(self, path=REPORT_FILE):
        self.path = Path(path)
        self.offset = 0
        self.rate_bps = kInitialBitrateBps

    def report_states(self, stats):
        pass

    def get_estimated_bandwidth(self):
        try:
            with self.path.open("rb") as report:
                report.seek(self.offset)
                new = report.read()
        except FileNotFoundError:
            return self.rate_bps

        # Only whole lines; a partly written last line is read next time
        end = new.rfind(b"\n") + 1
        self.offset += end
        lines = [line for line in new[:end].splitlines() if not line.startswith(b"#")]
        if lines:
            self.rate_bps = max(int(lines[-1].split()[1]), kMinBitrateBps)

        return self.rate_bps
