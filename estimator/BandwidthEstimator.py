import os

try:
    from gcc import GCCEstimator
except ImportError:
    from estimator.gcc import GCCEstimator


class Estimator:
    def __init__(self):
        self.algo = os.environ.get("BWE_ALGO", "gcc").lower()
        self.fixed_bps = int(os.environ.get("BWE_FIXED_BPS", "1000000"))
        self.gcc = GCCEstimator() if self.algo == "gcc" else None

    def report_states(self, stats: dict):
        """
        stats is a dict with the following items
        {
            "send_time_ms": uint,
            "arrival_time_ms": uint,
            "payload_type": int,
            "sequence_number": uint,
            "ssrc": int,
            "padding_length": uint,
            "header_length": uint,
            "payload_size": uint
        }
        """
        if self.gcc is not None:
            self.gcc.report_states(stats)

    def get_estimated_bandwidth(self) -> int:
        if self.gcc is not None:
            return int(self.gcc.get_estimated_bandwidth())
        return self.fixed_bps
