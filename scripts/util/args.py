from scripts.util.config import DEFAULTS, FPS, RESOLUTIONS


def add_common_arguments(parser):
    parser.add_argument("url", help="YouTube URL")
    parser.add_argument(
        "--resolution", choices=RESOLUTIONS, default=DEFAULTS["resolution"]
    )
    parser.add_argument("--fps", type=int, choices=FPS, default=DEFAULTS["fps"])
    parser.add_argument("--seconds", type=int, default=DEFAULTS["seconds"])
    parser.add_argument("--limit", type=int, default=DEFAULTS["limit"], help="Mbps")
    parser.add_argument(
        "--cross-on", type=int, default=DEFAULTS["cross_on"], help="seconds"
    )
    parser.add_argument(
        "--cross-off", type=int, default=DEFAULTS["cross_off"], help="seconds"
    )
    parser.add_argument("--prune-media", action="store_true")
