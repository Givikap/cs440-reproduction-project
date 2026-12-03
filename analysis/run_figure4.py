import argparse
import json
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path

COMBOS = [
    ("(a) GCC + Shaper", "gcc", "shaper"),
    ("(b) Explicit Rate + Shaper", "directabc", "shaper"),
    ("(c) GCC + Policer", "gcc", "policer"),
    ("(d) Explicit Rate + Policer (QLDL)", "qldl", "policer"),
]
RESOLUTIONS = ["144p", "240p", "360p", "480p", "720p", "1080p", "1440p", "2160p"]
FPS_CHOICES = [24, 25, 30, 48, 50, 60]
REQUIRED_LOGS = ("mm-uplink.log", "receiver.log")


def atomic_write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2) + "\n")
    tmp_path.replace(path)


def build_run_command(repo_root, config, cc, limiter):
    cmd = [
        "bash",
        str(repo_root / "docker" / "run.sh"),
        config["url"],
        "--resolution",
        config["resolution"],
        "--fps",
        str(config["fps"]),
        "--seconds",
        str(config["seconds"]),
        "--limit",
        str(config["limit"]),
        "--cc",
        cc,
        "--limiter",
        limiter,
    ]
    if cc == "qldl":
        cmd.extend(["--bk", f"{config['bk']:g}"])
    return cmd


def build_figure4_command(repo_root, run_dirs, output=None):
    cmd = [
        sys.executable,
        str(repo_root / "analysis" / "figure4.py"),
        *[str(p) for p in run_dirs],
    ]
    if output is not None:
        cmd.extend(["-o", str(output)])
    return cmd


def detect_new_run_dir(data_dir, before_dirs, cc, limiter):
    if not data_dir.is_dir():
        return None
    after_dirs = {p.name: p for p in data_dir.iterdir() if p.is_dir()}
    new_names = sorted(set(after_dirs) - before_dirs)
    if not new_names:
        return None

    suffix = f"_{cc}_{limiter}"
    matching = [after_dirs[name] for name in new_names if name.endswith(suffix)]
    if len(matching) == 1:
        return matching[0]
    if matching:
        return max(matching, key=lambda p: p.stat().st_mtime)
    if len(new_names) == 1:
        return after_dirs[new_names[0]]
    return max(
        (after_dirs[name] for name in new_names), key=lambda p: p.stat().st_mtime
    )


def has_required_logs(run_dir):
    if run_dir is None or not run_dir.is_dir():
        return False
    return all((run_dir / log).is_file() for log in REQUIRED_LOGS)


def prune_raw_media(run_dir):
    removed = []
    for filename in ("video_out.yuv", "audio_out.wav"):
        target = run_dir / filename
        if target.is_file():
            target.unlink()
            removed.append(filename)
    return removed


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Run all four Figure 4 congestion-control + rate-limiter combinations "
            "via docker/run.sh and plot them with analysis/figure4.py."
        )
    )
    parser.add_argument(
        "url",
        nargs="?",
        help="YouTube URL (same positional argument as docker/run.sh; optional with --resume).",
    )
    parser.add_argument(
        "--resolution",
        choices=RESOLUTIONS,
        default="720p",
        help="Video resolution (default: 720p).",
    )
    parser.add_argument(
        "--fps",
        type=int,
        choices=FPS_CHOICES,
        default=60,
        help="Video frame rate (default: 60).",
    )
    parser.add_argument(
        "--seconds",
        type=int,
        default=60,
        help="Clip duration in seconds per run (default: 60).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Rate limit in Mbps; must be >= 1 for policer runs (default: 10).",
    )
    parser.add_argument(
        "--bk",
        type=float,
        default=0.4,
        help="QLDL bucket fraction in [0.0, 1.0] for the qldl+policer run (default: 0.4).",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output plot path passed to analysis/figure4.py -o.",
    )
    parser.add_argument(
        "--name",
        help="Custom batch folder name under artifacts/figure4/.",
    )
    parser.add_argument(
        "--resume",
        type=Path,
        help="Resume an interrupted run from its batch directory or manifest.json.",
    )
    parser.add_argument(
        "--prune-media",
        action="store_true",
        help="Delete video_out.yuv and audio_out.wav after each completed run.",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Continue remaining combinations if a docker/run.sh call fails.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned docker/run.sh and figure4.py commands without executing.",
    )
    return parser


def resolve_manifest(args, repo_root):
    if args.resume is not None:
        resume_path = args.resume.resolve()
        manifest_path = (
            resume_path if resume_path.is_file() else resume_path / "manifest.json"
        )
        if not manifest_path.is_file():
            sys.exit(f"Cannot find manifest.json at {manifest_path}")
        manifest = json.loads(manifest_path.read_text())
        if args.output is not None:
            manifest["config"]["output"] = str(args.output)
        batch_dir = manifest_path.parent
        return manifest, batch_dir, manifest_path

    if not args.url:
        sys.exit("A <youtube-url> is required unless --resume is specified.")
    if args.seconds <= 0:
        sys.exit("--seconds must be a positive integer.")
    if args.limit < 1:
        sys.exit("--limit must be >= 1 (policer requires a positive rate limit).")
    if not 0.0 <= args.bk <= 1.0:
        sys.exit("--bk must be between 0.0 and 1.0.")

    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    batch_name = args.name or (
        f"{stamp}_figure4_{args.resolution}_{args.fps}fps_{args.seconds}s_{args.limit}mbps"
    )
    batch_dir = repo_root / "artifacts" / "figure4" / batch_name
    manifest_path = batch_dir / "manifest.json"

    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "config": {
            "url": args.url,
            "resolution": args.resolution,
            "fps": args.fps,
            "seconds": args.seconds,
            "limit": args.limit,
            "bk": round(float(args.bk), 4),
            "output": str(args.output) if args.output is not None else None,
        },
        "runs": [],
    }
    return manifest, batch_dir, manifest_path


def completed_runs_by_combo(manifest):
    completed = {}
    for entry in manifest.get("runs", []):
        if entry.get("status") != "completed":
            continue
        run_dir_raw = entry.get("run_dir")
        if not run_dir_raw:
            continue
        run_dir = Path(run_dir_raw)
        if has_required_logs(run_dir):
            completed[(entry["cc"], entry["limiter"])] = run_dir
    return completed


def run_experiment(args):
    repo_root = Path(__file__).resolve().parent.parent
    data_dir = repo_root / "artifacts" / "data"
    manifest, batch_dir, manifest_path = resolve_manifest(args, repo_root)
    config = manifest["config"]

    completed = completed_runs_by_combo(manifest)
    schedule = [
        (label, cc, limiter)
        for label, cc, limiter in COMBOS
        if (cc, limiter) not in completed
    ]

    output_path = Path(config["output"]) if config.get("output") else None

    print(f"Batch directory: {batch_dir}")
    print(
        f"Configuration: {config['resolution']} @ {config['fps']}fps, "
        f"{config['seconds']}s, limit={config['limit']} Mbps, bk={config['bk']:g}"
    )
    print(
        f"Combinations remaining: {len(schedule)}/{len(COMBOS)} "
        f"(already completed: {len(completed)})"
    )

    if args.dry_run:
        planned_dirs = []
        for idx, (label, cc, limiter) in enumerate(schedule, 1):
            cmd = build_run_command(repo_root, config, cc, limiter)
            print(f"[{idx}/{len(schedule)} {label}] {shlex.join(cmd)}")
        for _, cc, limiter in COMBOS:
            run_dir = completed.get((cc, limiter), Path(f"<run_dir_{cc}_{limiter}>"))
            planned_dirs.append(run_dir)
        fig_cmd = build_figure4_command(repo_root, planned_dirs, output_path)
        print(f"[plot] {shlex.join(fig_cmd)}")
        return

    if schedule:
        atomic_write_json(manifest_path, manifest)

        try:
            for idx, (label, cc, limiter) in enumerate(schedule, 1):
                cmd = build_run_command(repo_root, config, cc, limiter)
                print(f"\n=== [{idx}/{len(schedule)}] Running {label} ===")
                print(f"Command: {shlex.join(cmd)}")

                before_dirs = (
                    {p.name for p in data_dir.iterdir() if p.is_dir()}
                    if data_dir.is_dir()
                    else set()
                )
                started_at = datetime.now().isoformat(timespec="seconds")
                proc = subprocess.run(cmd, cwd=repo_root)
                finished_at = datetime.now().isoformat(timespec="seconds")
                run_dir = detect_new_run_dir(data_dir, before_dirs, cc, limiter)

                ok = proc.returncode == 0 and has_required_logs(run_dir)
                entry = {
                    "label": label,
                    "cc": cc,
                    "limiter": limiter,
                    "started_at": started_at,
                    "finished_at": finished_at,
                    "returncode": proc.returncode,
                    "run_dir": str(run_dir) if run_dir is not None else None,
                    "status": "completed" if ok else "failed",
                }
                manifest["runs"].append(entry)
                atomic_write_json(manifest_path, manifest)

                if not ok:
                    reason = (
                        f"exit code {proc.returncode}"
                        if proc.returncode != 0
                        else "missing required logs (mm-uplink.log, receiver.log)"
                    )
                    msg = f"Run failed for {label} ({reason})."
                    if args.continue_on_error:
                        print(f"Warning: {msg} Continuing...", file=sys.stderr)
                        continue
                    sys.exit(
                        f"{msg}\nResume later with:\n"
                        f"  uv run python analysis/run_figure4.py --resume {batch_dir}"
                    )

                if args.prune_media and run_dir is not None:
                    removed = prune_raw_media(run_dir)
                    if removed:
                        print(
                            f"Pruned raw media in {run_dir.name}: {', '.join(removed)}"
                        )
        except KeyboardInterrupt:
            atomic_write_json(manifest_path, manifest)
            print(
                f"\nInterrupted. Resume anytime with:\n"
                f"  uv run python analysis/run_figure4.py --resume {batch_dir}",
                file=sys.stderr,
            )
            sys.exit(130)
    else:
        print("All combinations are already completed. Plotting with figure4.py...")

    completed = completed_runs_by_combo(manifest)
    run_dirs = [
        completed[(cc, limiter)]
        for _, cc, limiter in COMBOS
        if (cc, limiter) in completed
    ]
    if not run_dirs:
        sys.exit("No completed runs with valid logs found; skipping figure4.py.")

    fig_cmd = build_figure4_command(repo_root, run_dirs, output_path)
    print(f"\n=== Plotting Figure 4 ({len(run_dirs)}/{len(COMBOS)} runs) ===")
    print(f"Command: {shlex.join(fig_cmd)}")
    fig_proc = subprocess.run(fig_cmd, cwd=repo_root, check=False)

    manifest["figure4_runs"] = [str(p) for p in run_dirs]
    manifest["figure4_returncode"] = fig_proc.returncode
    atomic_write_json(manifest_path, manifest)

    if fig_proc.returncode != 0:
        sys.exit(f"analysis/figure4.py failed with exit code {fig_proc.returncode}.")

    print(f"\nDone. Batch manifest saved at: {manifest_path}")


def main():
    parser = build_parser()
    args = parser.parse_args()
    run_experiment(args)


if __name__ == "__main__":
    main()
