"""Offline commands run without opening an audio driver."""

import platform
import subprocess
import sys
from importlib import metadata

from .process import sdk


def doctor():
    version = subprocess.check_output([sdk(), "--version"], text=True, timeout=15).strip()
    print(platform.platform(), sys.version.split()[0], ".NET SDK", version)
    for name in ("numpy", "scipy", "sounddevice", "matplotlib", "psutil", "jsonschema"):
        print(name, metadata.version(name))
    return 0 if version.startswith("10.") and sys.version_info[:2] == (3, 12) else 3


def parser():
    import argparse

    p = argparse.ArgumentParser(prog="aqt")
    sub = p.add_subparsers(dest="action", required=True)
    for name in ("doctor", "devices"):
        sub.add_parser(name)
    gen = sub.add_parser("generate")
    gen.add_argument("--out", required=True)
    gen.add_argument("--profile", choices=["speech_path_v1"], default="speech_path_v1")
    check = sub.add_parser("check")
    check.add_argument("--build", choices=["reference", "regressed", "fixed"], default="fixed")
    check.add_argument("--scenario", choices=["normal", "short-read", "random"], default="normal")
    check.add_argument("--seed", type=int, default=17)
    check.add_argument("--gain", type=float, default=1)
    check.add_argument("--mute", type=int, nargs=2)
    check.add_argument("--baseline")
    check.add_argument("--renderer")
    check.add_argument("--profile", choices=["digital-release"], default="digital-release")
    check.add_argument("--timeout", type=float, default=30)
    compare = sub.add_parser("compare")
    compare.add_argument("--reference", required=True)
    compare.add_argument("--candidate", required=True)
    compare.add_argument("--profile", choices=["speech_path_v1", "explore"], default="explore")
    base = sub.add_parser("baseline")
    base.add_argument("operation", choices=["approve", "show", "freeze-device"])
    base.add_argument("--run")
    base.add_argument("--name", required=True)
    for name in ("export", "report"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--run", required=True)
        if name == "export":
            cmd.add_argument("--public-safe", action="store_true", required=True)
    live = sub.add_parser("live")
    live.add_argument("--input", type=int, required=True)
    live.add_argument("--output", type=int, required=True)
    live.add_argument(
        "--pair", choices=["reference,fixed", "reference,regressed"], default="reference,fixed"
    )
    live.add_argument("--repeats", type=int, choices=range(1, 11), default=3)
    live.add_argument("--save-recording", action="store_true")
    live.add_argument("--device-profile")
    live.add_argument("--combined", action="store_true")
    live.add_argument("--conditions", default="same setup")
    return p


def main(argv=None):
    import json
    import shlex

    from . import engine
    from .audio import generate
    from .report import verify

    args_list = sys.argv[1:] if argv is None else argv
    try:
        args = parser().parse_args(args_list)
    except SystemExit as error:
        return 3 if error.code else 0
    cmd = args.action
    try:
        if cmd == "doctor":
            return doctor()
        if cmd == "generate":
            print(generate(args.out)["sha256"])
        elif cmd == "devices":
            from .live import devices

            try:
                listed = devices()
            except Exception as error:
                if (
                    not isinstance(error, (OSError, ValueError, RuntimeError, ImportError))
                    and type(error).__name__ != "PortAudioError"
                ):
                    raise
                print(f"Device discovery unavailable: {error}", file=sys.stderr)
                return 2
            print(json.dumps(listed, indent=2))
            if not any(d["input"] for d in listed) or not any(d["output"] for d in listed):
                print("No usable input/output pair", file=sys.stderr)
                return 2
        elif cmd == "baseline":
            if args.operation == "show":
                print(json.dumps(engine.show_baseline(args.name), indent=2))
            else:
                if not args.run:
                    raise ValueError("--run required for explicit approval")
                folder = engine.named(engine.RUNS, args.run)
                if args.operation == "approve":
                    engine.approve(folder, args.name)
                else:
                    from .live import freeze

                    freeze(folder, args.name)
        elif cmd in ("report", "export"):
            folder = engine.named(engine.RUNS, args.run)
            if cmd == "report":
                verify(folder)
                print((folder / "report.html").resolve())
            else:
                engine.export(folder)
        else:
            if cmd == "live":
                args.build = args.pair.split(",")[1]
                args.renderer = None
                args.timeout = 30
                args.scenario = "short-read"
                args.gain = 1.0
                args.mute = None
            return engine.execute(args, shlex.join(["aqt", *args_list]))
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 3
    return 0
