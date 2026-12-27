"""Offline release demonstration. A red child must fail for the specified audio reason."""

import json
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from jsonschema import validate
from recount import recount

from aqt.audio import load, read_wav, save_json, standard
from aqt.engine import PROFILE, SCHEMA, finish, new_folder, source_id, utc
from aqt.live import acquire
from aqt.report import verify


def command(args, expected):
    child = subprocess.run(
        check=False,
        args=[sys.executable, "-m", "aqt", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=75,
    )
    print(child.stdout.strip(), flush=True)
    if child.returncode != expected:
        raise RuntimeError(f"{args} returned {child.returncode}: {child.stderr}")
    hit = re.search(r"runs[\\/]([0-9TZ_]+[0-9a-f]+)[\\/]report.html", child.stdout)
    if not hit:
        raise RuntimeError("Missing run identifier")
    folder = Path("runs") / hit[1]
    result, manifest = verify(folder)
    validate(result, load(SCHEMA))
    if result["exit_code"] != expected or result["errors"]:
        raise RuntimeError("Inconsistent child evidence")
    return folder, result, manifest


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class SilentBackend:
    """A synthetic no-input stream. No PortAudio symbols are used."""

    class CallbackStop(Exception):
        pass

    def query_devices(self):
        return [
            {
                "name": "simulated duplex",
                "hostapi": 0,
                "max_input_channels": 1,
                "max_output_channels": 1,
                "default_samplerate": 48000,
            }
        ]

    def query_hostapis(self):
        return [{"name": "simulation"}]

    def check_input_settings(self, **kwargs):
        pass

    def check_output_settings(self, **kwargs):
        pass

    def Stream(self, **kwargs):
        self.callback = kwargs["callback"]
        self.samplerate = kwargs["samplerate"]
        self.active = False
        return self

    def start(self):
        blank = np.zeros((480, 1), dtype=np.float32)
        output = blank.copy()
        for _ in range(1000):
            try:
                self.callback(blank, output, 480, None, None)
            except self.CallbackStop:
                return
        raise RuntimeError("Unbounded simulated capture")

    def close(self):
        pass


def invalid_run(fixed):
    folder = new_folder()
    start = time.monotonic()
    profile = load(PROFILE)
    save_json(folder / "profile.snapshot.json", profile)
    x, t = standard()
    y = read_wav(fixed / "candidate.wav")
    result = load(fixed / "results.json")
    manifest = {
        "run_id": folder.name,
        "started_utc": utc(),
        "source": source_id(),
        "mode": "simulated",
        "command": "python scripts/demo.py",
        "digital_run": fixed.name,
        "build": load(fixed / "manifest.json")["build"],
    }
    args = SimpleNamespace(
        input=0,
        output=0,
        repeats=1,
        save_recording=False,
        conditions="simulation",
        build="fixed",
        device_profile=None,
        combined=True,
    )
    acquire(
        args,
        folder,
        x,
        y,
        t,
        profile,
        result,
        manifest,
        backend=SilentBackend(),
        confirm=lambda: True,
    )
    require(finish(folder, start, manifest, result) == 2, "Silent acquisition must be inconclusive")
    evidence, _ = verify(folder)
    require(
        evidence["acoustic"]["state"] == "INVALID"
        and evidence["acoustic"]["reason"] == "UNTRUSTED_MARKERS",
        "The invalid case must be attributable to missing markers",
    )
    return folder


def main():
    summary = {}
    hashes = set()
    for build, code in (("reference", 0), ("regressed", 1), ("fixed", 0)):
        folder, result, manifest = command(
            ["check", "--build", build, "--scenario", "short-read"], code
        )
        summary[build] = folder.name
        hashes.add((manifest["files"]["reference.wav"], manifest["build"]["plan_sha256"]))
        m = result["measurements"]
        if code:
            require(
                result["decision"] == "BLOCK"
                and m["delta_frames"] == 4320
                and m["span_delta_ms"] == 90
                and [(e["start_frame"], e["end_frame"]) for e in m["events"]] == [(96480, 100800)],
                "Unexpected audio signature",
            )
            recount(folder)
            print("First event 2.010 s / frame 96480. First unequal sample", m["first_difference"])
        else:
            require(
                result["decision"] == "PASS"
                and m["edit"] == "identical"
                and m["events"] == []
                and m["head_offset_ms"] == m["tail_offset_ms"] == 0,
                "Reference or repair changed PCM",
            )
    require(len(hashes) == 1, "Input or read plan mismatch")
    fixed = Path("runs") / summary["fixed"]
    summary["invalid"] = invalid_run(fixed).name
    compare, _, _ = command(
        [
            "compare",
            "--reference",
            str(fixed / "reference.wav"),
            "--candidate",
            str(fixed / "candidate.wav"),
            "--profile",
            "speech_path_v1",
        ],
        0,
    )
    summary["imported"] = compare.name
    muted, control, _ = command(["check", "--mute", "96480", "100800"], 0)
    cm = control["measurements"]
    require(
        cm["delta_frames"] == 0 and cm["span_delta_ms"] == 0 and len(cm["events"]) == 1,
        "Mute control failed",
    )
    summary["muted"] = muted.name
    path = new_folder() / "demo.json"
    save_json(path, summary)
    print(f"OFFLINE DEMO VERIFIED {path}", json.dumps(summary))


if __name__ == "__main__":
    main()
