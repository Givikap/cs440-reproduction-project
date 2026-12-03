"""
QLDL: the policer occasionally appends its rate and token bucket occupancy to
a file in the run folder, which both containers mount. Updates are rare, a few
a minute, so between them this estimator carries B(t) forward itself: tokens
arrive at the policer's rate and leave as bytes the flow sends.

    r_e(t) = r_c(t) - max(0, (B_k - B(t)) / T)      (paper Eq. 2)

Our B(t) counts bytes that arrived at the receiver rather than bytes the
sender sent. They differ only in what the policer dropped, and a dropped
packet never spent a token, so arrivals are the closer measure of what the
bucket actually paid out.
"""

import os
import time
from pathlib import Path

# Written by Mahimahi's policer: utc_ms dequeue_bps tbo_bytes bucket_bytes
REPORT_FILE = "qldl.log"

# AlphaRTC's own starting rate, until the policer's first line
kInitialBitrateBps = 300_000
# WebRTC's minimum video bitrate; a target of zero would pause the encoder
kMinBitrateBps = 30_000

# The paper leaves B_k open, so it is ours to pick and to sweep
DEFAULT_BK_FRACTION = 0.4
# A bucket under this is running low, which is what paces T
LOW_TBO_FRACTION = 0.2

# T starts here and is then half the average gap between low-bucket events
INITIAL_T_S = 5.0
MIN_T_S = 1.0
MAX_T_S = 30.0
# Weight on the newest gap in the moving average
T_ALPHA = 0.3


class QLDLEstimator:
    def __init__(self, path=REPORT_FILE):
        self.path = Path(path)
        self.offset = 0
        self.bk_fraction = float(os.environ.get("QLDL_BK_FRACTION", DEFAULT_BK_FRACTION))

        self.rate_bps = kInitialBitrateBps
        self.bucket_bytes = 0.0
        self.tbo_bytes = 0.0
        self.bytes_since = 0
        self.last_advance = time.monotonic()

        self.amortization_s = INITIAL_T_S
        self.mean_gap_s = None
        self.last_low_tbo = None
        self.was_low = False

    def report_states(self, stats):
        self.bytes_since += stats["payload_size"] + stats["header_length"]

    def _read_updates(self):
        try:
            with self.path.open("rb") as report:
                report.seek(self.offset)
                new = report.read()
        except FileNotFoundError:
            return False

        # Only whole lines; a partly written last line is read next time
        end = new.rfind(b"\n") + 1
        self.offset += end
        lines = [line for line in new[:end].splitlines() if not line.startswith(b"#")]
        if not lines:
            return False

        _, dequeue_bps, tbo_bytes, bucket_bytes = lines[-1].split()
        self.rate_bps = int(dequeue_bps)
        self.tbo_bytes = float(tbo_bytes)
        self.bucket_bytes = float(bucket_bytes)
        return True

    def _advance_tbo(self, elapsed_s):
        """Carry B(t) forward between the policer's updates."""
        filled = self.rate_bps / 8.0 * elapsed_s
        self.tbo_bytes += filled - self.bytes_since
        self.tbo_bytes = max(0.0, min(self.tbo_bytes, self.bucket_bytes))
        self.bytes_since = 0

    def _adapt_amortization(self, now):
        """T is half the average time between the bucket running low."""
        low = self.tbo_bytes < self.bucket_bytes * LOW_TBO_FRACTION
        if low and not self.was_low:
            if self.last_low_tbo is not None:
                gap = now - self.last_low_tbo
                if self.mean_gap_s is None:
                    self.mean_gap_s = gap
                else:
                    self.mean_gap_s += T_ALPHA * (gap - self.mean_gap_s)
                self.amortization_s = min(max(self.mean_gap_s / 2, MIN_T_S), MAX_T_S)
            self.last_low_tbo = now
        self.was_low = low

    def get_estimated_bandwidth(self):
        now = time.monotonic()
        fresh = self._read_updates()
        elapsed_s = now - self.last_advance
        self.last_advance = now

        if self.bucket_bytes <= 0:
            self.bytes_since = 0
            return self.rate_bps

        # A fresh line already carries the policer's own B(t)
        if fresh:
            self.bytes_since = 0
        else:
            self._advance_tbo(elapsed_s)

        self._adapt_amortization(now)

        deficit = max(0.0, self.bucket_bytes * self.bk_fraction - self.tbo_bytes)
        target = self.rate_bps - deficit * 8.0 / self.amortization_s
        return max(int(target), kMinBitrateBps)
