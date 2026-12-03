import os

try:
    from directabc import DirectABCEstimator
    from gcc import GCCEstimator
    from qldl import QLDLEstimator
except ImportError:
    from estimator.directabc import DirectABCEstimator
    from estimator.gcc import GCCEstimator
    from estimator.qldl import QLDLEstimator

ESTIMATORS = {
    "gcc": GCCEstimator,
    "directabc": DirectABCEstimator,
    "qldl": QLDLEstimator,
}


class Estimator:
    def __init__(self):
        self.algo = os.environ.get("BWE_ALGO", "gcc").lower()
        self.fixed_bps = int(os.environ.get("BWE_FIXED_BPS", "1000000"))
        estimator = ESTIMATORS.get(self.algo)
        self.estimator = estimator() if estimator else None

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
        if self.estimator is not None:
            self.estimator.report_states(stats)

    def get_estimated_bandwidth(self) -> int:
        if self.estimator is not None:
            return int(self.estimator.get_estimated_bandwidth())
        return self.fixed_bps
