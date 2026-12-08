import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DATA = ROOT / "artifacts" / "data"
PLOTS = ROOT / "artifacts" / "plots"
MEDIA = ROOT / "media"

# YouTube's resolutions: height to width
RESOLUTIONS = {
    "144p": 256,
    "240p": 426,
    "360p": 640,
    "480p": 854,
    "720p": 1280,
    "1080p": 1920,
    "1440p": 2560,
    "2160p": 3840,
}
# YouTube's FPS
FPS = [24, 25, 30, 48, 50, 60]

# Paper's CCAs and limiters
CCS = ["gcc", "directabc", "qldl"]
LIMITERS = ["shaper", "policer"]

# The paper's params, plus the bk that came out best in our sweep
DEFAULTS = {
    "resolution": "720p",
    "fps": 60,
    "seconds": 300,
    "limit": 10,
    "cross_on": 5,
    "cross_off": 30,
    "cc": "gcc",
    "limiter": "shaper",
    "bk": 0.4,
}

# Figure 4's columns in order: caption, cc, limiter
COMBOS = [
    ("(a) GCC + Shaper", "gcc", "shaper"),
    ("(b) Explicit Rate + Shaper", "directabc", "shaper"),
    ("(c) GCC + Policer", "gcc", "policer"),
    ("(d) Explicit Rate + Policer (QLDL)", "qldl", "policer"),
]


def load_params(run_dir):
    return json.loads((run_dir / "params.json").read_text())
